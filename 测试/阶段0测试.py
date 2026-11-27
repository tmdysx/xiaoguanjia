"""阶段 0 测试：聊天、看图、工具调用、速度。只用 Python 标准库。

用法：python 阶段0测试.py 模型名 [模型名 ...]
"""
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

OLLAMA = "http://127.0.0.1:11434/api/chat"
HERE = Path(__file__).parent
IMAGE = HERE / "测试图.png"


def chat(model, messages, tools=None):
    body = {"model": model, "messages": messages, "stream": False,
            "options": {"num_ctx": 8192, "temperature": 0.2}}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(OLLAMA, json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.loads(r.read())
    data["_wall"] = time.time() - t0
    return data


def speed(d):
    n, dur = d.get("eval_count", 0), d.get("eval_duration", 0)
    return n / (dur / 1e9) if dur else 0.0


TOOLS = [
    {"type": "function", "function": {
        "name": "查天气", "description": "查询某个城市今天的天气",
        "parameters": {"type": "object", "properties": {
            "城市": {"type": "string", "description": "城市名，例如 北京"}},
            "required": ["城市"]}}},
    {"type": "function", "function": {
        "name": "设提醒", "description": "在若干分钟后提醒用户做某件事",
        "parameters": {"type": "object", "properties": {
            "分钟": {"type": "integer", "description": "多少分钟后提醒"},
            "内容": {"type": "string", "description": "提醒的内容"}},
            "required": ["分钟", "内容"]}}},
    {"type": "function", "function": {
        "name": "搜索", "description": "在网上搜索信息，返回前几条结果",
        "parameters": {"type": "object", "properties": {
            "关键词": {"type": "string"}}, "required": ["关键词"]}}},
]

# (用户的话, 期望调用的工具名或 None, 期望参数里应包含的片段)
TOOL_CASES = [
    ("上海今天天气怎么样？", "查天气", "上海"),
    ("半小时后提醒我喝水", "设提醒", "30"),
    ("帮我查一下 RTX 5060 笔记本显卡的功耗是多少", "搜索", "5060"),
    ("你好呀，今天心情不错", None, None),
    ("两个小时以后叫我去取快递", "设提醒", "120"),
]


def run(model):
    print(f"\n==================== {model} ====================")
    results = {}

    # 1. 预热（第一次要把模型装进显存）
    t0 = time.time()
    chat(model, [{"role": "user", "content": "你好"}])
    print(f"[加载] 首次加载+回答用时 {time.time() - t0:.1f} 秒")

    # 2. 聊天 + 速度
    d = chat(model, [{"role": "user", "content": "用三句话介绍一下你自己，再说说你适合当私人管家吗。"}])
    print(f"[聊天] {d['message']['content'].strip()[:300]}")
    print(f"[速度] 生成 {speed(d):.1f} token/秒，共 {d.get('eval_count')} token，耗时 {d['_wall']:.1f} 秒")
    results["速度"] = round(speed(d), 1)

    # 3. 看图
    if IMAGE.exists():
        img = base64.b64encode(IMAGE.read_bytes()).decode()
        d = chat(model, [{"role": "user", "content": "这张图里有什么？请说出所有形状、颜色和文字。",
                          "images": [img]}])
        ans = d["message"]["content"].strip()
        print(f"[看图] {ans[:400]}")
        hits = [k for k in ("红", "蓝", "圆", "方", "GEMMA", "42") if k.lower() in ans.lower()]
        print(f"[看图] 命中要点 {len(hits)}/6：{hits}")
        results["看图"] = f"{len(hits)}/6"
    else:
        print("[看图] 没找到测试图，跳过")

    # 4. 工具调用：每条跑 3 次看稳定性
    ok = total = 0
    for text, want, frag in TOOL_CASES:
        for _ in range(3):
            total += 1
            try:
                d = chat(model, [
                    {"role": "system", "content": "你是用户的私人管家。需要时调用工具，不需要时直接回答。"},
                    {"role": "user", "content": text}], tools=TOOLS)
            except Exception as e:  # noqa: BLE001
                print(f"[工具] {text} → 出错：{e}")
                continue
            calls = d["message"].get("tool_calls") or []
            if want is None:
                good = not calls
                got = "（不调用工具）" if not calls else calls[0]["function"]["name"]
            else:
                good = bool(calls) and calls[0]["function"]["name"] == want and \
                    frag in json.dumps(calls[0]["function"]["arguments"], ensure_ascii=False)
                got = (f"{calls[0]['function']['name']} "
                       f"{json.dumps(calls[0]['function']['arguments'], ensure_ascii=False)}") if calls else "（没调用）"
            ok += good
            print(f"[工具] {'✓' if good else '✗'} {text} → {got}")
    print(f"[工具] 正确 {ok}/{total}")
    results["工具"] = f"{ok}/{total}"
    return results


if __name__ == "__main__":
    models = sys.argv[1:] or ["gemma4:e4b"]
    summary = {m: run(m) for m in models}
    print("\n==================== 汇总 ====================")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
