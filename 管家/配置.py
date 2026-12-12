"""读取 设置.yaml 和 人设.md。每次调用都重新读，所以改完文件下一句话就生效。"""
from pathlib import Path

import yaml

根目录 = Path(__file__).resolve().parent.parent
数据目录 = 根目录 / "数据"
图片目录 = 数据目录 / "图片"
界面目录 = 根目录 / "界面"

默认设置 = {
    "模型": "huihui_ai/gemma-4-abliterated:E4B-qat",
    "ollama地址": "http://127.0.0.1:11434",
    "上下文": 32768,
    "温度": 0.7,
    "历史条数": 40,
    "回答预留": 4096,
    "自动压缩": 0.75,
    "带图消息数": 2,
    "端口": 8770,
    "自动打开浏览器": True,
    "桌面外壳": "electron",
}


def 读设置() -> dict:
    设置 = dict(默认设置)
    文件 = 根目录 / "设置.yaml"
    if 文件.exists():
        try:
            设置.update(yaml.safe_load(文件.read_text("utf-8")) or {})
        except yaml.YAMLError as 错误:
            print(f"[设置] 设置.yaml 格式有误，先用默认值：{错误}")
    return 设置


def 读人设() -> str:
    文件 = 根目录 / "人设.md"
    return 文件.read_text("utf-8").strip() if 文件.exists() else "你是一个乐于助人的私人管家。"
