"""工作区：管家专用的文件夹，只能在这里面读写。

D:\\小管家工作区\\
├── 2026-11-26 商品价格整理\\     ← 每个任务一个文件夹（每个对话最多对应一个"当前任务"）
│   ├── 截图\\
│   ├── 任务记录.md               ← 自动记录每一步用了什么积木、结果如何
│   └── ……成品文件
└── 浏览器资料\\                  ← 管家专用 Edge 的登录状态，别外传
"""
import os
import re
import time
from pathlib import Path

from .配置 import 读设置
from .记忆 import 记忆库


def 根() -> Path:
    目录 = Path(读设置().get("工作区") or r"D:\小管家工作区")
    目录.mkdir(parents=True, exist_ok=True)
    return 目录.resolve()


def 安全名(名字: str, 长度: int = 60) -> str:
    """去掉 Windows 文件名里不能用的字符。"""
    名字 = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(名字)).strip(" .")
    return 名字[:长度] or "未命名"


def 解析(路径: str, 基准: Path | None = None) -> Path:
    """把模型给的路径变成工作区里的绝对路径；跑出工作区就报错（防止乱动别处的文件）。"""
    工作区 = 根()
    p = Path(str(路径).strip().strip('"'))
    if not p.is_absolute():
        p = (基准 or 工作区) / p
    p = p.resolve()
    if not p.is_relative_to(工作区):
        raise PermissionError(f"只能访问工作区（{工作区}）里的文件")
    return p


def 不重名(路径: Path) -> Path:
    """文件已存在就加 (2)、(3)……"""
    if not 路径.exists():
        return 路径
    for i in range(2, 1000):
        候选 = 路径.with_name(f"{路径.stem}({i}){路径.suffix}")
        if not 候选.exists():
            return 候选
    raise FileExistsError(str(路径))


def 相对(路径: Path) -> str:
    try:
        return str(路径.relative_to(根()))
    except ValueError:
        return str(路径)


# 【工作区:任务】
def 新任务(记忆: 记忆库, 名字: str, 对话id: int | None) -> Path:
    名字 = 安全名(名字, 40)
    文件夹 = 不重名(根() / f"{time.strftime('%Y-%m-%d')} {名字}")
    文件夹.mkdir(parents=True)
    (文件夹 / "任务记录.md").write_text(
        f"# {名字}\n\n- 创建时间：{time.strftime('%Y-%m-%d %H:%M')}\n\n## 步骤\n\n", encoding="utf-8")
    记忆.加任务(名字, str(文件夹), 对话id)
    return 文件夹
# 【/工作区:任务】


def 任务目录(记忆: 记忆库, 对话id: int | None, 自动建: bool = True) -> Path:
    """这个对话的当前任务文件夹；还没有就按对话标题自动建一个。"""
    任务 = 记忆.对话任务(对话id)
    if 任务 and Path(任务["文件夹"]).exists():
        return Path(任务["文件夹"])
    if not 自动建:
        return 根()
    对话 = 记忆.对话(对话id) if 对话id else None
    if 对话id is None:
        名字 = "外部 agent 任务"
    else:  # 对话还没起标题时（第一轮就开始干活），用主人第一句话的第一小句
        名字 = (对话 or {}).get("标题")
        if not 名字:
            第一句 = next((m["内容"] for m in 记忆.消息列表(对话id, 条数=50) if m["角色"] == "user"), "")
            第一句 = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", 第一句)  # 网址只留域名
            名字 = re.split(r"[，,。；;！!？?\n]", 第一句.strip())[0][:20]
    return 新任务(记忆, 名字 or "临时任务", 对话id)


def 记一笔(记忆: 记忆库, 对话id: int | None, 积木名: str, 参数: dict, 成功: bool, 结果: str):
    """把这一步写进当前任务的 任务记录.md（没有任务就不记）。"""
    任务 = 记忆.对话任务(对话id)
    if not 任务:
        return
    记录 = Path(任务["文件夹"]) / "任务记录.md"
    if not 记录.parent.exists():
        return
    参数文字 = "，".join(f"{k}={str(v)[:80]}" for k, v in (参数 or {}).items())
    with open(记录, "a", encoding="utf-8") as 文件:
        文件.write(f"- {time.strftime('%H:%M:%S')} {'✓' if 成功 else '✗'} **{积木名}**（{参数文字}）→ {结果[:200]}\n")


def 打开(路径: Path):
    """用资源管理器 / 默认程序打开（只限工作区里）。"""
    路径 = 解析(str(路径))
    os.startfile(str(路径))  # noqa: S606  本机桌面程序，路径已限制在工作区


可读文本 = {".txt", ".md", ".csv", ".json", ".log", ".html", ".htm", ".xml", ".yaml", ".yml", ".py", ".js"}
图片后缀 = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def 类型(路径: Path) -> str:
    后缀 = 路径.suffix.lower()
    return ("Word" if 后缀 == ".docx" else "Excel" if 后缀 in (".xlsx", ".xlsm") else "图片" if 后缀 in 图片后缀
            else "Markdown" if 后缀 == ".md" else "文本" if 后缀 in 可读文本 else "PDF" if 后缀 == ".pdf" else "其他")


def 读取文本(路径: Path, 最多: int = 8000) -> str:
    """把 txt/md/csv/docx/xlsx 读成文字（给模型看、给界面预览）。"""
    后缀 = 路径.suffix.lower()
    if 后缀 == ".docx":
        import docx
        文档 = docx.Document(路径)
        行们 = [p.text for p in 文档.paragraphs]
        for 表 in 文档.tables:
            行们.append("")
            行们 += [" | ".join(格.text for 格 in 行.cells) for 行 in 表.rows]
        文字 = "\n".join(行们)
    elif 后缀 in (".xlsx", ".xlsm"):
        import openpyxl
        表 = openpyxl.load_workbook(路径, read_only=True, data_only=True)
        行们 = []
        for 页 in 表.worksheets:
            行们.append(f"## {页.title}")
            for 行 in 页.iter_rows(values_only=True):
                行们.append(" | ".join("" if v is None else str(v) for v in 行))
        文字 = "\n".join(行们)
    elif 后缀 in 可读文本 or not 后缀:
        文字 = 路径.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError(f"读不了 {后缀} 文件（能读：文本、Markdown、CSV、Word、Excel）")
    return 文字 if len(文字) <= 最多 else 文字[:最多] + f"\n……（后面还有 {len(文字) - 最多} 字没显示）"


def 作品清单(最多: int = 500) -> list[dict]:
    """工作区里所有任务产出的文件（不含任务记录和浏览器资料）。"""
    根目录 = 根()
    结果 = []
    for p in 根目录.rglob("*"):
        if not p.is_file() or p.name == "任务记录.md":
            continue
        相对路径 = p.relative_to(根目录)
        if 相对路径.parts[0] == "浏览器资料" or len(相对路径.parts) < 2:
            continue
        状态 = p.stat()
        结果.append({"名字": p.name, "路径": str(p), "任务": 相对路径.parts[0], "类型": 类型(p),
                    "大小": 状态.st_size, "时间": 状态.st_mtime})
    结果.sort(key=lambda x: x["时间"], reverse=True)
    return 结果[:最多]


def 文件清单(目录: Path, 最多: int = 50) -> list[dict]:
    if not 目录.exists():
        return []
    项们 = sorted(目录.iterdir(), key=lambda p: (not p.is_dir(), p.name))[:最多]
    return [{"名字": p.name, "类型": "文件夹" if p.is_dir() else "文件",
             "大小": p.stat().st_size if p.is_file() else None, "路径": 相对(p)} for p in 项们]
