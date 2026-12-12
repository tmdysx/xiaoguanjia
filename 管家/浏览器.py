"""管家专用的 Edge 浏览器（Playwright 驱动）。

- 用你电脑上已装的 Edge，但浏览器资料单独存放在 工作区\\浏览器资料，和你平时的 Edge 完全分开
- 你在它里面登录过的网站，管家之后就能用这个登录状态；管家不碰密码
- Playwright 跑在独立线程里（Windows 上它需要 Proactor 事件循环），对外提供 async 接口
- 闲置 10 分钟自动关掉浏览器，省内存

用 Electron 外壳时（desktop.py 设了环境变量 XGJ_BROWSER_CDP），不再自己开 Edge，
而是通过 CDP 接上外壳里内嵌的那个浏览器（「工作 → 浏览器」里你看到的那一页）：
- 只有一个标签页（Electron 不支持从外面开新标签），打开网址都在这一页里跳转
- 登录状态存在 数据 文件夹下的 electron 里
"""
import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import 工作区
from .配置 import 读设置

闲置关闭秒数 = 600


def _问外壳(命令: str) -> dict:
    """给 Electron 外壳的命令口发命令（端口和口令由 desktop.py 放在环境变量 XGJ_SHELL_CMD 里）。"""
    import json
    import os
    import urllib.request
    端口, _, 口令 = os.environ.get("XGJ_SHELL_CMD", "").partition(":")
    if not 端口.isdigit():
        raise RuntimeError("桌面外壳还没启动好，过几秒再试")
    打开器 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    请求 = urllib.request.Request(f"http://127.0.0.1:{端口}/{命令}?token={口令}", method="POST")
    with 打开器.open(请求, timeout=10) as 回应:
        return json.loads(回应.read().decode("utf-8"))


def 外壳CDP端口() -> str | None:
    """在 Electron 外壳里运行时，内嵌浏览器的 CDP 端口；否则 None（用自己开的 Edge）。"""
    import os
    端口 = os.environ.get("XGJ_BROWSER_CDP", "")
    return 端口 if 端口.isdigit() else None


