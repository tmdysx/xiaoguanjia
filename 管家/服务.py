"""网页服务：提供界面、对话目录、状态，以及实时对话通道（WebSocket）。

桌面版由 desktop.py 启动；也可以单独以网页方式运行：python run.py
"""
import asyncio
import base64
import binascii
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import webbrowser
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.routing import Route

from pathlib import Path
from urllib.parse import quote

from . import 人格 as 人格模块
from . import 上下文 as 上下文模块
from . import 圆桌, 大脑, 大脑页, 对外MCP, 工作区, 模型, 积木箱, 确认, 结构, 语音
from .配置 import 图片目录, 界面目录, 根目录, 读设置
from .记忆 import 记忆库

记忆 = 记忆库()
人格模块.初始化(记忆)
模型.记用量 = 记忆.记用量  # 每调用一次模型记一笔 token 用量，「用量」模块里看
端口 = 读设置()["端口"]
本机来源 = {f"http://127.0.0.1:{端口}", f"http://localhost:{端口}"}
本机主机 = {f"127.0.0.1:{端口}", f"localhost:{端口}"}
允许的图片 = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}

# 桌面版会把"显示窗口""系统通知"的函数挂到这里；网页版为 None
显示窗口: Callable[[], None] | None = None
系统通知: Callable[[str, str], None] | None = None

# 所有打开着的界面（可能同时开了桌面窗口和浏览器），提醒要发给每一个
在线界面: set[WebSocket] = set()


async def 广播(事件: dict):
    for ws in list(在线界面):
        try:
            await ws.send_json(事件)
        except Exception:  # noqa: BLE001  断开的连接直接跳过
            在线界面.discard(ws)


