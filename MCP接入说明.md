# 让其他 agent 接入小管家（MCP）

小管家运行时，支持 Streamable HTTP 的客户端可以连接 **`http://127.0.0.1:8770/mcp`**。首次使用请先看[上手指南](docs/guide.md)。如果修改了 `设置.yaml` 里的端口，请同步修改接入地址。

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
| `ask_butler` | 交给小管家 | 用小管家配置的 Ollama 模型处理翻译、总结等请求，模型调用计入「用量」 |
| `ji_zhu` / `cha_ji_shi` / `shan_ji_shi` | 记住 / 查记事 / 删记事 | 记事是主人和所有 agent **共享**的 |
| `she_ti_xing` / `cha_ti_xing` / `qu_xiao_ti_xing` | 设提醒 / 查提醒 / 取消提醒 | 到点时管家会弹窗加系统通知 |
| 新增的积木 | 启用后自动列出 | 名字默认转成拼音，也可以在积木里用 `英文名="..."` 指定 |

- 工具名用拼音，是因为 Claude Code 等 agent 只接受英文工具名；每个工具的说明里都保留了中文原名
- 参数名同样是拼音，例如 `内容` 对应 `nei_rong`，参数说明里也写着中文原名

## 安全

- **"确认"级积木**（比如删记事）被外部 agent 调用时，管家窗口会弹出确认框，并发系统通知。主人点"确认"才执行，5 分钟没有回应就当拒绝
- 服务默认监听本机地址并检查 Host 和 Origin。只连接信任的客户端。直接调用工具时，MCP 按全局积木配置提供工具，不受当前对话所选人格的工具列表限制
- 外部调用记录保存在 `数据\MCP调用记录.txt`，其中可能包含请求参数和结果摘要
- 被 `ask_butler` 交办的对话，会出现在管家的对话目录里，标题是"来自 某某 agent"，方便你查看它们让管家做了什么

## 自测

在项目根目录打开 PowerShell，使用默认端口时运行以下命令即可列出工具。

```powershell
.\.venv\Scripts\python.exe -X utf8 .\测试\MCP测试.py 列表
```

省略 `列表` 参数会执行完整的默认测试，包括写入测试记事、设置提醒和调用模型。
