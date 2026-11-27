"""「大脑」模块的后端：结构图、属性修改、看代码、改代码（语法检查 + 自动备份）、历史版本、回退、重启、轨迹和统计。

改代码的安全措施：
- 只能改 管家/*.py、工具/*.py；保存前用 Python 语法树检查，有错就不让存
- 每次保存都是一个 git 版本（数据文件夹不在版本管理里），可以看改动、一键撤销
- 每次管家成功启动，就把当时的版本记成 last-good；万一改坏了起不来，双击「恢复上一版.bat」
"""
import ast
import asyncio
import hashlib
import html
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from pygments.lexers import PythonLexer
from pygments.token import STANDARD_TYPES

from . import 积木箱, 结构
from .配置 import 根目录, 读设置
from .记忆 import 记忆库

路由 = APIRouter(prefix="/api/brain")
记忆: 记忆库 | None = None  # 由 服务.py 挂上
_无窗口 = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_标记式 = re.compile(r"^\s*#\s*【(/?)([^】]+)】")


# ---------- git ----------
def _git(*参数, 检查=True) -> str:
    r = subprocess.run(["git", "-C", str(根目录), "-c", "core.quotepath=false", *参数],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_无窗口)
    if 检查 and r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:500])
    return r.stdout


def 记成能用的版本():
    """管家成功启动后调用：把当前版本记成 last-good（恢复上一版.bat 用它）。"""
    def 做():
        try:
            if not _git("status", "--porcelain", "--", "管家", "工具", 检查=False).strip():
                _git("tag", "-f", "last-good", "HEAD")
        except Exception:  # noqa: BLE001  没装 git 也不影响管家
            pass
    threading.Thread(target=做, daemon=True).start()


# ---------- 代码文件 ----------
def _安全路径(文件: str, 要可改: bool = False) -> Path:
    p = (根目录 / 文件).resolve()
    if not p.is_relative_to(根目录) or p.suffix != ".py" or not p.is_file():
        raise HTTPException(400, "只能看本项目里的 py 文件")
    相对 = p.relative_to(根目录).as_posix()
    if 要可改 and not (相对.startswith("管家/") or 相对.startswith("工具/")):
        raise HTTPException(403, "只能改 管家/ 和 工具/ 里的文件")
    return p


def _高亮行(代码: str) -> list[str]:
    """逐行生成带颜色的 HTML（跨行的字符串、注释也能正确拆开）。"""
    行们, 当前 = [], []
    for 类型, 值 in PythonLexer().get_tokens(代码):
        类 = None
        t = 类型
        while t is not None and not 类:
            类 = STANDARD_TYPES.get(t)
            t = t.parent
        片们 = 值.split("\n")
        for i, 片 in enumerate(片们):
            if i > 0:
                行们.append("".join(当前))
                当前 = []
            if 片:
                当前.append(f'<span class="{类}">{html.escape(片)}</span>' if 类 else html.escape(片))
    if 当前:
        行们.append("".join(当前))
    原行数 = 代码.count("\n") + 1
    return (行们 + [""] * 原行数)[:原行数]


def 找标记(文字: str, 标记: str) -> tuple[int, int] | None:
    起 = None
    for i, 行 in enumerate(文字.split("\n"), 1):
        m = _标记式.match(行)
        if m and m.group(2).split()[0] == 标记:
            if not m.group(1):
                起 = i
            elif 起:
                return 起, i
    return (起, 起) if 起 else None


def 列标记(文字: str) -> list[str]:
    return [m.group(2).split()[0] for 行 in 文字.split("\n") if (m := _标记式.match(行)) and not m.group(1)]


