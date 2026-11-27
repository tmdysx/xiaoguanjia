"""和 Ollama 通信。换模型只要改 设置.yaml，不用动这里。"""
import json
from collections.abc import AsyncIterator

import httpx


class 模型错误(Exception):
    pass


def _客户端(超时=600) -> httpx.AsyncClient:
    # trust_env=False：本机通信不走系统代理
    return httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(超时, connect=5))


# 【模型:调用】
async def 流式对话(地址: str, 模型: str, 消息: list[dict], 选项: dict,
                   工具: list | None = None, 思考: bool = False) -> AsyncIterator[dict]:
    """逐块返回 Ollama 的回答（每块是一个 dict）。思考=True 时，思考过程在 message.thinking 里。"""
    请求 = {"model": 模型, "messages": 消息, "stream": True, "options": 选项, "think": 思考}
    if 工具:
        请求["tools"] = 工具
    async with _客户端() as 客户端:
        try:
            async with 客户端.stream("POST", f"{地址}/api/chat", json=请求) as 响应:
                if 响应.status_code != 200:
                    正文 = (await 响应.aread()).decode("utf-8", "replace")
                    raise 模型错误(f"Ollama 返回 {响应.status_code}：{正文[:300]}")
                async for 行 in 响应.aiter_lines():
                    if not 行.strip():
                        continue
                    块 = json.loads(行)
                    if "error" in 块:
                        raise 模型错误(块["error"])
                    yield 块
        except httpx.ConnectError as 错误:
            raise 模型错误("连不上 Ollama，请确认它已经启动（任务栏右下角有羊驼图标）") from 错误
# 【/模型:调用】


async def 一次对话(地址: str, 模型: str, 消息: list[dict], 选项: dict) -> str:
    """不流式，直接拿完整回答（用于起标题这类小活）。"""
    文字 = []
    async for 块 in 流式对话(地址, 模型, 消息, 选项):
        文字.append(块.get("message", {}).get("content", ""))
    return "".join(文字)


async def 状态(地址: str) -> dict:
    """Ollama 是否在线、版本号、已加载到显存的模型。"""
    try:
        async with _客户端(超时=3) as 客户端:
            版本 = (await 客户端.get(f"{地址}/api/version")).json().get("version", "?")
            已加载 = (await 客户端.get(f"{地址}/api/ps")).json().get("models", [])
        return {"在线": True, "版本": 版本,
                "已加载": [{"名字": m["name"], "上下文": m.get("context_length")} for m in 已加载]}
    except (httpx.HTTPError, ValueError):
        return {"在线": False, "版本": None, "已加载": []}
