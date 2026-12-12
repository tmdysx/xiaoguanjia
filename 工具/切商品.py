"""切商品：把一张有很多商品的大图，按商品卡片切成一张张小图，再出一份汇总表（名字、价格、图片）。

两条路：
- 网页上（工作 → 浏览器 → 截图 ▾ → 切商品）：外壳从网页结构里找卡片，坐标是精确的，不经过模型。
  界面把整页截图和卡片位置交给 /api/products，由这里的 切成小图() 裁剪。
- 普通图片（这块积木 切商品图）：让模型看图框出每张卡片。模型给的坐标偶尔偏一点，所以每个框往外多留一点边。
"""
import base64
import io
import json
import re
import time
from pathlib import Path

from PIL import Image

from 管家 import 工作区, 模型
from 管家.积木箱 import 上下文, 积木定义

模型看的边长 = 1000  # 先把图缩到长边 1000 再给模型看，让它按这张图的像素给坐标，再换算回原图


def 切成小图(图们: dict[int, Image.Image], 卡片们: list[dict], 目录: Path, 比例们: dict[int, float] | None = None,
           来源: str = "", 标题: str = "", 留边: int = 6) -> dict:
    """图们：{段号: 图}；卡片们：[{段, x, y, w, h, 名字, 价格}]，坐标乘以 比例们[段] 后是那张图的像素（不写段就是第 0 张）。
    小图存进 目录，按 序号_名字_价格.png 命名；再写一份 商品汇总.md。返回 {汇总, 小图们}。"""
    目录.mkdir(parents=True, exist_ok=True)
    行们, 小图们 = [], []
    for 序, k in enumerate(卡片们, 1):
        段 = int(k.get("段", 0))
        图, 比例 = 图们[段].convert("RGB"), (比例们 or {}).get(段, 1.0)
        x1 = max(0, int(k["x"] * 比例) - 留边)
        y1 = max(0, int(k["y"] * 比例) - 留边)
        x2 = min(图.width, int((k["x"] + k["w"]) * 比例) + 留边)
        y2 = min(图.height, int((k["y"] + k["h"]) * 比例) + 留边)
        if x2 - x1 < 20 or y2 - y1 < 20:
            continue
        名字 = str(k.get("名字") or "").strip() or f"商品{序}"
        价格 = str(k.get("价格") or "").strip()
        文件名 = 工作区.安全名(f"{序:02d}_{名字[:30]}" + (f"_{价格}" if 价格 else ""), 60) + ".png"
        路径 = 工作区.不重名(目录 / 文件名)
        图.crop((x1, y1, x2, y2)).save(路径)
        小图们.append(str(路径))
        行们.append(f"| {序} | {名字.replace('|', '/')} | {价格 or '—'} | {路径.name} |")
    汇总 = 工作区.不重名(目录 / "商品汇总.md")
    汇总.write_text(
        f"# 商品汇总：{标题.strip() or '截图'}\n\n- 来源：{来源}\n- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- 共 {len(行们)} 个商品，小图在同一个文件夹里\n\n| 序号 | 名字 | 价格 | 图片 |\n|---|---|---|---|\n"
        + "\n".join(行们) + "\n", encoding="utf-8")
    return {"汇总": str(汇总), "小图们": 小图们}


def _找图(图片: str, 上下文: 上下文) -> Path:
    from 工具.看图 import _找图 as 找
    return 找(图片, 上下文)


def _解析框(文字: str) -> list[dict]:
    """从模型回答里抠出 JSON 数组（它常常包在 ```json 里）。"""
    m = re.search(r"\[[\s\S]*\]", 文字)
    if not m:
        return []
    try:
        数据 = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    框们 = []
    for d in 数据 if isinstance(数据, list) else []:
        try:
            x1, y1, x2, y2 = (float(d[k]) for k in ("x1", "y1", "x2", "y2"))
        except (KeyError, TypeError, ValueError):
            continue
        if x2 > x1 and y2 > y1:
            框们.append({"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1,
                         "名字": str(d.get("名字") or ""), "价格": str(d.get("价格") or "")})
    return 框们


