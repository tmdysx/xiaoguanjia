"""提醒积木：设提醒、查提醒、取消提醒。到点时管家会在界面和系统通知里提醒主人。"""
import re
import time
from datetime import datetime, timedelta

from 管家.积木箱 import 上下文, 积木定义

星期 = "一二三四五六日"


def _显示(时间戳: float) -> str:
    t = datetime.fromtimestamp(时间戳)
    今天 = datetime.now().date()
    日 = {今天: "今天", 今天 + timedelta(days=1): "明天", 今天 + timedelta(days=2): "后天"}.get(
        t.date(), t.strftime("%m月%d日") + f" 星期{星期[t.weekday()]}")
    return f"{日} {t:%H:%M}"


def 解析时间(文字: str) -> datetime | None:
    """支持：15:30、15点30、明天 9:00、后天 8点、2026-11-27 15:00、11-27 15:00、11月27日 15:00。"""
    文字 = 文字.strip().replace("：", ":").replace("点半", ":30").replace("点", ":").replace("分", "")
    现在 = datetime.now()
    日期 = 现在.date()
    for 词, 天 in (("大后天", 3), ("后天", 2), ("明天", 1), ("今天", 0)):
        if 词 in 文字:
            日期 = 现在.date() + timedelta(days=天)
            文字 = 文字.replace(词, "")
            break
    下午 = any(词 in 文字 for 词 in ("下午", "晚上", "傍晚"))
    文字 = re.sub(r"(上午|早上|中午|下午|晚上|傍晚|凌晨)", "", 文字).strip()
    if m := re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", 文字):
        日期 = datetime(int(m[1]), int(m[2]), int(m[3])).date()
    elif m := re.search(r"(\d{1,2})[-/月](\d{1,2})日?", 文字):
        日期 = datetime(现在.year, int(m[1]), int(m[2])).date()
    m = re.search(r"(\d{1,2}):(\d{0,2})\s*$", 文字) or re.search(r"(\d{1,2}):(\d{1,2})", 文字)
    if not m:
        return None
    时, 分 = int(m[1]), int(m[2] or 0)
    if 下午 and 时 < 12:
        时 += 12
    结果 = datetime.combine(日期, datetime.min.time()).replace(hour=时 % 24, minute=分 % 60)
    if 结果 <= 现在 and "明天" not in 文字 and 日期 == 现在.date():
        结果 += timedelta(days=1)  # 只说了钟点且已经过了 → 明天这个点
    return 结果


@积木定义(
    名字="设提醒",
    说明="主人让你过一段时间或在某个时间提醒他做某事时使用。"
         "相对时间（半小时后、两小时后）填 分钟后；具体时间（下午3点、明天9:00）填 时间。",
    参数={
        "内容": {"type": "string", "description": "要提醒的事，例如 喝水、去取快递"},
        "分钟后": {"type": "integer", "description": "多少分钟后提醒，例如 半小时后填 30，两小时后填 120"},
        "时间": {"type": "string", "description": "具体提醒时间，例如 15:30、明天 9:00、2026-11-27 15:00"},
        "重复": {"type": "string", "description": "只在主人说每天都要提醒时填 每天，否则不填"},
    },
    必填=["内容"],
)
def 设提醒(内容: str, 分钟后: int | None = None, 时间: str = "", 重复: str = "", 上下文: 上下文 = None):
    if 分钟后 is not None and 分钟后 > 0:
        到点 = datetime.now() + timedelta(minutes=分钟后)
    elif 时间:
        到点 = 解析时间(时间)
        if not 到点:
            return {"结果": "失败", "原因": f"看不懂时间「{时间}」，请用 15:30 或 明天 9:00 这样的格式"}
    else:
        return {"结果": "失败", "原因": "需要 分钟后 或 时间 其中一个"}
    if 到点 <= datetime.now():
        return {"结果": "失败", "原因": "这个时间已经过去了"}
    重复 = "每天" if 重复 and "每天" in 重复 else ""
    编号 = 上下文.记忆.加提醒(内容, 到点.timestamp(), 重复, 上下文.对话id)
    return {"结果": "已设好提醒", "编号": 编号, "内容": 内容, "提醒时间": _显示(到点.timestamp()),
            "重复": 重复 or "不重复"}


@积木定义(
    名字="查提醒",
    说明="主人问有哪些提醒、什么时候提醒时使用。",
)
def 查提醒(上下文: 上下文 = None):
    待办 = 上下文.记忆.待提醒列表()
    if not 待办:
        return {"结果": "现在没有待提醒的事"}
    return {"提醒": [{"编号": r["id"], "内容": r["内容"], "时间": _显示(r["时间"]), "重复": r["重复"] or "不重复"}
                   for r in 待办]}


@积木定义(
    名字="取消提醒",
    说明="主人说不用提醒了、取消某个提醒时使用。需要提醒编号，不知道就先用 查提醒。",
    参数={"编号": {"type": "integer", "description": "提醒编号"}},
    必填=["编号"],
)
def 取消提醒(编号: int, 上下文: 上下文 = None):
    提醒 = 上下文.记忆.提醒(编号)
    if not 提醒 or 提醒["状态"] != "待提醒":
        return {"结果": f"没有编号为 {编号} 的待提醒事项"}
    上下文.记忆.改提醒(编号, 状态="已取消")
    return {"结果": "已取消", "内容": 提醒["内容"], "原定时间": _显示(提醒["时间"])}


if __name__ == "__main__":  # 自测时间解析：python 工具/提醒.py
    for 例子 in ["15:30", "15点30", "下午3点", "明天 9:00", "明天早上8点半", "后天 20:00", "2026-12-01 10:00",
               "12-01 10:00", "12月1日 10点", "乱写"]:
        结果 = 解析时间(例子)
        print(f"{例子:>16} → {结果:%Y-%m-%d %H:%M}" if 结果 else f"{例子:>16} → 看不懂")
    _ = time