async def 提醒巡逻():
    """每 5 秒看一眼有没有到点的提醒。管家没开着时错过的提醒，下次启动会补上（标明晚了多久）。"""
    while True:
        try:
            现在 = time.time()
            for 提醒 in 记忆.到期提醒(现在):
                晚了 = int((现在 - 提醒["时间"]) // 60)
                if 提醒["重复"] == "每天":
                    下次 = 提醒["时间"]
                    while 下次 <= 现在:
                        下次 += 86400
                    记忆.改提醒(提醒["id"], 时间=下次)
                else:
                    记忆.改提醒(提醒["id"], 状态="已提醒")
                说明 = f"（晚了 {晚了} 分钟，刚才管家没开着）" if 晚了 >= 2 else ""
                print(f"[提醒] {提醒['内容']}{说明}")
                await 广播({"类型": "提醒", "id": 提醒["id"], "内容": 提醒["内容"], "说明": 说明})
                await 广播({"类型": "刷新面板"})
                if 系统通知:
                    系统通知("小管家提醒您", 提醒["内容"] + 说明)
        except Exception as 错误:  # noqa: BLE001  巡逻不能停
            print(f"[提醒] 巡逻出错：{错误}")
        await asyncio.sleep(5)


def _忽略断线(循环, 上下文):
    # 浏览器刷新或关闭时，Windows 会报"远程主机强迫关闭连接"，属于正常现象
    if isinstance(上下文.get("exception"), ConnectionResetError):
        return
    循环.default_exception_handler(上下文)


@asynccontextmanager
async def 生命周期(_app):
    asyncio.get_running_loop().set_exception_handler(_忽略断线)
    if 显示窗口 is None:  # 网页版
        设置 = 读设置()
        地址 = f"http://127.0.0.1:{设置['端口']}"
        print(f"\n  小管家（网页版）已启动：{地址}\n  关闭这个窗口就会停止管家。\n")
        if 设置["自动打开浏览器"] and not os.environ.get("XGJ_NO_BROWSER"):
            threading.Timer(1.0, webbrowser.open, args=(地址,)).start()
    积木箱.加载全部(强制=True)
    确认.广播 = 广播
    确认.提醒主人 = _提醒主人确认
    巡逻 = asyncio.create_task(提醒巡逻())
    async with MCP管理器.run():
        print(f"  MCP 服务：http://127.0.0.1:{端口}/mcp")
        大脑页.记成能用的版本()  # 能走到这里说明程序没改坏：记成"恢复上一版.bat"能回到的版本
        yield
    巡逻.cancel()


def _提醒主人确认(标题: str, 内容: str):
    if 系统通知:
        系统通知(标题, 内容)
    if 显示窗口:
        显示窗口()


async def _刷新界面():
    await 广播({"类型": "刷新面板"})


MCP管理器 = 对外MCP.建立(记忆, _刷新界面)
app = FastAPI(lifespan=生命周期)
大脑页.挂到(app, 记忆)
app.router.routes.append(Route("/mcp", endpoint=对外MCP.MCP入口(MCP管理器), methods=["GET", "POST", "DELETE"]))


@app.middleware("http")
async def 只认本机(request: Request, call_next):
    """防止恶意网页借你的浏览器偷偷操作管家：只接受本机地址、本机页面发来的请求。"""
    主机 = request.headers.get("host", "")
    来源 = request.headers.get("origin")
    if 主机 not in 本机主机 or (来源 and 来源 not in 本机来源):
        return JSONResponse({"错误": "只接受本机请求"}, status_code=403)
    响应 = await call_next(request)
    if request.url.path.startswith("/ui/"):  # 界面文件每次都核对一下，更新后不会还用旧的
        响应.headers["Cache-Control"] = "no-cache"
    return 响应


@app.get("/")
async def 首页():
    return FileResponse(界面目录 / "index.html", headers={"Cache-Control": "no-cache"})


# ---------- 对话目录 ----------
@app.get("/api/conversations")
async def 对话列表(q: str = ""):
    return {"对话": 记忆.对话列表(q.strip()), "最近": 记忆.最近对话()}


@app.get("/api/conversations/{cid}")
async def 打开对话(cid: int):
    对话id = cid
    对话 = 记忆.对话(对话id)
    if not 对话:
        raise HTTPException(404, "对话不存在")
    对话["标题"] = 对话["标题"] or 记忆._备用标题(对话id)
    return {"对话": 对话, "消息": 记忆.消息列表(对话id)}


class 对话修改(BaseModel):
    标题: str | None = None
    置顶: bool | None = None
    人格id: int | None = None


@app.patch("/api/conversations/{cid}")
async def 修改对话(cid: int, 修改: 对话修改):
    对话id = cid
    if not 记忆.对话(对话id):
        raise HTTPException(404, "对话不存在")
    if 修改.人格id is not None and not 记忆.人格(修改.人格id):
        raise HTTPException(400, "没有这个人格")
    记忆.改对话(对话id, 标题=修改.标题, 置顶=修改.置顶, 人格id=修改.人格id)
    return 记忆.对话(对话id)


# ---------- 人格 ----------
class 人格资料(BaseModel):
    名字: str | None = None
    颜色: str | None = None
    简介: str | None = None
    人设: str | None = None
    积木: list[str] | None = None
    深度思考: bool | None = None
    温度: float | None = None


@app.get("/api/personas")
async def 人格列表():
    return {"人格": 记忆.人格列表(), "积木": 积木箱.清单(读设置())["积木"]}


@app.post("/api/personas")
async def 新建人格(资料: 人格资料):
    数据 = {k: v for k, v in 资料.model_dump().items() if v is not None}
    数据.setdefault("名字", "新人格")
    数据.setdefault("人设", f"你是\"{数据['名字']}\"。\n\n## 工作方式\n- \n\n## 说话方式\n- {人格模块.通用规则}")
    数据.setdefault("积木", ["记住", "查记事"])
    人格id = 记忆.加人格(**数据, 排序=100)
    return 记忆.人格(人格id)


@app.patch("/api/personas/{pid}")
async def 修改人格(pid: int, 资料: 人格资料):
    if not 记忆.人格(pid):
        raise HTTPException(404, "没有这个人格")
    数据 = 资料.model_dump()
    if 数据.get("名字") is not None and not 数据["名字"].strip():
        raise HTTPException(400, "名字不能为空")
    记忆.改人格(pid, **数据)
    return 记忆.人格(pid)


@app.delete("/api/personas/{pid}")
async def 删除人格(pid: int):
    人格 = 记忆.人格(pid)
    if not 人格:
        raise HTTPException(404, "没有这个人格")
    if 人格["内置"]:
        raise HTTPException(400, "内置人格不能删除，可以改成你想要的样子")
    记忆.删人格(pid)
    记忆._执行("UPDATE 对话 SET 人格id=? WHERE 人格id=?", (记忆.默认人格()["id"], pid))
    return {"好": True}


@app.post("/api/personas/{pid}/reset")
async def 恢复人格(pid: int):
    if not 人格模块.恢复默认(记忆, pid):
        raise HTTPException(400, "只有内置人格能恢复默认")
    return 记忆.人格(pid)


@app.delete("/api/conversations/{cid}")
async def 删除对话(cid: int):
    对话id = cid
    记忆.删对话(对话id)
    return {"好": True}


# ---------- 状态 ----------
def _显存() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        输出 = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout.strip().splitlines()[0]
        已用, 总共 = (int(x) for x in 输出.split(","))
        return {"已用": round(已用 / 1024, 1), "总共": round(总共 / 1024, 1)}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


# ---------- 用量 ----------
def _零点(年: int, 月: int, 日: int) -> float:
    return time.mktime((年, 月, 日, 0, 0, 0, 0, 0, -1))


def _日期(串: str) -> tuple[int, int, int]:
    try:
        年, 月, 日 = (int(x) for x in 串.split("-"))
        time.mktime((年, 月, 日, 0, 0, 0, 0, 0, -1))
        return 年, 月, 日
    except (ValueError, OverflowError) as 错误:
        raise HTTPException(400, "日期格式应该是 2026-12-01") from 错误


@app.get("/api/usage")
async def 用量总览(范围: str = "过去一年"):
    """热力图用：范围 = 过去一年 或 某一年（2026）。日期都按本机时间。"""
    现在 = time.localtime()
    明天 = _零点(现在.tm_year, 现在.tm_mon, 现在.tm_mday + 1)
    if 范围 == "过去一年":
        开始, 结束 = 明天 - 365 * 86400, 明天
        开始 = _零点(*time.localtime(开始 + 43200)[:3])  # 夏令时之类的偏差对齐到零点
    else:
        if not 范围.isdigit():
            raise HTTPException(400, "范围应该是「过去一年」或年份")
        开始, 结束 = _零点(int(范围), 1, 1), _零点(int(范围) + 1, 1, 1)
    今天 = _零点(现在.tm_year, 现在.tm_mon, 现在.tm_mday)
    return {
        "范围": 范围, "开始": time.strftime("%Y-%m-%d", time.localtime(开始)),
        "结束": time.strftime("%Y-%m-%d", time.localtime(结束 - 1)),
        "今天": time.strftime("%Y-%m-%d", 现在),
        "年份": 记忆.用量年份(), "每天": 记忆.每天用量(开始, 结束), "合计": 记忆.用量合计(开始, 结束),
        "每月": 记忆.分段用量(开始, 结束, "%Y-%m"), "每年": 记忆.分段用量(0, 明天, "%Y"),
        "概览": {"今天": 记忆.用量合计(今天, 明天), "近7天": 记忆.用量合计(今天 - 6 * 86400, 明天),
                "本月": 记忆.用量合计(_零点(现在.tm_year, 现在.tm_mon, 1), 明天),
                "今年": 记忆.用量合计(_零点(现在.tm_year, 1, 1), 明天), "全部": 记忆.用量合计(0, 明天)},
    }


@app.get("/api/usage/detail")
async def 用量明细(日: str, 粒度: str = "日"):
    """日 = 那一天（按小时）；月 = 日所在的月（按天）；年 = 日所在的年（按月）。"""
    年, 月, 号 = _日期(日)
    if 粒度 == "年":
        明细 = 记忆.区间用量(_零点(年, 1, 1), _零点(年 + 1, 1, 1), "%Y-%m", 要调用=False)
    elif 粒度 == "月":
        明细 = 记忆.区间用量(_零点(年, 月, 1), _零点(年, 月 + 1, 1), "%Y-%m-%d", 要调用=False)
    else:
        明细 = 记忆.区间用量(_零点(年, 月, 号), _零点(年, 月, 号 + 1), "%H")
    名字 = {p["id"]: (p["名字"], p["颜色"]) for p in 记忆.人格列表()}
    for 项 in 明细["按人格"]:
        项["名字"], 项["颜色"] = 名字.get(项["键"], ("（没有人格）" if 项["键"] is None else "已删除的人格", ""))
    for 项 in 明细["调用"]:
        项["人格"] = 名字.get(项["人格id"], ("", ""))[0]
    return 明细


@app.get("/api/status")
async def 状态():
    设置 = 读设置()
    return {"模型": 设置["模型"], "上下文": 设置["上下文"], "桌面版": 显示窗口 is not None,
            "ollama": await 模型.状态(设置["ollama地址"]),
            "显存": await asyncio.to_thread(_显存)}


@app.post("/api/show")
async def 显示():
    """再次双击启动时，新进程调用这个接口，让已经在运行的管家把窗口显示出来。"""
    if 显示窗口:
        显示窗口()
        return {"好": True}
    return {"好": False}


# ---------- 图片 ----------
def _存图片(数据网址: str) -> str | None:
    """把浏览器发来的 data:image/...;base64,... 存成文件，返回文件名。"""
    try:
        头, 数据 = 数据网址.split(",", 1)
        类型 = 头.removeprefix("data:").split(";")[0]
        if 类型 not in 允许的图片:
            return None
        原始 = base64.b64decode(数据, validate=True)
    except (ValueError, binascii.Error):
        return None
    if len(原始) > 20 * 1024 * 1024:
        return None
    名 = f"{uuid.uuid4().hex}.{允许的图片[类型]}"
    (图片目录 / 名).write_bytes(原始)
    return 名


class 截图资料(BaseModel):
    图: str                  # data:image/png;base64,...
    网址: str = ""
    标题: str = ""
    方式: str = "这一屏"
    对话id: int | None = None


def _解图(数据网址: str) -> tuple[str, bytes]:
    """data:image/...;base64,... → (类型, 字节)；不对就 400。"""
    try:
        头, 数据 = 数据网址.split(",", 1)
        类型 = 头.removeprefix("data:").split(";")[0]
        原始 = base64.b64decode(数据, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(400, "截图数据不对") from None
    if 类型 not in 允许的图片 or len(原始) > 40 * 1024 * 1024:
        raise HTTPException(400, "截图格式不对或太大")
    return 类型, 原始


def _截图目录(对话id: int | None, 子目录: str) -> Path:
    """有任务就放 任务文件夹/子目录；还没有任务就放 工作区/子目录/日期。"""
    任务 = 记忆.对话任务(对话id) if 对话id else None
    if 任务 and Path(任务["文件夹"]).exists():
        目录 = Path(任务["文件夹"]) / 子目录
    else:
        目录 = 工作区.根() / 子目录 / time.strftime("%Y-%m-%d")
    目录.mkdir(parents=True, exist_ok=True)
    return 目录


@app.post("/api/screenshot")
async def 收截图(资料: 截图资料):
    """「工作」里点截图：图存进当前任务的 截图 文件夹，识别出文字，另存一份同名的文字文档（.md）。
    界面把这份文档当作「附上的作品」发给管家 —— 管家读的是文字，不用自己看图。"""
    类型, 原始 = _解图(资料.图)
    目录 = _截图目录(资料.对话id, "截图")
    名 = time.strftime("截图_%H%M%S")
    图路径 = 工作区.不重名(目录 / f"{名}.{允许的图片[类型]}")
    图路径.write_bytes(原始)
    from 工具.看图 import _识别整图
    try:
        文字 = (await asyncio.to_thread(_识别整图, 图路径)).strip()
    except Exception as 错误:  # noqa: BLE001  识别失败也保留截图
        文字 = f"（识别文字失败：{str(错误).splitlines()[0][:100]}）"
    文档 = 图路径.with_suffix(".md")
    文档.write_text(
        f"# {资料.标题.strip() or '网页截图'}\n\n- 来源：{资料.网址}\n- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- 截法：{资料.方式}\n- 截图文件：{图路径.name}\n\n## 识别出的文字\n\n{文字 or '（没有识别到文字）'}\n",
        encoding="utf-8")
    return {"文档": str(文档), "图片": str(图路径), "名字": 文档.name, "字数": len(文字), "摘录": 文字[:300]}


class 切商品资料(BaseModel):
    段们: list[str]          # 一屏一屏的截图 data:image/jpeg;base64,...
    页宽: float              # 截图时网页的宽度（CSS 像素），用来把卡片坐标换算成图片像素
    卡片们: list[dict]       # [{段, x, y, w, h, 名字, 价格}]：在第 段 屏里的位置，CSS 像素
    网址: str = ""
    标题: str = ""
    对话id: int | None = None


@app.post("/api/products")
async def 切商品(资料: 切商品资料):
    """「工作 → 浏览器 → 截图 ▾ → 切商品」：每张商品卡片从它完整露出来的那一屏截图里裁出来，再写一份商品汇总表。"""
    from PIL import Image

    from 工具.切商品 import 切成小图
    if not 资料.卡片们 or not 资料.段们 or 资料.页宽 <= 0:
        raise HTTPException(400, "没有要切的商品")
    用到 = {int(k.get("段", 0)) for k in 资料.卡片们}
    图们 = {i: Image.open(io.BytesIO(_解图(资料.段们[i])[1])) for i in 用到 if 0 <= i < len(资料.段们)}
    卡片们 = [k for k in 资料.卡片们[:300] if int(k.get("段", 0)) in 图们]
    目录 = 工作区.不重名(_截图目录(资料.对话id, "商品") / time.strftime("商品_%H%M%S"))
    结果 = await asyncio.to_thread(切成小图, 图们, 卡片们, 目录, {i: 图.width / 资料.页宽 for i, 图 in 图们.items()},
                                 资料.网址, 资料.标题)
    return {"汇总": 结果["汇总"], "名字": Path(结果["汇总"]).name, "个数": len(结果["小图们"]), "文件夹": str(目录)}


def _附上作品(路径们: list, 图片: list) -> str:
    """把作品附进对话：图片直接给模型看；文字类文件把内容（前 4000 字）附在消息后面。"""
    说明们 = []
    for 路径 in 路径们[:6]:
        try:
            p = 工作区.解析(str(路径))
        except PermissionError:
            continue
        if not p.is_file():
            continue
        if 工作区.类型(p) == "图片":
            名 = f"{uuid.uuid4().hex}{p.suffix.lower()}"
            shutil.copyfile(p, 图片目录 / 名)
            图片.append(名)
            说明们.append(f"【附上的作品】图片：{p}（已附在消息里）")
            continue
        try:
            内容 = 工作区.读取文本(p, 4000)
        except ValueError:
            内容 = "（这种文件读不了内容，只能用文件路径）"
        说明们.append(f"【附上的作品】文件：{p}\n内容：\n{内容}")
    return "\n\n".join(说明们)


app.mount("/img", StaticFiles(directory=图片目录), name="图片")
app.mount("/ui", StaticFiles(directory=界面目录), name="界面")



# ---------- 面板：提醒、记事、积木 ----------
@app.get("/api/panel")
async def 面板():
    return {
        "提醒": [{**r, "显示时间": 大脑.时间文字(r["时间"])} for r in 记忆.待提醒列表()],
        "记事": 记忆.查记事(条数=50),
        "积木": 积木箱.清单(读设置()),
    }


@app.get("/api/workspace")
async def 工作区面板(cid: int | None = None):
    任务 = 记忆.对话任务(cid) if cid else None
    return {
        "根目录": str(工作区.根()),
        "当前任务": {**任务, "文件": 工作区.文件清单(Path(任务["文件夹"]))} if 任务 and Path(任务["文件夹"]).exists() else None,
        "最近任务": [{**t, "存在": Path(t["文件夹"]).exists()} for t in 记忆.最近任务(8)],
    }


def _任务概况(t: dict) -> dict:
    文件夹 = Path(t["文件夹"])
    对话 = 记忆.对话(t["对话id"]) if t["对话id"] else None
    记录 = 文件夹 / "任务记录.md"
    return {**t, "存在": 文件夹.exists(),
            "文件数": sum(1 for p in 文件夹.rglob("*") if p.is_file() and p.name != "任务记录.md") if 文件夹.exists() else 0,
            "对话标题": (对话 or {}).get("标题") or (记忆._备用标题(t["对话id"]) if 对话 else ""),
            "人格id": (对话 or {}).get("人格id"),
            "更新时间": 记录.stat().st_mtime if 记录.exists() else t["创建时间"]}


@app.get("/api/tasks")
async def 任务列表():
    return {"任务": [_任务概况(t) for t in 记忆.最近任务(100)]}


class 任务资料(BaseModel):
    名字: str
    对话id: int | None = None


@app.post("/api/tasks")
async def 新建任务(资料: 任务资料):
    """在"工作"里开工时，给这个对话建好任务文件夹（之后的截图、文件都放这里）。"""
    if 资料.对话id and (已有 := 记忆.对话任务(资料.对话id)) and Path(已有["文件夹"]).exists():
        return _任务概况(已有)
    文件夹 = 工作区.新任务(记忆, 资料.名字.strip() or "新任务", 资料.对话id)
    return _任务概况(记忆.对话任务(资料.对话id) if 资料.对话id else
                     next(t for t in 记忆.最近任务(5) if t["文件夹"] == str(文件夹)))


@app.get("/api/tasks/{tid}")
async def 任务详情(tid: int):
    t = 记忆.任务(tid)
    if not t:
        raise HTTPException(404, "没有这个任务")
    概况 = _任务概况(t)
    文件夹 = Path(t["文件夹"])
    步骤 = []
    记录 = 文件夹 / "任务记录.md"
    if 记录.exists():
        for 行 in 记录.read_text("utf-8", errors="replace").splitlines():
            if m := re.match(r"^- (\d\d:\d\d:\d\d) ([✓✗]) \*\*(.+?)\*\*（(.*?)）→ (.*)$", 行):
                步骤.append({"时间": m[1], "成功": m[2] == "✓", "积木": m[3], "参数": m[4][:200], "结果": m[5][:300]})
    文件 = [{"名字": p.name, "路径": str(p), "类型": 工作区.类型(p), "大小": p.stat().st_size}
            for p in sorted(文件夹.rglob("*")) if p.is_file() and p.name != "任务记录.md"] if 文件夹.exists() else []
    return {**概况, "步骤": 步骤, "文件": 文件}


@app.get("/api/works")
async def 作品列表():
    return {"作品": await asyncio.to_thread(工作区.作品清单), "根目录": str(工作区.根())}


def _作品路径(路径: str) -> Path:
    try:
        p = 工作区.解析(路径)
    except PermissionError as 错误:
        raise HTTPException(403, str(错误)) from None
    if not p.is_file():
        raise HTTPException(404, "文件不存在")
    return p


@app.get("/api/works/preview")
async def 作品预览(路径: str):
    p = _作品路径(路径)
    类型 = 工作区.类型(p)
    if 类型 == "图片":
        return {"类型": 类型, "地址": f"/api/works/file?路径={quote(str(p))}"}
    if 类型 == "Excel":
        import openpyxl
        def 读表():
            簿 = openpyxl.load_workbook(p, read_only=True, data_only=True)
            return [{"名字": 页.title, "行": [["" if v is None else str(v) for v in 行]
                                           for 行, _ in zip(页.iter_rows(values_only=True), range(300))]}
                    for 页 in 簿.worksheets]
        return {"类型": 类型, "表": await asyncio.to_thread(读表)}
    try:
        return {"类型": 类型, "文字": await asyncio.to_thread(工作区.读取文本, p, 30000)}
    except ValueError as 错误:
        return {"类型": 类型, "文字": None, "说明": str(错误)}


@app.get("/api/works/file")
async def 作品文件(路径: str):
    p = _作品路径(路径)
    if 工作区.类型(p) != "图片":
        raise HTTPException(400, "只能直接显示图片")
    return FileResponse(p)


class 路径请求(BaseModel):
    路径: str


@app.post("/api/reveal")
async def 在文件夹中显示(请求: 路径请求):
    p = _作品路径(请求.路径)
    subprocess.Popen(["explorer", "/select,", str(p)])
    return {"好": True}


class 打开请求(BaseModel):
    路径: str


@app.post("/api/open")
async def 打开路径(请求: 打开请求):
    """用默认程序打开工作区里的文件或文件夹（不在工作区里的一律拒绝）。"""
    try:
        工作区.打开(Path(请求.路径))
    except (PermissionError, FileNotFoundError, OSError) as 错误:
        raise HTTPException(400, str(错误)) from None
    return {"好": True}


@app.delete("/api/reminders/{rid}")
async def 取消提醒(rid: int):
    记忆.改提醒(rid, 状态="已取消")
    await 广播({"类型": "刷新面板"})
    return {"好": True}


@app.get("/api/memories")
async def 记忆列表(范围: str = "全部", q: str = ""):
    """范围：全部 / 共享 / 人格id（数字，只看这个人格自己的）。"""
    if 范围.isdigit():
        条目 = 记忆.查记事(q.strip(), 条数=500, 人格id=int(范围), 范围="自己")
    else:
        条目 = 记忆.查记事(q.strip(), 条数=500, 范围="共享" if 范围 == "共享" else "全部")
    统计 = {"全部": 0, "共享": 0}
    for 行 in 记忆._执行("SELECT 人格id, COUNT(*) AS 数 FROM 记事 WHERE 已删除=0 GROUP BY 人格id").fetchall():
        统计["全部"] += 行["数"]
        统计["共享" if 行["人格id"] is None else str(行["人格id"])] = 行["数"]
    return {"记忆": 条目, "数量": 统计}


class 记忆资料(BaseModel):
    内容: str | None = None
    标签: str | None = None
    归属: str | None = None  # "共享" 或 人格id


def _归属(归属: str | None):
    if 归属 in (None, "", "共享"):
        return None
    if not (str(归属).isdigit() and 记忆.人格(int(归属))):
        raise HTTPException(400, "没有这个人格")
    return int(归属)


@app.post("/api/memories")
async def 新增记忆(资料: 记忆资料):
    if not (资料.内容 or "").strip():
        raise HTTPException(400, "内容不能为空")
    记事id = 记忆.加记事(资料.内容, 资料.标签 or "", 人格id=_归属(资料.归属))
    await 广播({"类型": "刷新面板"})
    return 记忆.记事(记事id)


@app.patch("/api/memories/{nid}")
async def 修改记忆(nid: int, 资料: 记忆资料):
    if not 记忆.记事(nid):
        raise HTTPException(404, "没有这条记忆")
    if 资料.内容 is not None and not 资料.内容.strip():
        raise HTTPException(400, "内容不能为空")
    记忆.改记事(nid, 内容=资料.内容, 标签=资料.标签,
               人格id=_归属(资料.归属) if 资料.归属 is not None else "不改")
    await 广播({"类型": "刷新面板"})
    return 记忆.记事(nid)


@app.delete("/api/notes/{nid}")
async def 删除记事(nid: int):
    记忆.删记事(nid)
    await 广播({"类型": "刷新面板"})
    return {"好": True}


# ---------- 上下文 ----------
def _上下文(cid: int | None, pid: int | None):
    设置 = 读设置()
    人格 = 记忆.人格(pid) if pid else None
    if cid and not 记忆.对话(cid):
        raise HTTPException(404, "对话不存在")
    return 大脑.拼消息(记忆, cid, 设置, 人格=人格), 设置


@app.get("/api/context")
async def 上下文明细(cid: int | None = None, pid: int | None = None):
    """这次（下一句话）会发给模型的内容：各部分 token、每条消息在不在上下文里。"""
    (消息, 明细, _), 设置 = await asyncio.to_thread(_上下文, cid, pid)
    在内 = set(明细.pop("在上下文的消息id"))
    起点 = (明细["摘要"] or {}).get("截至消息id", 0)
    清单 = []
    for m in (记忆.消息列表(cid) if cid else []):
        清单.append({"id": m["id"], "角色": m["角色"], "人格id": m.get("人格id"), "摘录": m["内容"][:80],
                   "token": 上下文模块.估(m["内容"]) + sum(上下文模块.估(t["结果"]) for t in m.get("工具") or []),
                   "工具": [t["名字"] for t in m.get("工具") or []], "图片": len(m["图片"]),
                   "固定": bool(m.get("固定")), "排除": bool(m.get("排除")),
                   "状态": "在上下文" if m["id"] in 在内 else "已移除" if m.get("排除")
                   else "已压缩" if m["id"] <= 起点 else "挤出"})
    return {**明细, "消息": 清单, "自动压缩": 设置.get("自动压缩", 0.75), "可选长度": [16384, 32768, 65536]}


@app.get("/api/context/raw")
async def 上下文原文(cid: int | None = None, pid: int | None = None):
    """一字不差地展示会发给模型的内容（图片用 [图片] 代替）。"""
    (消息, 明细, 工具描述), _ = await asyncio.to_thread(_上下文, cid, pid)
    段们 = []
    for m in 消息:
        头 = {"system": "【系统】", "user": "【主人】", "assistant": "【管家】", "tool": f"【工具结果：{m.get('tool_name', '')}】"}[m["role"]]
        正文 = m.get("content") or ""
        if m.get("tool_calls"):
            正文 += "（调用工具：" + "、".join(f"{c['function']['name']} {json.dumps(c['function']['arguments'], ensure_ascii=False)}"
                                       for c in m["tool_calls"]) + "）"
        if m.get("images"):
            正文 += f"\n[图片 × {len(m['images'])}]"
        段们.append(f"{头}\n{正文}")
    工具 = "\n".join(f"- {t['function']['name']}：{t['function']['description'][:80]}" for t in 工具描述)
    return {"原文": "\n\n".join(段们), "工具说明": 工具, "合计": 明细["合计"]}


class 消息修改(BaseModel):
    固定: bool | None = None
    排除: bool | None = None


@app.patch("/api/messages/{mid}")
async def 修改消息(mid: int, 修改: 消息修改):
    if not 记忆.消息(mid):
        raise HTTPException(404, "没有这条消息")
    记忆.改消息(mid, 固定=修改.固定, 排除=修改.排除)
    return {"好": True}


@app.post("/api/context/{cid}/compress")
async def 手动压缩(cid: int):
    if not 记忆.对话(cid):
        raise HTTPException(404, "对话不存在")
    try:
        结果 = await 上下文模块.压缩(记忆, cid)
    except 模型.模型错误 as 错误:
        raise HTTPException(500, str(错误)) from None
    return 结果 or {"压缩条数": 0, "说明": f"对话还很短（不超过 {上下文模块.保留最近条数} 条），不用压缩"}


@app.delete("/api/context/{cid}/summary")
async def 撤销压缩(cid: int):
    记忆.删摘要(cid)
    return {"好": True}


class 长度设置(BaseModel):
    上下文: int


@app.post("/api/settings/context")
async def 改上下文长度(资料: 长度设置):
    """改 设置.yaml 里的上下文长度（只替换那一行，保留注释）。"""
    if 资料.上下文 not in (16384, 32768, 65536):
        raise HTTPException(400, "只能选 16K、32K、64K")
    文件 = 根目录 / "设置.yaml"
    文字 = 文件.read_text("utf-8")
    新 = re.sub(r"(?m)^上下文:\s*\d+", f"上下文: {资料.上下文}", 文字)
    if 新 == 文字 and f"上下文: {资料.上下文}" not in 文字:
        新 = 文字.rstrip() + f"\n上下文: {资料.上下文}\n"
    文件.write_text(新, "utf-8")
    return {"上下文": 资料.上下文}


# ---------- 语音输入 ----------
@app.post("/api/voice/start")
async def 开始录音():
    try:
        await asyncio.to_thread(语音.录音机.开始)
    except Exception as 错误:  # noqa: BLE001  没有麦克风、被系统禁止等
        raise HTTPException(400, f"打不开麦克风：{错误}。请检查 Windows 设置 → 隐私和安全性 → 麦克风，"
                                 "允许桌面应用访问麦克风") from None
    return 语音.录音机.状态()


@app.get("/api/voice/status")
async def 录音状态():
    return 语音.录音机.状态()


@app.post("/api/voice/stop")
async def 停止录音(转写: bool = True):
    数据 = await asyncio.to_thread(语音.录音机.停止)
    秒数 = round(len(数据) / 语音.采样率, 1)
    if not 转写 or not 语音.有声音(数据):
        return {"文字": "", "秒数": 秒数, "说明": "" if not 转写 else "没听到声音（麦克风太小声或没接好？）"}
    文件 = await asyncio.to_thread(语音.存录音, 数据)
    try:
        文字 = await 语音.转文字(数据)
    except 模型.模型错误 as 错误:
        raise HTTPException(500, str(错误)) from None
    return {"文字": 文字, "秒数": 秒数, "文件": 文件, "说明": "" if 文字 else "没听清说了什么"}


class 音频上传(BaseModel):
    名字: str = "音频"
    数据: str  # data:audio/...;base64,...


@app.post("/api/voice/file")
async def 转写音频文件(上传: 音频上传):
    try:
        原始 = base64.b64decode(上传.数据.split(",", 1)[-1], validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(400, "音频数据不对") from None
    if len(原始) > 100 * 1024 * 1024:
        raise HTTPException(400, "音频太大了（超过 100MB）")
    try:
        数据 = await asyncio.to_thread(语音.读音频, 原始)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "读不了这个音频文件，支持 wav、mp3、flac、ogg") from None
    秒数 = round(len(数据) / 语音.采样率, 1)
    文字 = await 语音.转文字(数据)
    return {"文字": 文字, "秒数": 秒数, "名字": 上传.名字, "说明": "" if 文字 else "没听到有人说话"}


# ---------- 圆桌会议 ----------
class 会议资料(BaseModel):
    议题: str
    参与: list[int]
    主持: int | None = None


@app.get("/api/meetings")
async def 会议列表():
    return {"会议": 记忆.会议列表()}


@app.post("/api/meetings")
async def 新建会议(资料: 会议资料):
    参与 = [i for i in dict.fromkeys(资料.参与) if (p := 记忆.人格(i)) and 结构.读结构(p)["输入"]["圆桌"]]
    if not 资料.议题.strip() or len(参与) < 2:
        raise HTTPException(400, "要有议题，并且至少选两个人格")
    主持 = 资料.主持 if 资料.主持 and 记忆.人格(资料.主持) else 记忆.默认人格()["id"]
    return 记忆.会议(记忆.新会议(资料.议题, 参与[:5], 主持))


@app.get("/api/meetings/{mid}")
async def 会议详情(mid: int):
    会议 = 记忆.会议(mid)
    if not 会议:
        raise HTTPException(404, "没有这场会议")
    return 会议


@app.delete("/api/meetings/{mid}")
async def 删除会议(mid: int):
    记忆.删会议(mid)
    return {"好": True}


@app.post("/api/meetings/{mid}/save")
async def 会议存为作品(mid: int):
    if not 记忆.会议(mid):
        raise HTTPException(404, "没有这场会议")
    return {"文件": str(await asyncio.to_thread(圆桌.存为作品, 记忆, mid))}


@app.websocket("/ws/meeting/{mid}")
async def 会议通道(ws: WebSocket, mid: int):
    if ws.headers.get("origin") not in 本机来源 or ws.headers.get("host") not in 本机主机:
        await ws.close(code=1008)
        return
    await ws.accept()
    插话们: list[str] = []
    进行中: asyncio.Task | None = None

    def 取插话():
        话们 = list(插话们)
        插话们.clear()
        return 话们

    async def 跑(生成器):
        try:
            async for 事件 in 生成器:
                await ws.send_json(事件)
            await ws.send_json({"类型": "空闲"})
        except asyncio.CancelledError:
            await ws.send_json({"类型": "空闲", "停止": True})
            raise
        except 模型.模型错误 as 错误:
            await ws.send_json({"类型": "错误", "文字": str(错误)})
            await ws.send_json({"类型": "空闲"})

    try:
        while True:
            收到 = await ws.receive_json()
            类型 = 收到.get("类型")
            忙 = 进行中 and not 进行中.done()
            if 类型 == "插话" and (话 := str(收到.get("文字", "")).strip()):
                if 忙:
                    插话们.append(话)
                    await ws.send_json({"类型": "已收到插话", "内容": 话})
                else:  # 会议没在进行：直接记下，下一轮大家会看到
                    发言id = 记忆.加发言(mid, None, 话, max((f["轮"] for f in 记忆.会议(mid)["发言"]), default=0))
                    await ws.send_json({"类型": "插话", "发言id": 发言id, "内容": 话})
            elif 类型 == "停止" and 忙:
                进行中.cancel()
            elif 类型 in ("开会", "总结") and not 忙:
                生成器 = (圆桌.开会(记忆, mid, max(1, min(5, int(收到.get("轮数", 1)))), 取插话)
                         if 类型 == "开会" else 圆桌.总结(记忆, mid))
                进行中 = asyncio.create_task(跑(生成器))
    except WebSocketDisconnect:
        if 进行中 and not 进行中.done():
            进行中.cancel()


# ---------- 浏览器直播（工作 → 浏览器） ----------
@app.websocket("/ws/browser")
async def 浏览器通道(ws: WebSocket):
    if ws.headers.get("origin") not in 本机来源 or ws.headers.get("host") not in 本机主机:
        await ws.close(code=1008)
        return
    await ws.accept()
    from .浏览器 import 浏览器
    循环 = asyncio.get_running_loop()
    最新: dict = {}
    有新帧 = asyncio.Event()

    def 收帧(图, 网址):  # 在浏览器线程里被调用：只留最新一帧，转回本线程发送
        最新["帧"] = (图, 网址)
        循环.call_soon_threadsafe(有新帧.set)

    async def 发帧():
        while True:
            await 有新帧.wait()
            有新帧.clear()
            图, 网址 = 最新.pop("帧", (None, None))
            if 图:
                await ws.send_json({"类型": "帧", "图": 图, "网址": 网址})

    发送任务 = None
    try:
        await ws.send_json({"类型": "状态", "文字": "正在启动管家浏览器…"})
        await 浏览器.加观众(收帧)
        await ws.send_json({"类型": "状态", "文字": ""})
        发送任务 = asyncio.create_task(发帧())
        while True:
            动作 = await ws.receive_json()
            try:
                网址 = await 浏览器.操作(动作)
                if 动作.get("类型") in ("打开", "后退", "前进", "刷新"):
                    await ws.send_json({"类型": "网址", "网址": 网址})
            except Exception as 错误:  # noqa: BLE001
                await ws.send_json({"类型": "状态", "文字": f"操作失败：{str(错误).splitlines()[0][:200]}"})
    except WebSocketDisconnect:
        pass
    except Exception as 错误:  # noqa: BLE001
        try:
            await ws.send_json({"类型": "状态", "文字": f"浏览器出错：{str(错误).splitlines()[0][:200]}"})
        except Exception:  # noqa: BLE001
            pass
    finally:
        if 发送任务:
            发送任务.cancel()
        await 浏览器.减观众(收帧)


# ---------- 实时对话 ----------
# 【服务:对话通道】
@app.websocket("/ws")
async def 对话通道(ws: WebSocket):
    # 浏览器允许任何网页连本机的 WebSocket，所以必须自己检查来源
    if ws.headers.get("origin") not in 本机来源 or ws.headers.get("host") not in 本机主机:
        await ws.close(code=1008)
        return
    await ws.accept()
    在线界面.add(ws)
    当前任务: asyncio.Task | None = None
    等确认: dict[str, asyncio.Future] = {}

    async def 请求确认(名字: str, 参数: dict, 说明: str) -> bool:
        """弹确认卡片，等主人点"确认"或"取消"；5 分钟没回应就当取消。"""
        请求id = uuid.uuid4().hex[:8]
        答复 = asyncio.get_running_loop().create_future()
        等确认[请求id] = 答复
        await ws.send_json({"类型": "确认请求", "请求id": 请求id, "名字": 名字, "参数": 参数, "说明": 说明})
        try:
            return await asyncio.wait_for(答复, timeout=300)
        except asyncio.TimeoutError:
            return False
        finally:
            等确认.pop(请求id, None)

    async def 生成回答(对话id: int, 需要标题: bool, 思考: bool = False):
        全文, 工具记录, 思考过程 = [], [], []
        要压缩 = False
        人格 = 人格模块.对话的人格(记忆, 对话id)
        await ws.send_json({"类型": "人格", "对话id": 对话id, "人格id": 人格["id"]})
        try:
            async for 事件 in 大脑.回答(记忆, 对话id, 请求确认, 思考=思考, 人格=人格):
                类型 = 事件["类型"]
                if 类型 == "片段":
                    全文.append(事件["文字"])
                elif 类型 == "思考":
                    思考过程.append(事件["文字"])
                elif 类型 == "工具结束":
                    工具记录.append(事件)
                elif 类型 == "完成":
                    消息id = 记忆.加消息(对话id, "assistant", "".join(全文), 统计=事件["统计"], 工具=事件["工具"],
                                       思考=事件["思考"], 人格id=人格["id"])
                    await ws.send_json({**事件, "对话id": 对话id, "消息id": 消息id, "人格id": 人格["id"]})
                    if 事件["工具"]:
                        await 广播({"类型": "刷新面板"})
                    要压缩 = 事件["上下文"]["需要压缩"]
                    continue
                await ws.send_json({**事件, "对话id": 对话id})
        except asyncio.CancelledError:
            if 全文 or 工具记录 or 思考过程:
                记忆.加消息(对话id, "assistant", "".join(全文) + "\n\n（已停止）", 统计={"已停止": True},
                           工具=[{"名字": t["名字"], "参数": {}, "成功": t["成功"], "结果": t["结果"]} for t in 工具记录],
                           思考="".join(思考过程).strip(), 人格id=人格["id"])
            await ws.send_json({"类型": "已停止", "对话id": 对话id})
            raise
        except 模型.模型错误 as 错误:
            await ws.send_json({"类型": "错误", "对话id": 对话id, "文字": str(错误)})
            return
        if 需要标题:  # 起标题单独跑，不占着"正在回答"，主人可以马上接着说
            asyncio.create_task(发标题(对话id))
        if 要压缩:  # 上下文快满了：后台把较早的对话压成摘要
            asyncio.create_task(自动压缩(对话id))

    async def 自动压缩(对话id: int):
        try:
            结果 = await 上下文模块.压缩(记忆, 对话id)
            if 结果:
                await ws.send_json({"类型": "已压缩", "对话id": 对话id, **结果, "自动": True})
        except Exception as 错误:  # noqa: BLE001
            print(f"[上下文] 自动压缩失败：{错误}")

    async def 发标题(对话id: int):
        try:
            标题 = await 大脑.起标题(记忆, 对话id)
            await ws.send_json({"类型": "标题", "对话id": 对话id, "标题": 标题})
        except Exception as 错误:  # noqa: BLE001
            print(f"[标题] 起标题失败：{错误}")

    try:
        while True:
            收到 = await ws.receive_json()
            类型 = 收到.get("类型")
            if 类型 == "停止":
                for 答复 in 等确认.values():  # 停止时，等着的确认一律当取消
                    if not 答复.done():
                        答复.set_result(False)
                if 当前任务 and not 当前任务.done():
                    当前任务.cancel()
                continue
            if 类型 == "确认答复":
                答复 = 等确认.get(收到.get("请求id"))
                if 答复 and not 答复.done():
                    答复.set_result(bool(收到.get("同意")))
                else:  # 不是这个窗口的对话发起的，可能是外部 agent（MCP）在等
                    确认.答复(str(收到.get("请求id")), bool(收到.get("同意")))
                continue
            if 类型 != "发送":
                continue
            if 当前任务 and not 当前任务.done():
                await ws.send_json({"类型": "错误", "文字": "上一句还没说完，稍等或先点停止"})
                continue
            文字 = (收到.get("文字") or "").strip()
            图片 = [名 for 网址 in (收到.get("图片") or [])[:4] if (名 := _存图片(网址))]
            附件说明 = await asyncio.to_thread(_附上作品, 收到.get("作品") or [], 图片)
            if 附件说明:
                文字 = (文字 + "\n\n" + 附件说明).strip()
            if not 文字 and not 图片:
                continue
            对话id = 收到.get("对话id")
            if not (isinstance(对话id, int) and 记忆.对话(对话id)):
                对话id = 记忆.新对话()  # 第一次发消息时才真正建对话，避免空对话堆积
            人格id = 收到.get("人格id")
            if isinstance(人格id, int) and 记忆.人格(人格id):
                记忆.改对话(对话id, 人格id=人格id)
            elif not 记忆.对话(对话id).get("人格id"):
                记忆.改对话(对话id, 人格id=记忆.默认人格()["id"])
            对话 = 记忆.对话(对话id)
            消息id = 记忆.加消息(对话id, "user", 文字 or "请看这张图", 图片=图片)
            await ws.send_json({"类型": "已收到", "对话id": 对话id, "消息id": 消息id, "图片": 图片})
            当前任务 = asyncio.create_task(生成回答(对话id, 需要标题=not 对话["标题"], 思考=bool(收到.get("思考"))))
    except WebSocketDisconnect:
        if 当前任务 and not 当前任务.done():
            当前任务.cancel()
    finally:
        在线界面.discard(ws)
# 【/服务:对话通道】
