"""上下文：每次说话时，管家一次性塞给模型的全部内容（人设、规则、工具说明、记忆、摘要、历史、图片）。

这里负责三件事：
1. 估算 token（Ollama 没有"数 token"的接口）：按字数估，每次回答后用 Ollama 报的真实数字自动校准
2. 按预算组装：人设和规则放最前面、永远保留；历史放不下时，先省略旧的大段工具结果，再挤掉最旧的消息。
   这样就不会让 Ollama 悄悄从开头截断（那样会把人设和规则截掉）
3. 压缩：把较早的对话让模型写成摘要，替换原文（原文在聊天记录里还在）
"""
import base64
import json
import re
import threading

from . import 模型
from .配置 import 数据目录, 图片目录, 读设置

图片token = 280          # Gemma 4 每张图大约占这么多
省略阈值 = 600           # 超过这么多字的旧工具结果，挤不下时先省略
保留最近条数 = 12        # 压缩时最近这些条不动
_校准文件 = 数据目录 / "上下文校准.json"
_锁 = threading.Lock()

try:
    _系数 = float(json.loads(_校准文件.read_text("utf-8")).get("系数", 1.0))
except (OSError, ValueError):
    _系数 = 1.0


def 估(文字: str | None) -> int:
    """估算一段文字的 token 数：汉字约 0.9 个，英文和符号约 3.6 个字符一个，再乘校准系数。"""
    if not 文字:
        return 0
    中 = len(re.findall(r"[　-鿿＀-￯]", 文字))
    return int((中 * 0.9 + (len(文字) - 中) / 3.6) * _系数) + 3


def 估消息(m: dict) -> int:
    n = 估(m.get("content")) + 4
    if m.get("tool_calls"):
        n += 估(json.dumps(m["tool_calls"], ensure_ascii=False))
    n += len(m.get("images") or []) * 图片token
    return n


def 校准(估计: int, 实际: int | None):
    """用 Ollama 报的真实输入 token 数，慢慢修正估算系数。"""
    global _系数
    if not 实际 or 估计 < 500:
        return
    with _锁:
        新 = _系数 * (实际 / 估计)
        _系数 = max(0.5, min(2.5, _系数 * 0.7 + 新 * 0.3))
        try:
            _校准文件.write_text(json.dumps({"系数": round(_系数, 4)}), "utf-8")
        except OSError:
            pass


def 当前系数() -> float:
    return round(_系数, 3)


