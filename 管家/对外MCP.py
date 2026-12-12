"""对外 MCP 服务：让 Claude Code、Codex、Gemini 等其他 agent 调用管家。

地址：http://127.0.0.1:8770/mcp（Streamable HTTP）

对外提供：
- ask_butler：把一件事交给小管家（本地 Gemma 4）去做或回答 —— 省大模型 token 的关键
- 所有积木：名字自动转成拼音（很多 agent 只接受英文工具名），说明里保留中文原名
"确认"级积木被外部调用时，同样要主人在管家界面点确认。
"""
import re
import time
from typing import Any

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pypinyin import lazy_pinyin

from . import 大脑, 模型, 积木箱, 确认, 结构
from .配置 import 数据目录, 读设置
from .记忆 import 记忆库

问管家工具名 = "ask_butler"


def 转英文(中文: str) -> str:
    """设提醒 → she_ti_xing；只保留字母、数字、下划线。"""
    拼 = "_".join(lazy_pinyin(中文))
    拼 = re.sub(r"[^a-zA-Z0-9_]+", "_", 拼).strip("_").lower()
    return 拼[:60] or "tool"


def _对照表(设置: dict) -> dict[str, tuple[积木箱.积木, dict[str, str]]]:
    """英文工具名 → (积木, {英文参数名: 中文参数名})。"""
    表: dict[str, tuple[积木箱.积木, dict[str, str]]] = {}
    for 块 in 积木箱.当前积木(设置):
        名 = 块.英文名 or 转英文(块.名字)
        while 名 in 表 or 名 == 问管家工具名:
            名 += "_2"
        参数表: dict[str, str] = {}
        for 中文参数 in 块.参数:
            英文参数 = 转英文(中文参数)
            while 英文参数 in 参数表:
                英文参数 += "_2"
            参数表[英文参数] = 中文参数
        表[名] = (块, 参数表)
    return 表


def _记日志(来源: str, 工具: str, 参数: Any, 成功: bool, 结果: str):
    行 = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{来源}] {工具} {参数} → "
         f"{'成功' if 成功 else '失败'}：{结果[:200]}\n")
    try:
        with open(数据目录 / "MCP调用记录.txt", "a", encoding="utf-8") as 文件:
            文件.write(行)
    except OSError:
        pass
    print("[MCP] " + 行.strip())


def _来源(ctx) -> str:
    try:
        信息 = ctx.session.client_params.client_info
        return 信息.title or 信息.name or "外部 agent"
    except AttributeError:
        return "外部 agent"


