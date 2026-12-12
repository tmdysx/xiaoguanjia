"""成品积木：写Word、写Excel、翻译。产出都放在当前任务文件夹。"""
import csv
import io
import json
import re
from pathlib import Path

from 管家 import 工作区, 模型
from 管家.积木箱 import 上下文, 积木定义

图片后缀 = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def _文件名(名: str, 后缀: str) -> str:
    名 = 工作区.安全名(Path(名).name, 80)
    return 名 if 名.lower().endswith(后缀) else 名 + 后缀


def 解析表格(表格: str | list) -> list[list]:
    """支持：Markdown 表格、CSV/TSV 文本、JSON 二维数组、JSON 对象数组。"""
    if isinstance(表格, list):
        数据 = 表格
    else:
        文本 = str(表格).strip()
        数据 = None
        if 文本.startswith("["):
            try:
                数据 = json.loads(文本)
            except json.JSONDecodeError:
                pass
        if 数据 is None and "|" in 文本:
            行们 = [行.strip() for 行 in 文本.splitlines() if 行.strip().startswith("|")]
            数据 = [[格.strip() for 格 in 行.strip("|").split("|")] for 行 in 行们
                    if not re.fullmatch(r"\|?[\s:\-|]+\|?", 行)]
        if 数据 is None:
            分隔 = "\t" if "\t" in 文本 else ","
            数据 = list(csv.reader(io.StringIO(文本), delimiter=分隔))
    if 数据 and isinstance(数据[0], dict):  # [{"名称":..,"价格":..}, ...]
        表头 = list(dict.fromkeys(k for 行 in 数据 for k in 行))
        数据 = [表头] + [[行.get(k, "") for k in 表头] for 行 in 数据]
    return [[_转数字(格) for 格 in 行] for 行 in 数据 if 行]


def _转数字(值):
    if isinstance(值, str):
        纯 = re.sub(r"^(US\s?)?[$¥￥£€]\s?|\s?(元|美元)$", "", 值.strip().replace(",", ""))
        if re.fullmatch(r"-?\d+(\.\d+)?", 纯):
            return float(纯) if "." in 纯 else int(纯)
    return 值


@积木定义(
    名字="写Excel",
    说明="把表格数据存成 Excel 文件（.xlsx），第一行是表头。数据可以用 Markdown 表格、CSV 文本或 JSON 数组。",
    参数={
        "文件名": {"type": "string", "description": "例如 价格对比.xlsx"},
        "表格": {"type": "string", "description": "表格数据，例如 Markdown 表格：| 商品 | 价格 |\\n|---|---|\\n| A | 399 |"},
        "工作表名": {"type": "string", "description": "可选，工作表名字"},
    },
    必填=["文件名", "表格"],
)
def 写Excel(文件名: str, 表格: str, 工作表名: str = "", 上下文: 上下文 = None):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    数据 = 解析表格(表格)
    if not 数据:
        return {"结果": "失败", "原因": "没看懂表格数据"}
    簿 = openpyxl.Workbook()
    表 = 簿.active
    表.title = 工作区.安全名(工作表名 or "Sheet1", 30)
    for 行 in 数据:
        表.append(行)
    for 格 in 表[1]:  # 表头加粗、底色
        格.font = Font(bold=True)
        格.fill = PatternFill("solid", fgColor="DCE6F1")
        格.alignment = Alignment(horizontal="center")
    for 列号 in range(1, 表.max_column + 1):  # 自动列宽（中文按 2 个字符算）
        最宽 = max(sum(2 if ord(c) > 127 else 1 for c in str(行[列号 - 1])) if 列号 <= len(行) else 0 for 行 in 数据)
        表.column_dimensions[get_column_letter(列号)].width = min(60, max(8, 最宽 + 2))
    表.freeze_panes = "A2"
    路径 = 工作区.不重名(上下文.任务目录() / _文件名(文件名, ".xlsx"))
    簿.save(路径)
    return {"结果": "已生成 Excel", "文件": str(路径), "行数": len(数据) - 1, "列数": len(数据[0])}


def _加行内(段落, 文字: str):
    """支持 **加粗**。"""
    for 片 in re.split(r"(\*\*[^*]+\*\*)", 文字):
        if not 片:
            continue
        if 片.startswith("**") and 片.endswith("**") and len(片) > 4:
            段落.add_run(片[2:-2]).bold = True
        else:
            段落.add_run(片)