def 找积木(名字: str) -> tuple[str, int, int] | None:
    """在 工具/*.py 里找 @积木定义(名字="xxx") 的那个函数：返回 (文件, 起, 止)。"""
    for 文件 in sorted((根目录 / "工具").glob("*.py")):
        try:
            树 = ast.parse(文件.read_text("utf-8"))
        except SyntaxError:
            continue
        for 节点 in 树.body:
            if not isinstance(节点, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for 装饰 in 节点.decorator_list:
                if isinstance(装饰, ast.Call) and any(
                        k.arg == "名字" and isinstance(k.value, ast.Constant) and k.value.value == 名字 for k in 装饰.keywords):
                    return 文件.relative_to(根目录).as_posix(), 装饰.lineno, 节点.end_lineno
    return None


# ---------- 结构图 ----------
def _读值(人格: dict, 构: dict, 设置: dict, 绑定: str):
    域, *路径 = 绑定.split(".")
    值 = {"人格": 人格, "结构": 构, "设置": 设置}[域]
    for 键 in 路径:
        值 = 值.get(键) if isinstance(值, dict) else None
    return 值


async def _本地模型们(设置: dict) -> list[str]:
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=3) as c:
            return [m["name"] for m in (await c.get(f"{设置['ollama地址']}/api/tags")).json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        return []


@路由.get("/catalog")
async def 结构图(pid: int):
    人格 = 记忆.人格(pid)
    if not 人格:
        raise HTTPException(404, "没有这个人格")
    构, 设置 = 结构.读结构(人格), 读设置()
    列们 = []
    for 列名, 部件们 in 结构.部件目录:
        方块们 = []
        for 部 in 部件们:
            方块 = {k: v for k, v in 部.items() if k != "代码"}
            方块["代码"] = {"文件": 部["代码"][0], "标记": 部["代码"][1]} if 部.get("代码") else None
            if 部.get("绑定"):
                方块["值"] = _读值(人格, 构, 设置, 部["绑定"])
            if 部.get("附加"):
                方块["附加值"] = _读值(人格, 构, 设置, 部["附加"]["绑定"])
            if 部.get("规则键"):
                方块["规则文字"] = 结构.规则文字(记忆, 部["规则键"])
            方块们.append(方块)
        if 列名 == "上下文组装":  # 自定义规则也是方块
            for i, 规则 in enumerate(构["自定义规则"]):
                方块们.insert(-4, {"id": f"自定义{i}", "名称": 规则.get("名字") or "自定义规则", "类型": "自定义规则",
                                 "序号": i, "值": 规则.get("开", True), "内容": 规则.get("内容", ""),
                                 "代码": {"文件": "管家/大脑.py", "标记": "大脑:规则段"},
                                 "说明": "你自己加的规则，会放进这个人格的上下文里。只对这个人格有效。"})
        列们.append({"名称": 列名, "方块": 方块们})
    积木们 = 积木箱.清单(设置)["积木"]
    return {"人格": 人格, "结构": 构, "列": 列们, "积木": 积木们,
            "模型们": await _本地模型们(设置), "全局模型": 设置["模型"], "全局历史条数": 设置["历史条数"]}


class 改动资料(BaseModel):
    绑定: str
    值: object = None


def _设嵌套(字典: dict, 路径: list[str], 值):
    for 键 in 路径[:-1]:
        字典 = 字典.setdefault(键, {})
    字典[路径[-1]] = 值


@路由.patch("/persona/{pid}")
async def 改结构(pid: int, 改动: 改动资料):
    人格 = 记忆.人格(pid)
    if not 人格:
        raise HTTPException(404, "没有这个人格")
    域, *路径 = 改动.绑定.split(".")
    if 域 == "人格" and 路径 and 路径[0] in ("人设", "温度", "深度思考", "积木"):
        值 = 改动.值
        if 路径[0] == "温度":
            值 = max(0.0, min(1.0, float(值)))
        if 路径[0] == "人设" and not str(值).strip():
            raise HTTPException(400, "人设不能为空")
        记忆.改人格(pid, **{路径[0]: 值})
    elif 域 == "结构" and 路径 and 路径[0] in 结构.默认结构:
        新结构 = dict(人格.get("结构") or {})
        _设嵌套(新结构, 路径, 改动.值)
        记忆.改人格(pid, 结构=新结构)
    elif 域 == "规则库" and 路径 and 路径[0] in 结构.默认规则:
        if not str(改动.值 or "").strip():
            raise HTTPException(400, "规则不能为空")
        记忆.设规则(路径[0], 结构.默认规则[路径[0]][0], str(改动.值))
    elif 域 == "规则库恢复" and 路径 and 路径[0] in 结构.默认规则:
        名字, 内容 = 结构.默认规则[路径[0]]
        记忆.设规则(路径[0], 名字, 内容, 改过=False)
    else:
        raise HTTPException(400, f"不能改 {改动.绑定}")
    return {"好": True}


# ---------- 看代码 ----------
@路由.get("/files")
async def 文件列表():
    结果 = []
    for 目录 in ("管家", "工具"):
        for p in sorted((根目录 / 目录).glob("*.py")):
            文字 = p.read_text("utf-8", errors="replace")
            结果.append({"文件": p.relative_to(根目录).as_posix(), "行数": 文字.count("\n") + 1,
                       "标记": 列标记(文字), "说明": (ast.get_docstring(ast.parse(文字)) or "").split("\n")[0]
                       if 文字.strip() else ""})
    return {"文件": 结果}


@路由.get("/code")
async def 看代码(文件: str = "", 标记: str = "", 积木: str = ""):
    if 积木:
        找到 = 找积木(积木)
        if not 找到:
            raise HTTPException(404, f"没找到积木「{积木}」的代码")
        文件, 起, 止 = 找到
    p = _安全路径(文件)
    文字 = p.read_text("utf-8", errors="replace")
    if not 积木:
        起, 止 = (找标记(文字, 标记) if 标记 else None) or (0, 0)
    相对 = p.relative_to(根目录).as_posix()
    return {"文件": 相对, "行": _高亮行(文字), "起": 起, "止": 止,
            "哈希": hashlib.sha1(文字.encode("utf-8")).hexdigest(), "原文": 文字,
            "可改": 相对.startswith(("管家/", "工具/")), "改完要重启": 相对.startswith("管家/")}


class 保存资料(BaseModel):
    文件: str
    内容: str
    哈希: str
    说明: str = ""


@路由.put("/code")
async def 改代码(资料: 保存资料):
    p = _安全路径(资料.文件, 要可改=True)
    旧 = p.read_text("utf-8", errors="replace")
    if hashlib.sha1(旧.encode("utf-8")).hexdigest() != 资料.哈希:
        raise HTTPException(409, "这个文件在你打开之后被改过了，请重新打开再改")
    新 = 资料.内容.replace("\r\n", "\n")
    try:
        ast.parse(新)
    except SyntaxError as 错误:
        raise HTTPException(400, f"语法错误，第 {错误.lineno} 行：{错误.msg}（没有保存）") from None
    相对 = p.relative_to(根目录).as_posix()
    # 先确保旧版本已经在版本管理里（万一之前有没提交的改动）
    _git("add", "--", 相对, 检查=False)
    _git("commit", "-q", "-m", f"保存前的备份：{相对}", "--", 相对, 检查=False)
    换行 = "\r\n" if b"\r\n" in p.read_bytes() else "\n"  # 保持原来的换行符，不然整个文件都算"改过"
    p.write_text(新, "utf-8", newline=换行)
    _git("add", "--", 相对)
    _git("commit", "-q", "-m", f"改 {相对}：{资料.说明.strip() or '在大脑模块里修改'}", "--", 相对, 检查=False)
    结果 = {"好": True, "改完要重启": 相对.startswith("管家/")}
    if 相对.startswith("工具/"):  # 积木改完马上重新加载
        积木箱.加载全部(强制=True)
        结果["积木错误"] = 积木箱.清单(读设置())["错误"]
    return 结果


# ---------- 历史版本 ----------
@路由.get("/history")
async def 历史版本():
    try:
        原 = _git("log", "-n", "80", "--date=format:%m-%d %H:%M", "--format=@@%H|%ad|%s", "--name-only", "--", ".")
    except RuntimeError as 错误:
        raise HTTPException(500, f"读不了版本记录：{错误}") from None
    版本们 = []
    for 块 in 原.split("@@")[1:]:
        行们 = [l for l in 块.strip().split("\n") if l.strip()]
        哈希, 时间, 说明 = (行们[0].split("|", 2) + ["", ""])[:3]
        版本们.append({"版本": 哈希, "短": 哈希[:7], "时间": 时间, "说明": 说明, "文件": 行们[1:]})
    能用 = _git("rev-parse", "-q", "--verify", "last-good", 检查=False).strip()
    return {"版本": 版本们, "能用的版本": 能用}


@路由.get("/diff")
async def 看改动(版本: str):
    if not re.fullmatch(r"[0-9a-f]{7,40}", 版本):
        raise HTTPException(400, "版本号不对")
    return {"改动": _git("show", "--format=%s%n%ad%n", "--date=format:%Y-%m-%d %H:%M", "--unified=2", 版本)[:200000]}


class 版本资料(BaseModel):
    版本: str


@路由.post("/revert")
async def 撤销版本(资料: 版本资料):
    if not re.fullmatch(r"[0-9a-f]{7,40}", 资料.版本):
        raise HTTPException(400, "版本号不对")
    文件们 = _git("show", "--name-only", "--format=", 资料.版本).split()
    try:
        _git("revert", "--no-edit", 资料.版本)
    except RuntimeError as 错误:
        _git("revert", "--abort", 检查=False)
        raise HTTPException(409, f"撤销不了（后来又改过同一处）：{错误}") from None
    if any(f.startswith("工具/") for f in 文件们):
        积木箱.加载全部(强制=True)
    return {"好": True, "改完要重启": any(f.startswith("管家/") for f in 文件们)}


@路由.post("/restart")
async def 重启():
    """重启管家：先起一个小进程，它等现在这个管家完全退出（单实例锁放开）后再启动新的，然后自己退出。"""
    py = 根目录 / ".venv" / "Scripts" / "pythonw.exe"
    if not py.exists():
        py = Path(sys.executable)
    等了再起 = ("import sys, time, ctypes, subprocess\n"
            "k = ctypes.windll.kernel32\n"
            "h = k.OpenProcess(0x00100000, False, int(sys.argv[1]))\n"  # SYNCHRONIZE
            "if h: k.WaitForSingleObject(h, 20000)\n"
            "time.sleep(1.5)\n"
            "subprocess.Popen([sys.argv[2], 'desktop.py'], cwd=sys.argv[3])\n")
    标志 = (_无窗口 | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
          | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0))
    参数 = [str(py), "-c", 等了再起, str(os.getpid()), str(py), str(根目录)]
    try:
        subprocess.Popen(参数, cwd=str(根目录), creationflags=标志, close_fds=True)
    except OSError:  # 不允许脱离作业对象时，去掉这个标志再试
        subprocess.Popen(参数, cwd=str(根目录), creationflags=标志 & ~getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0),
                         close_fds=True)
    threading.Timer(0.6, lambda: os._exit(0)).start()
    return {"好": True}


