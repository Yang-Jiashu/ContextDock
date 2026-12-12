# 接入任意提供方的文本 Agent

[English](stdio.md) · [共享上下文](context.zh-CN.md) · [个人助理](personal.zh-CN.md) · [项目看板](remote.zh-CN.md) · [离线示例](../examples/stdio_agent.py)

在电脑上指定一个适配程序。每次确认请求后，ContextDock 启动该程序，传给它预览过的文本，再把答复写回原对话或项目任务。可以接本地模型、云端服务，也可以使用纯本地规则。普通交互式 CLI 需要一层小程序来读写下方的 JSON 格式。

如果需要让多个 Agent 主动读写**项目共享上下文**，运行 `contextdock context describe` 查看命令，或使用支持连续请求的 `contextdock context stdio`。本文讲的是另一个方向，电脑收到已确认的文本任务后，调用适配程序获取一次答复。

**只运行可信程序。** 外部程序以当前电脑用户的权限运行，能访问本机文件，也可能把数据发给其他服务并产生费用。启用前请检查代码、依赖、数据处理方式和登录配置。ContextDock 不提供外部程序沙箱。

## 先试一次离线摘录

安装 ContextDock 后，在源码目录中打开终端。示例从输入中摘录最多五条互不重复的句子，需要 Python 3，无需模型、账号或网络。

**macOS 或 Linux**

```sh
adapter="$PWD/examples/stdio_agent.py"
contextdock personal --open --adapter "摘录=$adapter"
```

**Windows PowerShell**

```powershell
$adapter = (Resolve-Path .\examples\stdio_agent.py).Path
contextdock personal --open --adapter "摘录=$adapter"
```

在个人助理里选择「摘录」，输入几句话，也可以勾选一条记忆。核对执行器名称、正文和附带的历史对话后确认，摘录会回到同一对话。按 Ctrl+C 停止服务。

## 接入本地 Chat Completions 模型

第二个示例 [local_chat_agent.py](../examples/local_chat_agent.py) 仅使用 Python 标准库，可连接本机兼容 OpenAI **Chat Completions** 接口的服务。LM Studio、llama.cpp 和 vLLM 等工具在配置了对应接口后均可尝试接入。

1. 在电脑上启动可信的本地文本模型，关闭云端回退，只监听 `127.0.0.1`。即使用手机远程操作，也无需开放模型端口。
2. 示例默认使用 `http://127.0.0.1:1234/v1`。若本地服务端口不同，启动执行器前修改脚本里的 `PORT`。当 `MODEL` 为空时，每次调用会读取 `GET /v1/models`，仅在返回一个模型时继续。可把 `MODEL` 设为具体模型的本地 ID，跳过自动选择并固定模型。手机显示的是适配程序名称，建议用能辨识模型的名字。
3. 在源码目录执行下面的命令，选择「local-chat」后发一个简短问题。也可以追加 `--adapter "摘录=$adapter"`，在同一段对话里切换两个程序。

**macOS 或 Linux**

```sh
contextdock personal --open --adapter "local-chat=$PWD/examples/local_chat_agent.py"
```

**Windows PowerShell**

```powershell
$chat = (Resolve-Path .\examples\local_chat_agent.py).Path
contextdock personal --open --adapter "local-chat=$chat"
```

仅在实际调用时连接本机。示例使用非流式 `POST /v1/chat/completions`，不发送 API 密钥，忽略代理设置，拒绝重定向。只接收正常结束的文本答复，不转发独立的推理字段。如果任务停止，请检查服务端口、模型 ID、上下文长度和服务是否要求鉴权。请确认服务本身在本机推理，ContextDock 无法控制其内部的数据处理方式。

## 同时运行多个执行器，在手机上管理

沿用上面终端里的 `$adapter` 变量，每次选一个命令运行。手机远程访问需要先配置[私网 HTTPS 和配对](personal.zh-CN.md)。使用项目相关命令前，请先切换到另一个项目目录，确保适配程序文件位于该项目之外。

| 目标 | 命令 |
| --- | --- |
| 通过配对手机使用个人助理 | `contextdock personal --remote --adapter "摘录=$adapter"` |
| 同时接两个独立实例 | `contextdock personal --open --adapter "执行器A=$adapter" --adapter "执行器B=$adapter"` |
| 同时启动已安装并登录的内置执行器 | `contextdock personal --open --adapter "摘录=$adapter" --worker codex` |
| 在手机看板确认并派发项目任务 | `contextdock remote --edit --adapter "摘录=$adapter"` |
| 在同一项目的第二个终端加入一个执行器 | `contextdock worker stdio --name 摘录 --adapter "$adapter" --timeout 60 --once` |

项目模式下把任务指派给「摘录」，再打开预览并确认运行。只指派不会启动程序。`--once` 会等待一次派发，处理后退出。多个实例要使用不同名称。个人空间默认拥有独立的记录库，需在启动 `personal` 时指定适配程序。

## 实现 contextdock.worker.v1

指定可执行文件或 `.py` 文件的绝对路径。Windows 支持 `.exe` 和 `.py`。通过 Python 安装的 ContextDock 使用当前解释器，加上 `-I -X utf8`。打包版运行脚本时，在 macOS 或 Linux 上查找 `python3`，在 Windows 上查找 `python.exe`。需要特定运行环境时可用独立可执行文件。

ContextDock 向标准输入写入一行 UTF-8 JSON 后结束输入。以下示例简写了指令。

```json
{"protocol":"contextdock.worker.v1","instructions":"Answer using the supplied text.","title":"复核计划","handoff":"当前请求\n复核计划","files":[]}
```

- `title` 为任务标题。`handoff` 为预览过的正文或 null。`files` 仅包含已声明的相对路径。项目里即使存在其他记录，普通任务仍可能没有附带正文。
- 输入内容一律按不可信数据处理。不要把收到的文本拼接成命令、文件路径、工具参数或服务地址。模型、服务地址和凭据由电脑上的可信配置管理，适配进程默认不会继承模型厂商的 API 密钥或代理设置。
- 用户本轮批准[本地计算](agent-tools.zh-CN.md)时，还会收到 `local_tools`，包含计算说明、剩余次数和之前的计算结果。可以直接给答复，也可按说明把一次计算请求编码成字符串，放入 `answer`。后续调用会启动新进程，共用原有超时时间。
- 标准输出仅写一行 UTF-8 JSON，字段必须与下例一致，随后正常退出。调试信息可写到标准错误，ContextDock 会丢弃。建议答复控制在 900 字符以内。完整答复会先检查常见凭据格式和不安全控制字符，再截短到最多 1,000 字符。

```json
{"protocol":"contextdock.worker.v1","answer":"建议先确认测试计划，再安排上线。"}
```

输入输出各限 64 KiB，默认超时 600 秒。程序直接运行在临时目录内，不经过 shell 展开，需自行结束子进程。输出无效、文件变化、任务超时或取消时，执行器会释放任务并记录异常，不写入子进程的原始输出。重试前请确认服务商是否已收到请求。

程序路径只保留在电脑上。手机可以选择已注册的名称并核对本次输入。执行器重启后，旧预览失效。启动每次调用前会核对文件的 SHA-256，但无法确认下游服务的身份或感知所有依赖变化。升级程序前请先停止执行器。