def _重叠(a: dict, b: dict) -> float:
    宽 = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    高 = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    if 宽 <= 0 or 高 <= 0:
        return 0.0
    return 宽 * 高 / min(a["w"] * a["h"], b["w"] * b["h"])


async def _模型框一段(段: Image.Image, 上下文: 上下文) -> list[dict]:
    """段已经缩到长边 1000 以内；返回段内像素坐标的框。"""
    缓冲 = io.BytesIO()
    段.save(缓冲, format="JPEG", quality=90)
    问 = (f"这是一张图片，宽 {段.width} 像素、高 {段.height} 像素，里面有若干商品卡片（每张卡片通常 = 商品图 + 名字 + 价格）。"
         "找出每一张完整的商品卡片的边界框，坐标用这张图的像素。被图片边缘切掉一大半的卡片不要。"
         '只输出 JSON 数组，不要别的文字：[{"名字":"...","价格":"...","x1":0,"y1":0,"x2":0,"y2":0}]')
    设置 = 上下文.设置
    回答 = await 模型.一次对话(
        设置["ollama地址"], 设置["模型"],
        [{"role": "user", "content": 问, "images": [base64.b64encode(缓冲.getvalue()).decode()]}],
        {"num_ctx": 设置["上下文"], "temperature": 0},
        用量={"来源": "积木·切商品图", "人格id": 上下文.人格id, "对话id": 上下文.对话id})
    return _解析框(回答)


@积木定义(
    名字="切商品图",
    说明="把一张有很多商品的大图（商品列表截图、海报）按商品切成一张张小图，并写一份商品汇总表（名字、价格、图片文件名）。"
         "网页上的商品请主人用「工作 → 浏览器 → 截图 ▾ → 切商品」，那个更准；这块积木用于普通图片。",
    参数={"图片": {"type": "string", "description": "图片文件名，不填就用当前任务里最新的一张截图"}},
)
async def 切商品图(图片: str = "", 上下文: 上下文 = None):
    路径 = _找图(图片, 上下文)
    原图 = Image.open(路径).convert("RGB")
    # 很长的图切成几段（相邻两段重叠 30%），每段单独给模型看，最后去掉重复的框
    段高 = int(原图.width * 1.3) if 原图.height > 原图.width * 1.6 else 原图.height
    步长 = max(1, int(段高 * 0.7))
    框们: list[dict] = []
    for 顶 in range(0, max(1, 原图.height - 段高 + 步长), 步长):
        段 = 原图.crop((0, 顶, 原图.width, min(原图.height, 顶 + 段高)))
        比 = 模型看的边长 / max(段.size)
        小段 = 段.resize((round(段.width * 比), round(段.height * 比)), Image.LANCZOS) if 比 < 1 else 段
        比 = 小段.width / 段.width
        for k in await _模型框一段(小段, 上下文):
            k = {**k, "x": k["x"] / 比, "y": k["y"] / 比 + 顶, "w": k["w"] / 比, "h": k["h"] / 比}
            if not any(_重叠(k, 已) > 0.5 for 已 in 框们):
                框们.append(k)
        if 顶 + 段高 >= 原图.height:
            break
    if not 框们:
        return {"结果": "没在图里找到商品卡片", "图片": str(路径)}
    框们.sort(key=lambda k: (round(k["y"] / 40), k["x"]))
    目录 = 上下文.任务目录() / "商品" / 路径.stem
    # 模型的框偶尔偏一点：每边多留 2% 图宽
    结果 = 切成小图({0: 原图}, 框们, 目录, 来源=str(路径), 标题=路径.stem, 留边=max(6, 原图.width // 50))
    return {"结果": f"切出 {len(结果['小图们'])} 个商品", "汇总表": 结果["汇总"], "小图文件夹": str(目录),
            "提示": "小图是按模型看到的位置裁的，边上可能多一点或少一点"}