def _还原(m: dict, 带图: bool) -> list[dict]:
    """数据库里的一条消息 → 发给 Ollama 的几条消息（工具调用、工具结果、正文）。"""
    结果 = []
    if m["角色"] == "assistant" and m["工具"]:
        结果.append({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": 调用["名字"], "arguments": 调用["参数"]}} for 调用 in m["工具"]]})
        for 调用 in m["工具"]:
            结果.append({"role": "tool", "tool_name": 调用["名字"], "content": 调用["结果"]})
    条目 = {"role": m["角色"], "content": m["内容"]}
    if m["图片"]:
        if 带图:
            条目["images"] = [base64.b64encode((图片目录 / 名).read_bytes()).decode()
                            for 名 in m["图片"] if (图片目录 / 名).exists()]
        else:
            条目["content"] = f"[之前发过 {len(m['图片'])} 张图片]\n{m['内容']}"
    结果.append(条目)
    return 结果


# 【上下文:组装】
def 组装(记忆, 对话id: int | None, 设置: dict, 系统段们: list[tuple[str, str, str]],
       工具描述: list | None, 要固定: bool = True, 要摘要: bool = True) -> tuple[list[dict], dict]:
    """按预算拼出发给模型的消息。返回 (消息, 明细)。系统段们 = [(名称, 类别, 文字), ...]"""
    上限 = int(设置["上下文"])
    预留 = int(设置.get("回答预留", 4096))
    系统文字 = "\n\n".join(t for _, _, t in 系统段们)
    工具token = 估(json.dumps(工具描述, ensure_ascii=False)) if 工具描述 else 0
    摘要 = 记忆.对话摘要(对话id) if 要摘要 else None
    摘要文字 = f"【前面对话的摘要（更早的原文已经压缩掉了）】\n{摘要['内容']}" if 摘要 else ""
    起点 = 摘要["截至消息id"] if 摘要 else 0

    全部 = 记忆.消息列表(对话id) if 对话id else []
    # 【/上下文:组装】
    # 【上下文:固定】 📌 固定的话放进系统提示里（放在历史中间小模型容易"看漏"）；最近 4 条里的就不用重复了
    最近id = {m["id"] for m in 全部[-4:]}
    固定们 = [m for m in 全部 if 要固定 and m.get("固定") and not m.get("排除") and m["id"] not in 最近id]
    if 固定们:
        固定文字 = "## 主人特别交代、要一直记住的话（📌）\n" + "\n".join(
            f"- {'主人' if m['角色'] == 'user' else '你'}说过：{m['内容'][:300]}" for m in 固定们)
        系统段们 = [*系统段们, (f"📌 固定的话（{len(固定们)} 条）", "记忆", 固定文字)]
        系统文字 = "\n\n".join(t for _, _, t in 系统段们)
    固定id = {m["id"] for m in 固定们}
    # 【/上下文:固定】
    历史 = [m for m in 全部 if not m.get("排除") and m["id"] > 起点 and m["id"] not in 固定id]
    # 条数上限
    非固定 = 历史
    超出条数 = 非固定[:-int(设置["历史条数"])] if len(非固定) > int(设置["历史条数"]) else []
    超出id = {m["id"] for m in 超出条数}
    历史 = [m for m in 历史 if m["id"] not in 超出id]
    带图数 = int(设置.get("带图消息数", 2))
    带图id = set([m["id"] for m in 历史 if m["图片"]][-带图数:]) if 带图数 else set()

    项们 = [{"消息": m, "发": _还原(m, m["id"] in 带图id)} for m in 历史]
    for 项 in 项们:
        项["token"] = sum(估消息(x) for x in 项["发"])

    # 【上下文:预算】 装不下时：先省略旧的大段工具结果，再挤掉最旧的消息；人设和规则（系统提示）永远保留
    固定开销 = 估(系统文字) + 工具token + 估(摘要文字) + 10
    预算 = int((上限 - 预留) * 0.92) - 固定开销  # 留 8% 余量：估算总有误差，宁可少装一点也不能超
    合计 = lambda: sum(项["token"] for 项 in 项们)  # noqa: E731
    省略数 = 挤出数 = 0
    # 第一步：旧的大段工具结果先省略（最近 2 条不动）
    if 合计() > 预算:
        for 项 in 项们[:-2]:
            for x in 项["发"]:
                if x["role"] == "tool" and len(x["content"]) > 省略阈值:
                    x["content"] = x["content"][:300] + "……（结果太长，已从上下文里省略；原文在聊天记录里）"
                    省略数 += 1
            项["token"] = sum(估消息(x) for x in 项["发"])
            if 合计() <= 预算:
                break
    # 第二步：从最旧的开始挤掉（固定的、最近 2 条不挤）
    while 合计() > 预算 and len(项们) > 2:
        可挤 = next((i for i, 项 in enumerate(项们[:-2]) if not 项["消息"].get("固定")), None)
        if 可挤 is None:
            break
        项们.pop(可挤)
        挤出数 += 1

    # 【/上下文:预算】
    消息 = [{"role": "system", "content": 系统文字}]
    if 摘要文字:
        消息.append({"role": "system", "content": 摘要文字})
    for 项 in 项们:
        消息.extend(项["发"])

    图片张数 = sum(len(x.get("images") or []) for 项 in 项们 for x in 项["发"])
    历史token = 合计()
    部分 = [{"名称": 名称, "类别": 类别, "token": 估(文字)} for 名称, 类别, 文字 in 系统段们]
    if 工具token:
        部分.append({"名称": f"工具说明（{len(工具描述)} 块积木）", "类别": "工具", "token": 工具token})
    if 摘要文字:
        部分.append({"名称": "前面对话的摘要", "类别": "摘要", "token": 估(摘要文字)})
    部分.append({"名称": f"历史消息（{len(项们)} 条）", "类别": "历史", "token": 历史token - 图片张数 * 图片token})
    if 图片张数:
        部分.append({"名称": f"图片（{图片张数} 张）", "类别": "图片", "token": 图片张数 * 图片token})
    总 = 固定开销 + 历史token
    明细 = {
        "上限": 上限, "预留": 预留, "合计": 总, "比例": round(总 / 上限, 3), "系数": 当前系数(), "部分": 部分,
        "历史": {"在上下文": len(项们), "固定": len(固定们),
               "省略工具结果": 省略数, "挤出": 挤出数, "超出条数": len(超出条数),
               "已压缩": sum(1 for m in 全部 if m["id"] <= 起点), "排除": sum(1 for m in 全部 if m.get("排除"))},
        "在上下文的消息id": [项["消息"]["id"] for 项 in 项们] + list(固定id),
        "摘要": 摘要,
    }
    return 消息, 明细


def 需要压缩(明细: dict, 设置: dict) -> bool:
    阈值 = float(设置.get("自动压缩", 0.75))
    历史 = 明细["历史"]
    return 明细["比例"] >= 阈值 or 历史["挤出"] > 0 or 历史["超出条数"] > 0


# 【上下文:压缩】
async def 压缩(记忆, 对话id: int, 保留: int = 保留最近条数) -> dict | None:
    """把较早的对话（连同之前的摘要）写成一份新摘要。最近 保留 条不动。"""
    摘要 = 记忆.对话摘要(对话id) if 要摘要 else None
    起点 = 摘要["截至消息id"] if 摘要 else 0
    待 = [m for m in 记忆.消息列表(对话id) if m["id"] > 起点 and not m.get("排除")]
    if len(待) <= 保留:
        return None
    要压 = 待[:-保留]
    行们 = []
    for m in 要压:
        谁 = "主人" if m["角色"] == "user" else "管家"
        工具 = "；".join(f"用了{t['名字']}{'（成功）' if t['成功'] else '（失败）'}" for t in m.get("工具") or [])
        行们.append(f"{谁}：{m['内容'][:500]}" + (f"  [{工具}]" if 工具 else ""))
    原文 = "\n".join(行们)[-12000:]
    设置 = 读设置()
    提示 = [
        {"role": "system", "content": "你负责给一段对话写摘要，摘要会代替原文留在管家的记忆里，所以重要信息一个都不能丢。"},
        {"role": "user", "content": (f"【之前的摘要】\n{摘要['内容']}\n\n" if 摘要 else "")
         + f"【较早的对话原文】\n{原文}\n\n"
         "请把以上内容合并成一份新摘要，用要点列表，不超过 400 字。必须保留：主人的要求和偏好、做过的决定、"
         "已经完成的事和产出的文件名、还没做完的事、重要的数字、名字、网址。不要编造原文里没有的内容。"},
    ]
    内容 = await 模型.一次对话(设置["ollama地址"], 设置["模型"], 提示,
                             {"num_ctx": 设置["上下文"], "temperature": 0.2, "num_predict": 700},
                             用量={"来源": "压缩摘要", "对话id": 对话id})
    内容 = 内容.strip()
    if not 内容:
        return None
    记忆.加摘要(对话id, 要压[-1]["id"], 内容)
    return {"压缩条数": len(要压), "摘要": 内容}
# 【/上下文:压缩】
