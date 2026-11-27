"""用一个真正的 MCP 客户端测试管家的对外服务。先启动管家，再运行：
.venv\\Scripts\\python.exe -X utf8 测试\\MCP测试.py [要测的步骤...]
步骤：列表 记住 查记事 设提醒 问管家 删记事（删记事需要在管家界面点确认）
"""
import asyncio
import sys
import time

import mcp.types as types
from mcp import Client

地址 = "http://127.0.0.1:8770/mcp"


def 文字(结果) -> str:
    return "".join(c.text for c in 结果.content if getattr(c, "type", "") == "text")


async def 主(步骤: list[str]):
    async with Client(地址, client_info=types.Implementation(name="mcp-test", title="MCP测试脚本", version="1"),
                      read_timeout_seconds=360) as 客户端:
        print("服务器：", 客户端.server_info.name if 客户端.server_info else "?")
        工具 = (await 客户端.list_tools()).tools
        if "列表" in 步骤:
            for t in 工具:
                print(f"  - {t.name:16} {t.title or ''}  参数：{list(t.input_schema.get('properties', {}))}")

        async def 调(名, 参数):
            t0 = time.time()
            r = await 客户端.call_tool(名, 参数)
            print(f"[{名}] {'失败' if r.is_error else '成功'}（{time.time() - t0:.1f} 秒）：{文字(r)[:300]}")
            return r

        if "记住" in 步骤:
            await 调("ji_zhu", {"nei_rong": "MCP测试：主人最喜欢的颜色是草绿色", "biao_qian": "测试"})
        if "查记事" in 步骤:
            await 调("cha_ji_shi", {"guan_jian_ci": "MCP测试"})
        if "设提醒" in 步骤:
            await 调("she_ti_xing", {"nei_rong": "MCP测试提醒", "fen_zhong_hou": 600})
            await 调("cha_ti_xing", {})
        if "问管家" in 步骤:
            await 调("ask_butler", {"message": "把这句话翻译成英文：明天上午十点开会，请准时参加。只输出译文。"})
            await 调("ask_butler", {"message": "主人最喜欢什么颜色？"})
        if "删记事" in 步骤:
            查 = 文字(await 调("cha_ji_shi", {"guan_jian_ci": "MCP测试"}))
            import re
            编号 = re.search(r'"编号":\s*(\d+)', 查)
            if 编号:
                print("  → 去管家界面点确认……")
                await 调("shan_ji_shi", {"bian_hao": int(编号[1])})


if __name__ == "__main__":
    asyncio.run(主(sys.argv[1:] or ["列表", "记住", "查记事", "设提醒", "问管家"]))
