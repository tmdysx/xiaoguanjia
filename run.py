"""启动入口（文件名用英文，方便 启动管家.bat 调用）。
负责：设置窗口标题 → 确保 Ollama 在运行 → 启动管家网页服务。"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from 管家.配置 import 读设置


def 设标题(标题: str):
    if os.name == "nt":
        ctypes.windll.kernel32.SetConsoleTitleW(标题)


def ollama在线(地址: str) -> bool:
    try:
        # 本机地址不走代理
        打开器 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        打开器.open(f"{地址}/api/version", timeout=2)
        return True
    except OSError:
        return False


def 启动ollama(地址: str):
    if ollama在线(地址):
        return
    print("正在启动 Ollama...")
    托盘程序 = r"D:\Ollama\app\ollama app.exe"
    if os.path.exists(托盘程序):
        subprocess.Popen([托盘程序])
    elif shutil.which("ollama"):
        subprocess.Popen(["ollama", "serve"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        print("没找到 Ollama，请先安装：https://ollama.com")
        return
    for _ in range(30):
        if ollama在线(地址):
            print("Ollama 已启动。")
            return
        time.sleep(0.5)
    print("Ollama 启动有点慢，管家先开着，稍后会自动连上。")


if __name__ == "__main__":
    设标题("小管家")
    设置 = 读设置()
    启动ollama(设置["ollama地址"])
    from 管家 import 服务
    import uvicorn
    try:
        uvicorn.run(服务.app, host="127.0.0.1", port=设置["端口"], log_level="warning")
    except KeyboardInterrupt:
        pass
    sys.exit(0)