def _普通Edge身份() -> str:
    """按本机 Edge 的真实版本号，拼一个和普通 Edge 一模一样的 User-Agent。"""
    import os
    import re
    版本 = "131.0.0.0"
    for 目录 in (r"C:\Program Files (x86)\Microsoft\Edge\Application", r"C:\Program Files\Microsoft\Edge\Application"):
        try:
            候选 = sorted((d for d in os.listdir(目录) if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", d)),
                        key=lambda v: [int(x) for x in v.split(".")])
            if 候选:
                版本 = 候选[-1]
                break
        except OSError:
            continue
    主版本 = 版本.split(".")[0]
    return (f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{主版本}.0.0.0 Safari/537.36 Edg/{版本}")


class _浏览器线程:
    def __init__(self):
        self._循环: asyncio.AbstractEventLoop | None = None
        self._线程: threading.Thread | None = None
        self._pw = None
        self._上下文 = None
        self._最近使用 = 0.0
        self._锁: asyncio.Lock | None = None
        # 直播：把浏览器画面传到桌面端显示
        self._观众: set[Callable] = set()
        self._直播页 = None
        self._直播会话 = None
        self._外壳 = None      # Electron 模式：connect_over_cdp 得到的浏览器
        self._外壳页 = None    # Electron 模式：内嵌的那一页

    def _确保线程(self):
        if self._线程 and self._线程.is_alive():
            return
        就绪 = threading.Event()

        def 跑():
            self._循环 = asyncio.ProactorEventLoop()
            asyncio.set_event_loop(self._循环)
            self._锁 = asyncio.Lock()
            self._循环.call_soon(就绪.set)
            self._循环.create_task(self._闲置巡逻())
            self._循环.run_forever()

        self._线程 = threading.Thread(target=跑, name="管家浏览器", daemon=True)
        self._线程.start()
        就绪.wait(10)

    async def _闲置巡逻(self):
        while True:
            await asyncio.sleep(30)
            if self._上下文 and not self._观众 and time.time() - self._最近使用 > 闲置关闭秒数:
                await self._关闭()

    async def _关闭(self):
        if self._外壳 is not None:  # Electron 模式：只断开连接，浏览器本身是外壳的，不能关
            try:
                await self._pw.stop()
            except Exception:  # noqa: BLE001
                pass
            self._上下文 = self._pw = self._外壳 = self._外壳页 = None
            return
        try:
            if self._上下文:
                await self._上下文.close()
            if self._pw:
                await self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self._上下文 = self._pw = None

    async def _拿上下文(self):
        if self._上下文:
            return self._上下文
        if self._pw:  # 浏览器被手动关掉过，残留的 Playwright 先收拾干净
            await self._关闭()
        from playwright.async_api import async_playwright
        设置 = 读设置()
        资料 = 工作区.根() / "浏览器资料"
        资料.mkdir(exist_ok=True)
        self._pw = await async_playwright().start()
        if 外壳CDP端口():
            return await self._接外壳()
        try:
            self._上下文 = await self._启动(资料, 设置)
        except Exception as 错误:
            await self._关闭()
            if "exitCode=21" in str(错误):
                raise RuntimeError("管家浏览器的资料正被另一个程序占用（可能同时开着两个管家），关掉另一个再试") from None
            raise
        # 主人手动关掉浏览器窗口时，记下来，下次用时重新打开
        self._上下文.on("close", lambda *_: setattr(self, "_上下文", None))
        # 开了新标签页（比如积木在截图），直播画面跟过去
        self._上下文.on("page", lambda 页: asyncio.ensure_future(self._换直播页(页)) if self._观众 else None)
        return self._上下文

    async def _接外壳(self):
        try:
            self._外壳 = await self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{外壳CDP端口()}", timeout=15000)
            页 = await self._找外壳页()
        except Exception:
            await self._关闭()
            raise
        self._外壳.on("disconnected", lambda *_: setattr(self, "_上下文", None))
        self._上下文 = 页.context
        return self._上下文

    async def _找外壳页(self):
        """外壳里有好几个标签，管家只用标着「管家」的那个：先问外壳它的 CDP targetId（没有的话外壳会新开一个），
        再在 Playwright 的页面里找 targetId 对得上的那一页。"""
        目标 = (await asyncio.to_thread(_问外壳, "butler-tab"))["targetId"]
        if not hasattr(self, "_页编号"):
            self._页编号 = {}  # Page → targetId（查过的记下来）
        for _ in range(40):  # 刚开的标签要等一会儿才出现在 Playwright 里
            for 上下文 in self._外壳.contexts:
                for 页 in 上下文.pages:
                    if 页.is_closed():
                        continue
                    if 页 not in self._页编号:
                        try:
                            会话 = await 上下文.new_cdp_session(页)
                            self._页编号[页] = (await 会话.send("Target.getTargetInfo"))["targetInfo"]["targetId"]
                            await 会话.detach()
                        except Exception:  # noqa: BLE001  页面正在跳转或刚关掉
                            continue
                    if self._页编号[页] == 目标:
                        self._外壳页 = 页
                        return 页
            await asyncio.sleep(0.2)
        raise RuntimeError("没找到桌面窗口里管家用的标签页（外壳可能还没启动好），过几秒再试")

    async def _启动(self, 资料, 设置):
        return await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(资料), channel="msedge",
            headless=not 设置.get("浏览器显示窗口", False),
            viewport={"width": 1280, "height": 860}, locale="zh-CN",
            user_agent=_普通Edge身份(),  # 后台运行时浏览器会自报 "HeadlessEdg"，网站一看就知道是机器人
            args=["--disable-blink-features=AutomationControlled"],
        )

    # ---------- 工作页：打开网页、点击、输入、截当前页 都在这同一个标签页上 ----------
    async def 工作页(self, 上下文):
        if self._外壳 is not None:  # 每次都问一下：主人可能换了管家标签，或者把它关了
            return await self._找外壳页()
        页 = getattr(self, "_工作页", None)
        if 页 is None or 页.is_closed():
            页 = await 上下文.new_page()
            self._工作页 = 页
        return 页

    # ---------- 直播 ----------
    def _活动页(self):
        页们 = [p for p in (self._上下文.pages if self._上下文 else []) if not p.is_closed()]
        return 页们[-1] if 页们 else None

    async def _换直播页(self, 页=None):
        if not self._观众 or not self._上下文:
            return
        页 = 页 or self._活动页() or await self._上下文.new_page()
        if 页 is self._直播页:
            return
        await self._停直播()
        try:
            会话 = await self._上下文.new_cdp_session(页)
        except Exception:  # noqa: BLE001  页面刚好关掉了
            return
        self._直播页, self._直播会话 = 页, 会话

        async def 收帧(参数):
            for 观众 in list(self._观众):
                try:
                    观众(参数["data"], 页.url)
                except Exception:  # noqa: BLE001
                    self._观众.discard(观众)
            try:
                await 会话.send("Page.screencastFrameAck", {"sessionId": 参数["sessionId"]})
            except Exception:  # noqa: BLE001
                pass

        会话.on("Page.screencastFrame", lambda 参数: asyncio.ensure_future(收帧(参数)))
        页.on("close", lambda *_: asyncio.ensure_future(self._直播页关了(页)))
        await 会话.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1280,
                                                   "maxHeight": 860, "everyNthFrame": 1})

    async def _直播页关了(self, 页):
        if 页 is self._直播页:
            self._直播页 = self._直播会话 = None
            await self._换直播页()

    async def _停直播(self):
        if self._直播会话:
            try:
                await self._直播会话.send("Page.stopScreencast")
                await self._直播会话.detach()
            except Exception:  # noqa: BLE001
                pass
        self._直播页 = self._直播会话 = None

    async def 加观众(self, 收帧: Callable[[str, str], None]):
        """收帧(jpeg的base64, 网址) 会在浏览器线程里被调用，要自己转到别的事件循环。"""
        async def 做(上下文):
            self._观众.add(收帧)
            await self._换直播页()
        await self.运行(做)

    async def 减观众(self, 收帧):
        self._观众.discard(收帧)
        if not self._观众 and self._循环:
            asyncio.run_coroutine_threadsafe(self._停直播(), self._循环)

    async def 操作(self, 动作: dict):
        """把桌面端画面上的点击、输入、滚动转发给网页。坐标是 0～1 的比例。"""
        async def 做(上下文):
            页 = self._直播页 or self._活动页() or await self.工作页(上下文)
            宽高 = 页.viewport_size or {"width": 1280, "height": 860}
            类型 = 动作.get("类型")
            if 类型 == "点击":
                await 页.mouse.click(float(动作["x"]) * 宽高["width"], float(动作["y"]) * 宽高["height"])
            elif 类型 == "滚动":
                await 页.mouse.move(float(动作.get("x", .5)) * 宽高["width"], float(动作.get("y", .5)) * 宽高["height"])
                await 页.mouse.wheel(0, float(动作.get("dy", 0)))
            elif 类型 == "输入":
                await 页.keyboard.type(str(动作.get("文字", ""))[:2000])
            elif 类型 == "按键":
                await 页.keyboard.press(str(动作.get("键", "")))
            elif 类型 == "打开":
                网址 = str(动作.get("网址", "")).strip()
                if 网址:
                    await 页.goto(网址 if 网址.startswith(("http://", "https://")) else "https://" + 网址,
                                 wait_until="domcontentloaded", timeout=45000)
            elif 类型 == "后退":
                await 页.go_back()
            elif 类型 == "前进":
                await 页.go_forward()
            elif 类型 == "刷新":
                await 页.reload()
            return 页.url
        return await self.运行(做, 超时=60)

    async def _执行(self, 做事: Callable[[Any], Awaitable[Any]]):
        async with self._锁:
            self._最近使用 = time.time()
            上下文 = await self._拿上下文()
            try:
                return await 做事(上下文)
            except Exception as 错误:
                if "closed" in str(错误).lower():  # 浏览器刚好被手动关了：重开再试一次
                    self._上下文 = None
                    return await 做事(await self._拿上下文())
                raise
            finally:
                self._最近使用 = time.time()

    async def 运行(self, 做事: Callable[[Any], Awaitable[Any]], 超时: float = 90):
        """在浏览器线程里执行 做事(浏览器上下文)，从任何事件循环里 await 都行。"""
        self._确保线程()
        未来 = asyncio.run_coroutine_threadsafe(asyncio.wait_for(self._执行(做事), 超时), self._循环)
        return await asyncio.wrap_future(未来)