def 建立(记忆: 记忆库, 刷新界面) -> StreamableHTTPSessionManager:
    """刷新界面：一个 async 函数，执行完积木后通知界面刷新面板。"""

    async def 列工具(ctx, params) -> types.ListToolsResult:
        设置 = 读设置()
        工具们 = [types.Tool(
            name=问管家工具名,
            title="交给小管家",
            description=(
                "把一件事交给小管家去做或回答。小管家是主人电脑上的本地模型（Gemma 4，免费、不花 token），"
                "会用自己的积木（记事、提醒等）。适合翻译、总结、改写、记事、设提醒这类简单的活；"
                "复杂推理、写代码不要交给它。返回小管家的完整回答。同一个调用方的多次提问会接着上下文。"),
            input_schema={"type": "object", "properties": {
                "message": {"type": "string", "description": "要交给小管家的话（中文最好）"},
                "think": {"type": "boolean", "description": "是否让小管家先深度思考再回答（更可靠但更慢），默认 false"},
                "persona": {"type": "string", "description": "可选，交给哪个人格：" + "、".join(
                    f"{p['名字']}（{p['简介']}）" for p in 记忆.人格列表()) + "。不填就是管家"}},
                "required": ["message"]},
        )]
        for 英文名, (块, 参数表) in _对照表(设置).items():
            等级 = 积木箱.有效等级(块, 设置)
            说明 = f"【小管家积木：{块.名字}】{块.说明}"
            if 等级 == "确认":
                说明 += "（这个操作需要主人在小管家界面点确认，最多等 5 分钟；被拒绝会返回错误）"
            属性 = {英: {**块.参数[中], "description": f"{中}：{块.参数[中].get('description', '')}"}
                  for 英, 中 in 参数表.items()}
            必填 = [英 for 英, 中 in 参数表.items() if 中 in 块.必填]
            工具们.append(types.Tool(name=英文名, title=块.名字, description=说明,
                                    input_schema={"type": "object", "properties": 属性, "required": 必填}))
        return types.ListToolsResult(tools=工具们)

    # 【MCP:问小管家】
    async def 问小管家(来源: str, 话: str, 思考: bool = False, 人格名: str = "") -> tuple[bool, str]:
        人格 = next((p for p in 记忆.人格列表() if p["名字"] == 人格名.strip()), None) or 记忆.默认人格()
        if not 结构.读结构(人格)["输入"]["MCP"]:
            return False, f"「{人格['名字']}」不接外部 agent 的活（主人在「大脑」里关掉了），换个人格试试"
        标题 = f"来自 {来源}"
        对话id = 记忆.按标题找对话(标题)
        if not 对话id:
            对话id = 记忆.新对话()
            记忆.改对话(对话id, 标题=标题)
        记忆.加消息(对话id, "user", 话)
        全文, 记录, 统计, 想 = [], [], {}, ""
        try:
            async for 事件 in 大脑.回答(记忆, 对话id, lambda 名, 参, 说: 确认.请求(来源, 名, 参, 说), 思考=思考,
                                       人格=人格, 来源="MCP"):
                if 事件["类型"] == "片段":
                    全文.append(事件["文字"])
                elif 事件["类型"] == "完成":
                    记录, 统计, 想 = 事件["工具"], 事件["统计"], 事件["思考"]
        except 模型.模型错误 as 错误:
            return False, f"小管家出错了：{错误}"
        回答 = "".join(全文).strip()
        记忆.加消息(对话id, "assistant", 回答, 统计=统计, 工具=记录, 思考=想, 人格id=人格["id"])
        if 记录:
            回答 += "\n\n（小管家用了：" + "、".join(
                f"{t['名字']}{'✓' if t['成功'] else '✗'}" for t in 记录) + "）"
        return True, 回答
    # 【/MCP:问小管家】

    async def 调工具(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        来源 = _来源(ctx)
        名字, 参数 = params.name, dict(params.arguments or {})
        设置 = 读设置()
        if 名字 == 问管家工具名:
            话 = str(参数.get("message", "")).strip()
            成功, 结果 = (await 问小管家(来源, 话, bool(参数.get("think")), str(参数.get("persona") or ""))
                        if 话 else (False, "message 不能为空"))
        else:
            对照 = _对照表(设置).get(名字)
            if not 对照:
                成功, 结果 = False, f"没有叫 {名字} 的工具（可能被关闭了）"
            else:
                块, 参数表 = 对照
                中文参数 = {参数表.get(k, k): v for k, v in 参数.items()}
                if 积木箱.有效等级(块, 设置) == "确认" and not await 确认.请求(来源, 块.名字, 中文参数, 块.说明):
                    成功, 结果 = False, "主人没有同意（或 5 分钟内没有回应），操作没有执行"
                else:
                    环境 = 积木箱.上下文(记忆=记忆, 对话id=None, 设置=设置,
                                        确认=lambda 名, 参, 说: 确认.请求(来源, 名, 参, 说))
                    成功, 结果 = await 积木箱.执行(块, 中文参数, 环境)
        _记日志(来源, 名字, 参数, 成功, 结果)
        await 刷新界面()
        return types.CallToolResult(content=[types.TextContent(type="text", text=结果)], is_error=not 成功)

    服务器 = Server(
        "xiaoguanjia", version="0.3", title="小管家",
        instructions=("小管家是主人电脑上常驻的本地助手（Gemma 4）。简单、重复的活交给它能省 token："
                      "用 ask_butler 让它直接处理，或者直接调用它的积木（记事、提醒等）。记事是主人和所有 agent 共享的。"),
        on_list_tools=列工具, on_call_tool=调工具,
    )
    端口 = 读设置()["端口"]
    安全 = TransportSecuritySettings(  # 防止恶意网页借浏览器偷偷调用本机的管家
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"127.0.0.1:{端口}", f"localhost:{端口}"],
        allowed_origins=[f"http://127.0.0.1:{端口}", f"http://localhost:{端口}"],
    )
    return StreamableHTTPSessionManager(app=服务器, stateless=True, security_settings=安全)


class MCP入口:
    """把 MCP 会话管理器包成一个 ASGI 应用，挂到 /mcp。"""

    def __init__(self, 管理器: StreamableHTTPSessionManager):
        self.管理器 = 管理器

    async def __call__(self, scope, receive, send):
        await self.管理器.handle_request(scope, receive, send)
