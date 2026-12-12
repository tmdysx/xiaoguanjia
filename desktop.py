"""桌面版入口：原生窗口 + 托盘常驻。

窗口有两种外壳（设置.yaml 的 桌面外壳）：
- electron（默认）：桌面壳\\main.js，「工作 → 浏览器」里嵌着真浏览器，管家通过 CDP 操作同一页
- pywebview：旧外壳（WebView2），浏览器是后台 Edge + 实时画面

- 点窗口右上角 ✕：缩到托盘，管家继续在后台运行
- 托盘图标：单击打开窗口；右键菜单可以退出
- 重复双击启动：不会开第二个，而是把已经在运行的窗口叫出来
"""
import ctypes
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

根目录 = Path(__file__).resolve().parent
日志目录 = 根目录 / "数据"
日志目录.mkdir(exist_ok=True)

# 用 pythonw 启动时没有控制台，把输出写进日志文件，出问题时可以查
if sys.stdout is None or sys.stderr is None:
    日志 = open(日志目录 / "日志.txt", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = 日志
    print(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} 启动 =====")

import pystray  # noqa: E402
import uvicorn  # noqa: E402
import webview  # noqa: E402
from PIL import Image  # noqa: E402

from run import 启动ollama  # noqa: E402
from 管家 import 服务  # noqa: E402
from 管家.配置 import 读设置  # noqa: E402

图标文件 = 根目录 / "界面" / "icon.ico"
Electron程序 = 根目录 / "桌面壳" / "node_modules" / "electron" / "dist" / "electron.exe"
互斥锁名 = "Local\\XiaoGuanJia_SingleInstance"
应用身份 = "XiaoGuanJia.Butler.Desktop"

# 声明独立的"应用身份"：否则 Windows 任务栏会按 pythonw.exe 把管家和别的 Python 程序归成一组、借用它们的图标
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(应用身份)


def 设窗口图标(句柄: int):
    """pywebview 在 Windows 上不会给窗口设图标，这里用系统接口直接设（任务栏、Alt+Tab、标题栏都会用它）。"""
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    for 类型, 尺寸指标 in ((1, 11), (0, 49)):  # ICON_BIG 用 SM_CXICON，ICON_SMALL 用 SM_CXSMICON
        边长 = user32.GetSystemMetrics(尺寸指标)
        图标 = user32.LoadImageW(None, str(图标文件), 1, 边长, 边长, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if 图标:
            user32.SendMessageW(句柄, 0x80, 类型, 图标)  # WM_SETICON


def 已有实例在运行() -> bool:
    ctypes.windll.kernel32.CreateMutexW(None, False, 互斥锁名)
    return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def 叫醒已有实例(端口: int):
    try:
        打开器 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        打开器.open(urllib.request.Request(f"http://127.0.0.1:{端口}/api/show", method="POST"), timeout=3)
    except OSError:
        pass


def 画图标() -> Image.Image:
    """读取天使图标（冠冕双翼）；缺文件时现画一份（make_icon.py）。返回给托盘用的图片。"""
    原图 = 根目录 / "界面" / "icon.png"
    if not (原图.exists() and 图标文件.exists()):
        import make_icon
        make_icon.画().save(原图)
        图 = Image.open(原图)
        图.save(图标文件, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
    return Image.open(原图).convert("RGBA").resize((256, 256), Image.LANCZOS)


class 桌面管家:
    def __init__(self):
        self.设置 = 读设置()
        self.端口 = self.设置["端口"]
        self.网址 = f"http://127.0.0.1:{self.端口}"
        self.真退出 = False
        self.提示过托盘 = False
        self.窗口 = None
        self.托盘 = None
        self.服务器 = None

    # ---------- 后端 ----------
    def 启动后端(self):
        配置 = uvicorn.Config(服务.app, host="127.0.0.1", port=self.端口, log_level="warning")
        self.服务器 = uvicorn.Server(配置)
        threading.Thread(target=self.服务器.run, daemon=True).start()
        for _ in range(100):
            if self.服务器.started:
                return True
            time.sleep(0.1)
        return False

    # ---------- 窗口 ----------
    def 显示(self):
        self.给外壳("show")
        if self.窗口:
            self.窗口.show()
            self.窗口.restore()

    def 显示后(self):
        try:
            设窗口图标(int(self.窗口.native.Handle.ToInt64()))
        except Exception as 错误:  # noqa: BLE001  设不上图标不影响使用
            print(f"[图标] 设置窗口图标失败：{错误}")

    def 关闭时(self):
        if self.真退出:
            return True
        # 不真的关，缩到托盘
        self.窗口.hide()
        if not self.提示过托盘 and self.托盘:
            self.提示过托盘 = True
            try:
                self.托盘.notify("管家还在后台待命，单击托盘图标可以再打开。", "小管家")
            except Exception:  # noqa: BLE001  某些系统不支持气泡通知
                pass
        return False

    # ---------- 托盘 ----------
    def 启动托盘(self, 图: Image.Image):
        菜单 = pystray.Menu(
            pystray.MenuItem("打开小管家", lambda: self.显示(), default=True),
            pystray.MenuItem("退出", lambda: self.退出()),
        )
        self.托盘 = pystray.Icon("xiaoguanjia", 图, "小管家", 菜单)
        self.托盘.run_detached()
        服务.系统通知 = self.通知

    def 通知(self, 标题: str, 内容: str):
        """右下角弹 Windows 通知（提醒到点时用）。"""
        try:
            self.托盘.notify(内容, 标题)
        except Exception as 错误:  # noqa: BLE001
            print(f"[通知] 弹通知失败：{错误}")

    def 退出(self):
        self.真退出 = True
        if self.托盘:
            self.托盘.stop()
        if self.服务器:
            self.服务器.should_exit = True
        self.给外壳("quit")
        if self.窗口:
            self.窗口.destroy()

    # ---------- Electron 外壳 ----------
    def 用Electron(self) -> bool:
        if str(self.设置.get("桌面外壳", "electron")).lower() != "electron":
            return False
        if not Electron程序.exists():
            print("[外壳] 没找到 桌面壳\\node_modules\\electron，退回 pywebview（在 桌面壳 文件夹里 npm install 后就能用新外壳）")
            return False
        return True

    def 运行Electron(self, 图: Image.Image):
        import socket
        import subprocess
        with socket.socket() as s:  # 找一个空闲端口给内嵌浏览器的 CDP 用（只监听本机）
            s.bind(("127.0.0.1", 0))
            cdp端口 = s.getsockname()[1]
        os.environ["XGJ_BROWSER_CDP"] = str(cdp端口)  # 管家/浏览器.py 据此改成接 Electron 里的浏览器
        环境 = dict(os.environ)
        环境.pop("ELECTRON_RUN_AS_NODE", None)
        self.外壳 = subprocess.Popen(
            [str(Electron程序), str(根目录 / "桌面壳"), f"--url={self.网址}", f"--cdp={cdp端口}",
             f"--data={日志目录 / 'electron'}", f"--icon={图标文件}", f"--parent={os.getpid()}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=环境, cwd=str(根目录), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.启动托盘(图)
        import json
        for 行 in iter(self.外壳.stdout.readline, b""):
            文字 = 行.decode("utf-8", "replace").strip()
            try:
                内容 = json.loads(文字)
                事件 = 内容.get("事件")
            except (ValueError, AttributeError):
                if 文字 and "DevTools listening" not in 文字:
                    print(f"[外壳] {文字}")
                continue
            if 事件 == "就绪":
                self.外壳命令口 = (内容.get("命令端口"), 内容.get("口令"))
                os.environ["XGJ_SHELL_CMD"] = f"{内容.get('命令端口')}:{内容.get('口令')}"  # 浏览器.py 用来问管家标签
            elif 事件 == "已隐藏":
                self.提示托盘()
            elif 事件 == "浏览器崩溃":
                print(f"[外壳] 内嵌浏览器崩溃：{文字}")
        self.外壳.wait()
        if not self.真退出:  # 外壳自己退了（崩溃或被关掉）：整个管家一起退
            print(f"[外壳] Electron 退出了，退出码 {self.外壳.returncode}")
            self.退出()

    def 给外壳(self, 命令: str):
        外壳 = getattr(self, "外壳", None)
        端口, 口令 = getattr(self, "外壳命令口", (None, None))
        if not (外壳 and 外壳.poll() is None and 端口):
            return
        try:
            打开器 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            打开器.open(urllib.request.Request(f"http://127.0.0.1:{端口}/{命令}?token={口令}", method="POST"), timeout=3)
        except OSError:
            pass

    def 提示托盘(self):
        if not self.提示过托盘 and self.托盘:
            self.提示过托盘 = True
            try:
                self.托盘.notify("管家还在后台待命，单击托盘图标可以再打开。", "小管家")
            except Exception:  # noqa: BLE001  某些系统不支持气泡通知
                pass

    # ---------- 主流程 ----------
    def 运行(self):
        if 已有实例在运行():
            叫醒已有实例(self.端口)
            return
        启动ollama(self.设置["ollama地址"])
        服务.显示窗口 = self.显示  # 必须在后端启动前设置，后端据此判断"桌面版"，不去开浏览器
        electron = self.用Electron()
        if not self.启动后端():
            ctypes.windll.user32.MessageBoxW(
                None, f"管家后台没能启动，可能是端口 {self.端口} 被占用了。\n详情见 数据\\日志.txt", "小管家", 0x10)
            return
        图 = 画图标()
        if electron:
            self.运行Electron(图)
            return
        self.窗口 = webview.create_window(
            "小管家", self.网址, width=1180, height=780, min_size=(720, 480),
            background_color="#F7F6F3", text_select=True)
        self.窗口.events.closing += self.关闭时
        self.窗口.events.shown += self.显示后
        self.启动托盘(图)
        webview.start(
            private_mode=False,                                # 记住界面偏好（面板开关、上次打开的对话）
            storage_path=str(日志目录 / "webview"),
            icon=str(图标文件),
        )
        # 窗口循环结束（真退出）
        self.退出()


if __name__ == "__main__":
    桌面管家().运行()