浏览器 = _浏览器线程()


async def 去网址(页, 网址: str):
    """在给定标签页里打开网址，等页面基本加载完。"""
    if not 网址.startswith(("http://", "https://")):
        网址 = "https://" + 网址
    try:
        await 页.goto(网址, wait_until="domcontentloaded", timeout=45000)
    except Exception as 错误:
        原因 = str(错误).split("\n")[0]
        if "ERR_CONNECTION" in 原因 or "ERR_NAME" in 原因 or "ERR_TIMED_OUT" in 原因 or "Timeout" in 原因:
            raise ConnectionError(f"打不开 {网址}：网络连不上（检查网络或代理设置）。原始错误：{原因}") from None
        raise
    await 等稳定(页)


验证特征 = ("i am human", "check the box to continue", "verify you are human", "are you a robot", "captcha",
          "unusual traffic", "人机验证", "验证码", "滑动验证", "请完成安全验证", "拖动滑块", "请验证您是真人")


async def 人机验证(页) -> str | None:
    """页面是不是人机验证（验证码）页。是的话返回给模型的说明 —— 管家不能也不该自己去过验证。"""
    try:
        文字 = (await 页.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 3000)")).lower()
        网址 = 页.url.lower()
    except Exception:  # noqa: BLE001
        return None
    if any(词 in 文字 for 词 in 验证特征) or "/checkpoint" in 网址 or "captcha" in 网址:
        return ("网站弹出了人机验证（验证码），你不能自己去点或绕过它。请停止操作，告诉主人："
                "请到桌面端「工作 → 浏览器」的画面里亲手完成验证，完成后跟我说「继续」。")
    try:
        标题 = (await 页.title()).lower()
    except Exception:  # noqa: BLE001
        标题 = ""
    if any(词 in 标题 for 词 in ("error page", "access denied", "robot check", "pardon our interruption",
                                 "403 forbidden", "blocked", "访问被拒绝", "访问受限")):
        return ("网站拦截了这次自动访问（页面标题：" + 标题[:40] + "）。不要反复重试，告诉主人：这个网站暂时不让管家访问，"
                "可以过一会儿再试，或者请主人在「工作 → 浏览器」里先手动打开一次这个网站，或者换一个网站。")
    return None


