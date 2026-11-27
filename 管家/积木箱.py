"""积木箱：自动加载 工具/ 文件夹里的积木（工具），管理安全等级，负责执行。

写一块新积木：在 工具/ 里新建一个 .py 文件，照着 工具/_模板.py 写，保存后下一句话就能用，不用重启。
文件名以下划线开头的（比如 _模板.py）不会被加载。

安全等级：
  安全 —— 直接执行
  确认 —— 界面弹出确认卡片，主人点"确认"才执行
  关闭 —— 不给模型用
可以在 设置.yaml 的"积木"一节里改任意积木的等级，不用改代码。
"""
import importlib.util
import inspect
import json
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .配置 import 根目录

工具目录 = 根目录 / "工具"
等级们 = ("安全", "确认", "关闭")


@dataclass
class 上下文:
    """积木执行时能拿到的东西。"""
    记忆: Any           # 记忆库：记事、提醒、对话
    对话id: int | None  # 当前是哪个对话
    设置: dict          # 设置.yaml 的内容
    确认: Callable | None = None  # await 上下文.确认(名字, 参数, 说明) → 主人是否同意（积木中途想问主人时用）
    人格id: int | None = None     # 当前是哪个人格在干活（记事可以只记给自己）

    async def 问主人(self, 名字: str, 参数: dict, 说明: str) -> bool:
        return bool(self.确认 and await self.确认(名字, 参数, 说明))

    def 任务目录(self):
        """当前对话的任务文件夹（没有就自动建）。"""
        from . import 工作区
        return 工作区.任务目录(self.记忆, self.对话id)


@dataclass
class 积木:
    名字: str
    说明: str
    参数: dict
    必填: list
    等级: str
    函数: Callable
    来源: str = ""
    英文名: str = ""  # 给 MCP 用；不写就自动用拼音

    def 描述(self) -> dict:
        """给模型看的工具说明（Ollama / OpenAI 通用格式）。"""
        return {"type": "function", "function": {
            "name": self.名字, "description": self.说明,
            "parameters": {"type": "object", "properties": self.参数, "required": self.必填}}}


_待登记: list[积木] = []
_登记表: dict[str, 积木] = {}
_加载错误: list[str] = []
_上次修改: float = -1


def 积木定义(名字: str, 说明: str, 参数: dict | None = None, 必填: list | None = None, 等级: str = "安全",
          英文名: str = ""):
    """装饰器：把一个函数登记成积木。见 工具/_模板.py。"""
    if 等级 not in 等级们:
        raise ValueError(f"积木「{名字}」的等级只能是 {等级们}")

    def 装饰(函数):
        _待登记.append(积木(名字, 说明.strip(), 参数 or {}, 必填 or [], 等级, 函数, 英文名=英文名))
        return 函数
    return 装饰


def _最新修改时间() -> float:
    文件们 = list(工具目录.glob("*.py"))
    return max((f.stat().st_mtime for f in 文件们), default=0) + len(文件们)


# 【积木箱:加载】
def 加载全部(强制: bool = False):
    """扫描 工具/ 文件夹。文件有变化才重新加载，所以每句话调用一次也很便宜。"""
    global _上次修改
    修改 = _最新修改时间()
    if not 强制 and 修改 == _上次修改:
        return
    _上次修改 = 修改
    _登记表.clear()
    _加载错误.clear()
    for 文件 in sorted(工具目录.glob("*.py")):
        if 文件.name.startswith("_"):
            continue
        _待登记.clear()
        模块名 = f"积木_{文件.stem}"
        try:
            规格 = importlib.util.spec_from_file_location(模块名, 文件)
            模块 = importlib.util.module_from_spec(规格)
            sys.modules[模块名] = 模块
            规格.loader.exec_module(模块)
        except Exception:  # noqa: BLE001  一个积木写错了，不能拖垮整个管家
            _加载错误.append(f"{文件.name}：\n{traceback.format_exc(limit=3)}")
            print(f"[积木箱] 加载 {文件.name} 失败：\n{traceback.format_exc(limit=3)}")
            continue
        for 块 in _待登记:
            块.来源 = 文件.name
            if 块.名字 in _登记表:
                _加载错误.append(f"{文件.name}：积木名「{块.名字}」和 {_登记表[块.名字].来源} 重复了")
                continue
            _登记表[块.名字] = 块
    print(f"[积木箱] 已加载 {len(_登记表)} 块积木：{'、'.join(_登记表)}")
# 【/积木箱:加载】


def 有效等级(块: 积木, 设置: dict) -> str:
    覆盖 = (设置.get("积木") or {}).get(块.名字)
    return 覆盖 if 覆盖 in 等级们 else 块.等级


def 当前积木(设置: dict) -> list[积木]:
    """模型这次能用的积木（去掉了"关闭"的）。"""
    加载全部()
    return [块 for 块 in _登记表.values() if 有效等级(块, 设置) != "关闭"]