@积木定义(
    名字="写Word",
    说明="把内容排版成 Word 文档（.docx）。内容用 Markdown 写：# 标题、- 列表、| 表格 |、**加粗**；"
         "想在某处放截图，就单独一行写 [图片: 文件名]。",
    参数={
        "文件名": {"type": "string", "description": "例如 调研报告.docx"},
        "内容": {"type": "string", "description": "Markdown 格式的正文"},
        "图片": {"type": "string", "description": "可选，要插到文末的图片文件名，多个用逗号分开；填 全部截图 就插入任务里所有截图"},
    },
    必填=["文件名", "内容"],
)
def 写Word(文件名: str, 内容: str, 图片: str = "", 上下文: 上下文 = None):
    import docx
    from docx.shared import Cm, Pt

    任务 = 上下文.任务目录()

    def 找图(名: str):
        名 = 名.strip().strip("<>")
        for 基准 in (任务, 任务 / "截图"):
            try:
                p = 工作区.解析(名, 基准)
            except PermissionError:
                return None
            if p.is_file() and p.suffix.lower() in 图片后缀:
                return p
        return None

    已插 = set()
    文档 = docx.Document()
    文档.styles["Normal"].font.name = "微软雅黑"
    文档.styles["Normal"].font.size = Pt(10.5)
    文档.styles["Normal"].element.rPr.rFonts.set(docx.oxml.ns.qn("w:eastAsia"), "微软雅黑")
    行们 = 内容.splitlines()
    i = 0
    while i < len(行们):
        行 = 行们[i].rstrip()
        # 正文里写 [图片: 文件名] 或 ![说明](文件名)，就把图片插在这个位置
        图 = re.fullmatch(r"\s*(?:\[(?:图片|截图|图)[:：]\s*(.+?)\]|!\[[^\]]*\]\((.+?)\))\s*", 行)
        if 图 and (p := 找图(图[1] or 图[2])):
            文档.add_picture(str(p), width=Cm(15))
            文档.add_paragraph(p.stem).alignment = 1
            已插.add(p)
        elif m := re.match(r"^(#{1,4})\s+(.*)", 行):
            文档.add_heading(m[2], level=len(m[1]))
        elif 行.strip().startswith("|"):
            块 = []
            while i < len(行们) and 行们[i].strip().startswith("|"):
                块.append(行们[i])
                i += 1
            数据 = 解析表格("\n".join(块))
            if 数据:
                表 = 文档.add_table(rows=len(数据), cols=max(len(r) for r in 数据))
                表.style = "Table Grid"
                for r, 行数据 in enumerate(数据):
                    for c, 值 in enumerate(行数据):
                        表.cell(r, c).text = str(值)
                        if r == 0:
                            for run in 表.cell(r, c).paragraphs[0].runs:
                                run.bold = True
            continue
        elif m := re.match(r"^\s*[-*•]\s+(.*)", 行):
            _加行内(文档.add_paragraph(style="List Bullet"), m[1])
        elif m := re.match(r"^\s*\d+[.)、]\s+(.*)", 行):
            _加行内(文档.add_paragraph(style="List Number"), m[1])
        elif 行.strip():
            _加行内(文档.add_paragraph(), 行)
        i += 1

    插入 = []
    if 图片.strip() in ("全部截图", "所有截图"):
        插入 = sorted(p for p in (任务 / "截图").glob("*") if p.suffix.lower() in 图片后缀)
    elif 图片.strip():
        插入 = [p for 名 in re.split(r"[,，;；]\s*", 图片.strip()) if (p := 找图(名))]
    插入 = [p for p in dict.fromkeys(插入) if p not in 已插]  # 正文里已经插过的不再放到附图
    if 插入:
        文档.add_heading("附图", level=2)
        for p in 插入:
            文档.add_picture(str(p), width=Cm(15))
            文档.add_paragraph(p.stem).alignment = 1
    路径 = 工作区.不重名(任务 / _文件名(文件名, ".docx"))
    文档.save(路径)
    return {"结果": "已生成 Word", "文件": str(路径), "插入图片": len(插入) + len(已插)}


def _切段(文字: str, 每段: int = 1200) -> list[str]:
    段们, 当前 = [], ""
    for 段 in re.split(r"(\n\s*\n)", 文字):
        if len(当前) + len(段) > 每段 and 当前.strip():
            段们.append(当前)
            当前 = ""
        当前 += 段
    if 当前.strip():
        段们.append(当前)
    return 段们


@积木定义(
    名字="翻译",
    说明="翻译一段文字或一整个文件。长内容会自动分段逐段翻译，译文存成文件。短句直接翻译不用这个工具，你自己翻就行。",
    参数={
        "目标语言": {"type": "string", "description": "例如 中文、英文、日文"},
        "文件名": {"type": "string", "description": "要翻译的文件（工作区里的 txt/md/docx），和 文字 二选一"},
        "文字": {"type": "string", "description": "要翻译的文字，和 文件名 二选一"},
        "输出文件名": {"type": "string", "description": "可选，译文文件名，默认 原名_中文.md"},
    },
    必填=["目标语言"],
)
async def 翻译(目标语言: str, 文件名: str = "", 文字: str = "", 输出文件名: str = "", 上下文: 上下文 = None):
    任务 = 上下文.任务目录()
    原名 = "译文"
    if 文件名:
        路径 = 工作区.解析(文件名, 任务)
        if not 路径.is_file():
            路径 = 工作区.解析(文件名)
        文字 = 工作区.读取文本(路径, 最多=200000)
        原名 = 路径.stem
    if not 文字.strip():
        return {"结果": "失败", "原因": "没有要翻译的内容"}
    设置 = 上下文.设置
    译文们 = []
    for 段 in _切段(文字):
        译 = await 模型.一次对话(设置["ollama地址"], 设置["模型"], [
            {"role": "system", "content": f"你是专业翻译。把用户给的内容翻译成{目标语言}，保留原有的段落、列表和格式，"
                                          "专有名词可以保留原文。只输出译文，不要解释，不要加前言。"},
            {"role": "user", "content": 段}], {"num_ctx": 设置["上下文"], "temperature": 0.2},
            用量={"来源": "积木·翻译", "人格id": 上下文.人格id, "对话id": 上下文.对话id})
        译文们.append(译.strip())
    译文 = "\n\n".join(译文们)
    文件 = 工作区.不重名(任务 / _文件名(输出文件名 or f"{原名}_{工作区.安全名(目标语言, 10)}", ".md"))
    文件.write_text(译文, encoding="utf-8")
    return {"结果": "已翻译", "文件": str(文件), "段数": len(译文们), "原文字数": len(文字),
            "译文预览": 译文[:600]}