async def 等稳定(页, 最长毫秒: int = 8000):
    try:
        await 页.wait_for_load_state("networkidle", timeout=最长毫秒)
    except Exception:  # noqa: BLE001  有的网站一直在加载广告，等不到 networkidle 也没关系
        pass


def 是外壳页(页) -> bool:
    return 页 is not None and 页 is 浏览器._外壳页


async def 关页(页):
    """用完关掉 新页面 开的标签页；Electron 模式下那是唯一的内嵌页，不关。"""
    if 是外壳页(页):
        return
    await 页.close()


async def 新页面(上下文, 网址: str):
    """开一个新标签页打开网址（截网页、读网页指定了网址时用，用完要 关页）。
    Electron 模式下没有新标签，直接在内嵌的那一页里打开（你在「工作 → 浏览器」里能看到）。"""
    if 浏览器._外壳 is not None:
        页 = await 浏览器.工作页(上下文)
        await 去网址(页, 网址)
        return 页
    页 = await 上下文.new_page()
    try:
        await 去网址(页, 网址)
    except Exception:
        await 页.close()
        raise
    return 页


# 提取网页正文：只要"看得见"的文字（用渲染后的 innerText），再去掉导航、页头、页脚、侧栏
提取正文脚本 = """
() => {
  const 根 = document.querySelector('article') || document.querySelector('main') || document.body;
  let 文字 = 根.innerText || '';
  const 杂项 = 根.querySelectorAll('nav, footer, header, aside, [role=navigation], [role=banner], [role=contentinfo], #navFooter, #nav-belt, #nav-main, #skiplink');
  for (const e of 杂项) {
    const 段 = (e.innerText || '').trim();
    if (段.length > 15) 文字 = 文字.split(段).join('');
  }
  return 文字.replace(/[ \\t\\u00a0]+/g, ' ').replace(/ *\\n */g, '\\n').replace(/\\n{3,}/g, '\\n\\n').trim();
}
"""