# 小模型有时用英文或拼音叫积木，这里帮它对回中文名
英文别名 = {
    "search": "搜索", "web_search": "搜索", "google": "搜索", "bing": "搜索",
    "screenshot": "截网页", "take_screenshot": "截网页", "capture": "截网页",
    "read_web": "读网页", "read_page": "读网页", "fetch": "读网页", "browse": "读网页",
    "open_url": "打开网页", "open_page": "打开网页", "navigate": "打开网页", "goto": "打开网页",
    "click": "点击", "type": "输入", "input": "输入", "fill": "输入", "scroll": "滚动", "elements": "网页元素",
    "ocr": "识别文字", "see_image": "看图", "look": "看图", "translate": "翻译",
    "write_file": "写文件", "read_file": "读文件", "list_files": "列文件", "open_file": "打开文件", "打开": "打开文件",
    "write_word": "写Word", "write_docx": "写Word", "write_excel": "写Excel", "write_xlsx": "写Excel",
    "remember": "记住", "save_note": "记住", "search_notes": "查记事", "set_reminder": "设提醒", "remind": "设提醒",
    "new_task": "新任务", "site_search": "网站搜索", "search_site": "网站搜索", "extract_list": "提取列表",
    "extract": "提取列表",
}


def 查找(名字: str) -> 积木 | None:
    if 名字 in _登记表:
        return _登记表[名字]
    小写 = str(名字).strip().lower()
    if (中文 := 英文别名.get(小写)) in _登记表:
        return _登记表[中文]
    try:  # 拼音名（MCP 那边就是这么叫的，模型可能学会了）
        from pypinyin import lazy_pinyin
        for 块 in _登记表.values():
            if "_".join(lazy_pinyin(块.名字)).lower() == 小写 or 块.英文名.lower() == 小写:
                return 块
    except ImportError:
        pass
    return None


def 清单(设置: dict) -> dict:
    """给界面"设置"页用：所有积木和它们的等级、加载错误。"""
    加载全部()
    return {"积木": [{"名字": b.名字, "说明": b.说明, "等级": 有效等级(b, 设置), "默认等级": b.等级, "来源": b.来源}
                   for b in _登记表.values()],
            "错误": list(_加载错误)}


# 小模型常把参数名写成英文，这里帮它对回中文
常见别名 = {
    "content": "内容", "contents": "内容", "body": "内容", "text": "文字", "filename": "文件名", "file_name": "文件名",
    "file": "文件名", "path": "文件名", "name": "名字", "url": "网址", "link": "网址", "query": "关键词",
    "keyword": "关键词", "keywords": "关键词", "question": "问题", "prompt": "问题", "image": "图片",
    "minutes": "分钟后", "time": "时间", "id": "编号", "language": "目标语言", "target_language": "目标语言",
    "table": "表格", "data": "表格", "title": "标题", "tag": "标签", "folder": "文件夹", "repeat": "重复",
    "full_page": "整页", "fullpage": "整页", "overwrite": "覆盖", "images": "图片", "sheet": "工作表名",
}


# 【积木箱:参数容错】
def _对齐参数名(块: 积木, 参数: dict) -> dict:
    已知 = set(块.参数)
    结果 = {}
    for 名, 值 in 参数.items():
        if 名 in 已知:
            结果[名] = 值
        elif (别名 := 常见别名.get(str(名).lower())) in 已知 and 别名 not in 参数:
            结果[别名] = 值
        else:
            结果[名] = 值
    # 只缺一个必填参数、又正好多出一个不认识的参数 → 八成就是它
    缺 = [名 for 名 in 块.必填 if 结果.get(名) in (None, "")]
    多 = [名 for 名 in 结果 if 名 not in 已知]
    if len(缺) == 1 and len(多) == 1:
        结果[缺[0]] = 结果.pop(多[0])
    return 结果
# 【/积木箱:参数容错】


def _整理参数(块: 积木, 参数: Any) -> dict:
    if isinstance(参数, str):  # 有的模型会把参数当成 JSON 字符串给
        try:
            参数 = json.loads(参数)
        except json.JSONDecodeError:
            参数 = {}
    参数 = _对齐参数名(块, dict(参数 or {}))
    for 名, 规格 in 块.参数.items():  # 小模型常把数字写成字符串，帮它转一下
        值 = 参数.get(名)
        if isinstance(值, str) and 规格.get("type") == "integer":
            try:
                参数[名] = int(float(值))
            except ValueError:
                pass
        elif isinstance(值, str) and 规格.get("type") == "boolean":
            参数[名] = 值.strip().lower() in ("true", "1", "yes", "是", "对")
    return 参数


# 【积木箱:执行】
async def 执行(块: 积木, 参数: Any, 环境: 上下文) -> tuple[bool, str]:
    """执行积木，返回 (是否成功, 给模型看的结果文字)。"""
    参数 = _整理参数(块, 参数)
    缺少 = [名 for 名 in 块.必填 if 参数.get(名) in (None, "")]
    if 缺少:
        return False, (f"【执行失败，什么都没做】缺少参数：{'、'.join(缺少)}。"
                       f"这个工具的参数名是：{'、'.join(块.参数) or '无'}，请用正确的参数名重试。")
    签名 = inspect.signature(块.函数)
    if "上下文" in 签名.parameters:
        参数["上下文"] = 环境
    参数 = {k: v for k, v in 参数.items() if k in 签名.parameters}  # 模型多给的参数直接丢掉
    try:
        结果 = 块.函数(**参数)
        if inspect.isawaitable(结果):
            结果 = await 结果
    except Exception as 错误:  # noqa: BLE001
        print(f"[积木箱] 执行「{块.名字}」出错：\n{traceback.format_exc(limit=3)}")
        return False, f"【执行失败，什么都没做】{错误}"
    if isinstance(结果, str):
        return True, 结果
    return True, json.dumps(结果, ensure_ascii=False)
# 【/积木箱:执行】
