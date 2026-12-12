"""看图积木：识别文字（Windows 自带 OCR，离线、准）、看图（让 Gemma 4 理解图片内容）。"""
import asyncio
import base64
import io
import re
from pathlib import Path

from PIL import Image

from 管家 import 工作区, 模型
from 管家.积木箱 import 上下文, 积木定义

图片后缀 = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def _找图(图片: str, 上下文: 上下文) -> Path:
    """不填就用当前任务里最新的一张截图。"""
    任务 = 上下文.任务目录()
    if 图片:
        for 基准 in (任务, 任务 / "截图", 工作区.根()):
            路径 = 工作区.解析(图片, 基准)
            if 路径.is_file():
                return 路径
        raise FileNotFoundError(f"找不到图片 {图片}")
    候选 = [p for p in 任务.rglob("*") if p.suffix.lower() in 图片后缀]
    if not 候选:
        raise FileNotFoundError("当前任务里还没有图片，先用 截网页 截一张")
    return max(候选, key=lambda p: p.stat().st_mtime)


def _去中文空格(文字: str) -> str:
    # Windows OCR 会在汉字之间加空格："价 格 ： 3 9 9" → "价格：399"
    return re.sub(r"(?<=[一-鿿＀-￯0-9])\s+(?=[一-鿿＀-￯0-9])", "", 文字)


async def _识别(图: Image.Image) -> list[str]:
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    缓冲 = io.BytesIO()
    图.convert("RGB").save(缓冲, format="PNG")
    流 = InMemoryRandomAccessStream()
    写 = DataWriter(流)
    写.write_bytes(缓冲.getvalue())
    await 写.store_async()
    流.seek(0)
    位图 = await (await BitmapDecoder.create_async(流)).get_software_bitmap_async()
    引擎 = OcrEngine.try_create_from_user_profile_languages()
    结果 = await 引擎.recognize_async(位图)
    return [_去中文空格(行.text) for 行 in 结果.lines]


def _识别整图(路径: Path) -> str:
    """长截图按高度切块识别（Windows OCR 单张图有尺寸上限）。"""
    from winrt.windows.media.ocr import OcrEngine
    上限 = OcrEngine.max_image_dimension
    图 = Image.open(路径).convert("RGB")
    if 图.width * 2 <= 上限:  # 截图里的字偏小，放大 2 倍识别更准
        图 = 图.resize((图.width * 2, 图.height * 2), Image.LANCZOS)
    if max(图.size) > 上限:  # 太宽就先缩
        比例 = 上限 / 图.width if 图.width > 上限 else 1
        if 比例 < 1:
            图 = 图.resize((int(图.width * 比例), int(图.height * 比例)))
    块高 = min(上限, 4000)
    行们: list[str] = []
    for 顶 in range(0, 图.height, 块高):
        行们 += asyncio.run(_识别(图.crop((0, 顶, 图.width, min(图.height, 顶 + 块高)))))
    return "\n".join(行们)


@积木定义(
    名字="识别文字",
    说明="把图片（截图、照片）里的文字原样提取出来，结果存成 txt。比 看图 更准，适合提取价格、名单、表格里的文字。",
    参数={"图片": {"type": "string", "description": "图片文件名，不填就用当前任务里最新的一张截图"}},
)
async def 识别文字(图片: str = "", 上下文: 上下文 = None):
    路径 = _找图(图片, 上下文)
    文字 = await asyncio.to_thread(_识别整图, 路径)
    if not 文字.strip():
        return {"结果": "图里没有识别到文字", "图片": str(路径)}
    文件 = 工作区.不重名(路径.with_name(路径.stem + "_文字.txt"))
    if 文件.parent.name == "截图":
        文件 = 工作区.不重名(上下文.任务目录() / (路径.stem + "_文字.txt"))
    文件.write_text(文字, encoding="utf-8")
    摘录 = 文字[:3000] + (f"\n……（共 {len(文字)} 字，全文在 {文件.name}）" if len(文字) > 3000 else "")
    return {"图片": str(路径), "文字文件": str(文件), "文字": 摘录}


@积木定义(
    名字="看图",
    说明="让你亲眼看一张图片并回答问题，适合理解图表、页面布局、商品外观这类不只是文字的内容。只要提取文字时用 识别文字 更准。",
    参数={
        "问题": {"type": "string", "description": "想从图里知道什么，例如 这个页面上有哪几款商品，各多少钱"},
        "图片": {"type": "string", "description": "图片文件名，不填就用当前任务里最新的一张截图"},
    },
    必填=["问题"],
)
async def 看图(问题: str, 图片: str = "", 上下文: 上下文 = None):
    路径 = _找图(图片, 上下文)
    图 = Image.open(路径).convert("RGB")
    if 图.height > 图.width * 2:  # 太长的整页截图，模型看不清，只看上面一段
        图 = 图.crop((0, 0, 图.width, 图.width * 2))
        问题 += "（注意：这是长截图的上半部分）"
    图.thumbnail((1600, 1600))
    缓冲 = io.BytesIO()
    图.save(缓冲, format="JPEG", quality=90)
    设置 = 上下文.设置
    回答 = await 模型.一次对话(
        设置["ollama地址"], 设置["模型"],
        [{"role": "user", "content": 问题 + "\n请只根据图片内容回答，看不清或没有的就说不确定，不要编。",
          "images": [base64.b64encode(缓冲.getvalue()).decode()]}],
        {"num_ctx": 设置["上下文"], "temperature": 0.2},
        用量={"来源": "积木·看图", "人格id": 上下文.人格id, "对话id": 上下文.对话id})
    return {"图片": str(路径), "回答": 回答.strip()}
