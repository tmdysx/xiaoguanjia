<p align="center">
  <img src="界面/icon-256.png" alt="" width="72">
</p>
<h1 align="center">小管家</h1>
<p align="center"><strong>在 Windows 上用本地模型讨论方案、调用工具、交付文件。</strong></p>
<p align="center">
  <a href="docs/guide.md">上手指南</a> ·
  <a href="docs/example/工作坊纪要.md">查看会议纪要</a> ·
  <a href="https://github.com/tmdysx/xiaoguanjia/raw/refs/heads/main/docs/example/工作坊预算.xlsx">下载 Excel 样例</a> ·
  <a href="MCP接入说明.md">接入 MCP</a>
</p>

管家、研究员、参谋和文书共用一个本地模型，各自有独立的工具权限和记忆范围。你可以在讨论中补充条件，把结论交给另一个角色继续处理，最后在「作品」里打开生成的 Word、Excel 或 Markdown 文件。

## 怎样给一场工作坊省下 60 元？

30 人，预算 1,200 元。研究员算出材料、茶歇和印刷合计 1,020 元。你临时要求留出 20% 备用金，能花的钱只剩 960 元。参谋提出把茶歇从每人 12 元降到 10 元，正好省下 60 元。

![小管家圆桌界面，用户插话后，参谋重新核算预算，主持人整理结论和分歧](docs/images/roundtable.png)

在「人格」里点 **存为作品**，会议记录和总结会写入同一份 Markdown。到「作品」里选中纪要，把它交给 **文书**，点击 **接着处理**。新对话会带上这份文件，接下来只需说明表格格式。

| ① 把纪要交给文书 | ② 在作品里核对 Excel |
| --- | --- |
| ![作品预览中已选择文书，旁边是接着处理按钮](docs/images/handoff-detail.png) | ![预算表预览，材料 540 元、茶歇 300 元、印刷 120 元、备用金 240 元](docs/images/budget-detail.png) |

本例使用预设的讨论内容和预算数据。截图来自实际界面，纪要由「存为作品」导出，表格由项目的「写Excel」工具生成。[按步骤复现这个例子 →](docs/guide.md#workshop)

## 技术实现

**Python 3.12 · FastAPI · WebSocket · SQLite · Ollama · Electron · Playwright**

| 设计问题 | 项目中的做法 | 代码入口 |
| --- | --- | --- |
| 一台电脑如何让多个角色讨论？ | 同一个模型按顺序发言。每轮读取已有发言和角色可见的记忆，把用户插话加入下一位的输入。 | [圆桌调度](管家/圆桌.py) · [人格](管家/人格.py) |
| 对话长了，哪些信息应该保留？ | 预留回答空间，估算工具和历史消息占用，保留固定信息，按阈值压缩早期对话。 | [上下文管理](管家/上下文.py) |
| 工具调用如何受控？ | 对话执行前核对角色的工具列表，再检查「安全、确认、关闭」等级。需要确认的操作超时后取消。 | [执行循环](管家/大脑.py) · [工具注册](管家/积木箱.py) |
| 怎么从网页生成文件？ | Electron 在内嵌页面定位商品卡片，Python 按截图比例换算坐标，裁剪图片并生成 Markdown 汇总表。 | [桌面窗口](桌面壳/main.js) · [商品裁剪](工具/切商品.py) |
| 怎样让其他客户端复用工具？ | MCP 服务从同一份注册表生成工具描述。当前默认配置可列出 27 个工具和 1 个委托对话入口。 | [MCP 服务](管家/对外MCP.py) · [客户端测试](测试/MCP测试.py) |

<details>
<summary><strong>展开查看「大脑」里的角色配置与工具权限</strong></summary>

「文书」可以写 Word 和 Excel。打开「大脑 → 文书 → 积木」，可以核对工具列表，切换到「代码」或「轨迹」查看实现及运行记录。

![文书的结构图，包括输入、上下文组装、模型、行动循环、输出和允许调用的工具](docs/images/brain.png)

</details>

## 在 Windows 上运行

先安装 [Git](https://git-scm.com/)、[uv](https://docs.astral.sh/uv/) 和 [Ollama](https://ollama.com/)。只想看界面和样例文件，可以先走[无需模型的体验步骤](docs/guide.md#preview)。

```powershell
git clone https://github.com/tmdysx/xiaoguanjia.git
cd xiaoguanjia
uv sync --locked --python 3.12
ollama list
```

打开 [设置.yaml](设置.yaml)，把 `模型` 改成列表里的完整名称，将 `工作区` 设为可写目录，例如 `./数据/工作区`。要生成表格，请选支持工具调用的模型。

- **网页版**　双击 `web-version.bat`，打开 <http://127.0.0.1:8770/>。
- **桌面版**　安装 [Node.js](https://nodejs.org/) 22.12 或更高版本（含 npm），双击 `启动管家.bat`。首次启动会安装 Electron，找不到 Electron 时会使用 pywebview。

首次使用可在「对话」里选「文书」，发送 **“请用写Excel工具把材料 540 元、茶歇 300 元、印刷 120 元做成两列表格，保存为预算.xlsx。”** 然后到「作品」里打开表格核对。

[安装与常见问题](docs/guide.md) · [新增工具模板](工具/_模板.py) · [MCP 接入说明](MCP接入说明.md)

## 数据与使用范围

应用默认监听本机地址。对话、记忆、图片和录音保存在 `数据/`，任务文件写入配置的工作区。浏览器登录状态可能保存在这两个位置。请使用独立工作区，只给信任的本机客户端接入 MCP。

默认推理在本机运行。网页搜索、浏览网站及连接远程模型服务会产生网络请求。模型输出可能出错，涉及金额和文件操作时请核对结果。
