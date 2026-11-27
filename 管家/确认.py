"""全局确认中心：外部 agent（通过 MCP）调用"确认"级积木时，在所有打开的管家界面弹出确认框，等主人点。

对话里的确认卡片走的是各自的对话通道（服务.py 里），这里只管"不是在聊天窗口里发起"的操作。
"""
import asyncio
import uuid
from collections.abc import Awaitable, Callable

# 由 服务.py 在启动时挂上
广播: Callable[[dict], Awaitable[None]] | None = None
提醒主人: Callable[[str, str], None] | None = None  # 桌面版：弹系统通知并显示窗口

_等待中: dict[str, asyncio.Future] = {}


async def 请求(来源: str, 名字: str, 参数: dict, 说明: str, 超时: float = 300) -> bool:
    """返回主人是否同意。没有打开的界面、超时、被拒绝，都算不同意。"""
    if 广播 is None:
        return False
    请求id = uuid.uuid4().hex[:8]
    答复 = asyncio.get_running_loop().create_future()
    _等待中[请求id] = 答复
    await 广播({"类型": "确认请求", "请求id": 请求id, "来源": 来源, "名字": 名字, "参数": 参数, "说明": 说明})
    if 提醒主人:
        提醒主人("小管家需要你确认", f"{来源} 想让管家执行「{名字}」，请到管家窗口确认")
    try:
        return await asyncio.wait_for(答复, timeout=超时)
    except asyncio.TimeoutError:
        return False
    finally:
        _等待中.pop(请求id, None)
        await 广播({"类型": "确认结束", "请求id": 请求id})


def 答复(请求id: str, 同意: bool) -> bool:
    """界面点了确认/取消。找不到（已超时或已被别的窗口答复）就返回 False。"""
    答 = _等待中.get(请求id)
    if 答 and not 答.done():
        答.set_result(同意)
        return True
    return False