# ---------- 轨迹和统计 ----------
@路由.get("/traces")
async def 轨迹(pid: int, 部件: str = "", 条数: int = 30):
    全部 = 记忆.轨迹列表(pid, 200)
    if 部件 == "半途催促":
        全部 = [t for t in 全部 if t["催促"]]
    elif 部件 == "失败提示":
        全部 = [t for t in 全部 if not t["成功"]]
    elif 部件.startswith("积木:"):
        名 = 部件[3:]
        全部 = [t for t in 全部 if any(j["名字"] == 名 for s in t["步骤"] for j in s["积木"])]
    return {"轨迹": 全部[:条数]}


@路由.get("/stats")
async def 统计(pid: int):
    全部 = 记忆.轨迹列表(pid, 300)
    积木统计: dict[str, dict] = {}
    纠正 = 0
    for t in 全部:
        for s in t["步骤"]:
            for j in s["积木"]:
                项 = 积木统计.setdefault(j["名字"], {"次数": 0, "成功": 0})
                项["次数"] += 1
                项["成功"] += 1 if j["成功"] else 0
                纠正 += 1 if j.get("原名") else 0
    n = len(全部)
    return {
        "回答次数": n,
        "平均用时": round(sum(t["用时"] for t in 全部) / n, 1) if n else None,
        "平均步数": round(sum(len(t["步骤"]) for t in 全部) / n, 1) if n else None,
        "成功率": round(sum(t["成功"] for t in 全部) / n, 3) if n else None,
        "被催促": sum(1 for t in 全部 if t["催促"]),
        "积木名被纠正": 纠正,
        "积木": sorted(({"名字": k, **v, "成功率": round(v["成功"] / v["次数"], 3)} for k, v in 积木统计.items()),
                     key=lambda x: -x["次数"]),
    }


def 挂到(app, 记忆库实例):
    global 记忆
    记忆 = 记忆库实例
    app.include_router(路由)
