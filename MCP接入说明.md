# 让其他 agent 接入小管家（MCP）

小管家开着的时候，会在 **`http://127.0.0.1:8770/mcp`** 提供 MCP 服务（Streamable HTTP）。
任何支持 MCP 的 agent 接上之后，都能调用小管家。

## 一行命令接入

管家要先开着。下面每条命令只需要运行一次。

**Claude Code**（`-s user` 表示所有项目都能用）：
```powershell
claude mcp add -s user --transport http xiaoguanjia http://127.0.0.1:8770/mcp
```

**Codex**：
```powershell
codex mcp add xiaoguanjia --url http://127.0.0.1:8770/mcp
```

**Gemini / Antigravity（agy）**：
```powershell
agy mcp add xiaoguanjia http://127.0.0.1:8770/mcp
```

**其他 agent**：在它的 MCP 配置里加一个 HTTP（或者叫 streamable-http）类型的服务，地址填 `http://127.0.0.1:8770/mcp`。

## 对外提供什么

| MCP 工具名 | 对应 | 说明 |
|---|---|---|
| `ask_butler` | 交给小管家 | 把一件事交给本地 Gemma 4 去做或回答（翻译、总结、记事、设提醒……），**不花大模型 token** |
| `ji_zhu` / `cha_ji_shi` / `shan_ji_shi` | 记住 / 查记事 / 删记事 | 记事是主人和所有 agent **共享**的 |
| `she_ti_xing` / `cha_ti_xing` / `qu_xiao_ti_xing` | 设提醒 / 查提醒 / 取消提醒 | 到点时管家会弹窗加系统通知 |
| 以后新加的积木 | 自动出现 | 名字自动转成拼音；也可以在积木里写 `英文名="..."` 自己指定 |

- 工具名用拼音，是因为 Claude Code 等 agent 只接受英文工具名；每个工具的说明里都保留了中文原名
- 参数名同样是拼音，例如 `内容` 对应 `nei_rong`，参数说明里也写着中文原名

## 安全

- **"确认"级积木**（比如删记事）被外部 agent 调用时，管家窗口会弹出确认框，并发系统通知。主人点"确认"才执行，5 分钟没有回应就当拒绝
- 只接受本机请求，网页（包括恶意网页）没法通过浏览器偷偷调用管家
- 每次外部调用都记在 `数据\MCP调用记录.txt`
- 被 `ask_butler` 交办的对话，会出现在管家的对话目录里，标题是"来自 某某 agent"，方便你查看它们让管家做了什么

## 自测

在项目根目录打开 PowerShell，使用默认端口时运行以下命令即可列出工具。

```powershell
.\.venv\Scripts\python.exe -X utf8 .\测试\MCP测试.py 列表
```

省略 `列表` 参数会执行完整的默认测试，包括写入测试记事、设置提醒和调用模型。
