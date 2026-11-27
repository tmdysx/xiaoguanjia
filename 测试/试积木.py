"""不经过模型，直接用参数测试一块积木（给大模型"教积木"时自测用）。

用法：.venv\\Scripts\\python.exe -X utf8 测试\\试积木.py 积木名 '{"参数名": "值"}'
例子：.venv\\Scripts\\python.exe -X utf8 测试\\试积木.py 截网页 '{"网址": "https://www.baidu.com"}'
注意：会真的执行（写文件、开浏览器等），测试用的任务文件夹名叫"积木自测"。
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from 管家 import 工作区, 积木箱  # noqa: E402
from 管家.配置 import 读设置  # noqa: E402
from 管家.记忆 import 记忆库  # noqa: E402


async def 自动同意(名字, 参数, 说明):
    print(f"  [需要确认] {名字} {参数} —— 自测时自动同意")
    return True


async def 主():
    if len(sys.argv) < 2:
        积木箱.加载全部(强制=True)
        print(__doc__)
        return
    名字 = sys.argv[1]
    原始 = sys.argv[2] if len(sys.argv) > 2 else "{}"
    if 原始.startswith("@"):  # @参数.json：从文件读参数，避免命令行引号转义的麻烦
        原始 = Path(原始[1:]).read_text(encoding="utf-8")
    参数 = json.loads(原始)
    积木箱.加载全部(强制=True)
    块 = 积木箱.查找(名字)
    if not 块:
        print(f"没有积木「{名字}」")
        return
    记忆 = 记忆库()
    对话id = 记忆.按标题找对话("积木自测") or 记忆.新对话()
    记忆.改对话(对话id, 标题="积木自测")
    if not 记忆.对话任务(对话id):
        工作区.新任务(记忆, "积木自测", 对话id)
    环境 = 积木箱.上下文(记忆=记忆, 对话id=对话id, 设置=读设置(), 确认=自动同意)
    成功, 结果 = await 积木箱.执行(块, 参数, 环境)
    print(("✓ 成功" if 成功 else "✗ 失败") + "：")
    try:
        print(json.dumps(json.loads(结果), ensure_ascii=False, indent=2)[:3000])
    except json.JSONDecodeError:
        print(结果[:3000])


if __name__ == "__main__":
    asyncio.run(主())
