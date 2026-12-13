# 在自己的电脑上用 Ollama 对话

[English](ollama.md) · [个人助手](personal.zh-CN.md) · [项目任务](remote.zh-CN.md)

模型运行在你的 Windows、macOS 或 Linux 电脑上。可以直接在电脑上试聊，也可以在外面用手机发任务。使用期间电脑需要保持唤醒，Ollama 和 ContextDock 都要运行。本机对话无需云端 AI 账号。

## 在桌面应用里选择模型

1. 在电脑上安装并打开 [Ollama](https://ollama.com/download)。请使用支持 `:local` 来源标记的新版 Ollama。还没有本地对话模型时，请先在 Ollama 里安装。ContextDock 不会自动下载。
2. 打开桌面应用或运行 `contextdock desktop`。选择**只在本机**，点 **选择模型**，勾选 **Ollama**。在**本地模型**下拉菜单中选择已安装的模型，或输入 `ollama list` 里显示的完整名称，例如 `gemma3:4b`。ContextDock 会自动追加 `:local`。
3. 点击**启动并打开助理**。在对话中选择 `ollama`，输入简短问题。核对预览中的模型名和正文后确认发送。

点击**刷新**只会通过 `GET /api/tags` 读取本机列表，不会发送提问。启动时会再次验证模型是否支持对话。如果已设置 `CONTEXTDOCK_OLLAMA_MODEL`，可以在桌面窗口临时改选其他模型，不影响环境变量。更换模型前先停止当前会话。

## 在终端启动

在启动 ContextDock 的终端设置模型名。把示例中的 `gemma3:4b` 换成本机已安装模型的完整名称。

**Windows PowerShell**

```powershell
$env:CONTEXTDOCK_OLLAMA_MODEL = "gemma3:4b"
contextdock personal --open --worker ollama
```

**macOS 或 Linux**

```sh
export CONTEXTDOCK_OLLAMA_MODEL='gemma3:4b'
contextdock personal --open --worker ollama
```

## 出门后用手机发任务

手机无需安装 Ollama。请勿把 11434 端口开放到公网。选好模式后，请按[手机配对和通知指南](personal.zh-CN.md#手机配对和提醒)操作。

- **看进度和接收通知**　可在[桌面窗口](desktop.zh-CN.md)选 **手机只读**。如果已在终端启动本地模型，请保留该终端，另开终端运行 `contextdock personal --remote --read-only`。使用[加密空间](vault.zh-CN.md)时，在桌面窗口先选好空间。若从终端启动，请给两个命令都加上 `--vault` 并解锁同一个已有空间。
- **在手机上提问**　等任务完成后停止本机会话，改选 **手机可操作**，点 **启动手机访问**。所有配对设备都能读写整个个人空间。

通过终端开启手机操作权限时，先按 Ctrl+C 停止本地服务。在同一个终端按用途选择下面一条命令。

| 想做什么 | 在电脑上运行 |
| --- | --- |
| 用手机和本地模型聊天 | `contextdock personal --remote --worker ollama` |
| 在本地模型和已登录的 Codex CLI 之间切换 | `contextdock personal --remote --worker ollama=local --worker codex` |
| 在手机上管理项目和派发任务 | `contextdock remote --edit --worker ollama=writer` |
| 给已运行的项目服务增加一个模型，在同一项目另开终端并设置环境变量后运行 | `contextdock worker ollama --name writer` |

处理项目任务时，先把任务分给 `writer`，再打开执行预览并确认。只分配任务不会调用模型。每个进程使用一个 Ollama 模型。需要切换时，先停止对应进程，修改环境变量后重启并重新预览。

## 让另一个 Agent 复核本地答复

两个执行器都在线后，在「今天」打开[双人接力](relay.zh-CN.md)，选本地执行器先回答。如果选择云端复核，确认接力后，原问题和即将生成的本地答复会自动发给该服务商。若想先检查答复再决定是否分享，请先在普通对话里提问，再手动切换执行器并预览。

## 数据流向

- 这个执行器只连接电脑上的 `http://127.0.0.1:11434`，忽略 `OLLAMA_HOST` 和代理变量，拒绝重定向与云端模型别名。调用失败不会换用其他服务。请确认本机运行的 Ollama 可信，也可在 Ollama 中关闭云端功能。
- 启动和每次回答前，ContextDock 通过 `/api/tags` 和 `/api/show` 核对本机已安装的模型及文本能力。模型摘要与启动时一致后，才会通过 `/api/chat` 发送已确认的文本。请避免在执行中替换模型文件或标签。
- 执行器只接收文本，包括任务中列出的文件名。预览中可包含你确认的文件摘录，个人助理的[本地计算工具](agent-tools.zh-CN.md)需要逐次授权。模型单独返回的推理字段不会保存。已确认的交接、任务和结果会写入日志，有操作权限的设备可查看。只读手机仍能看到近期对话中引用的内容。切换到云端模型前，请在预览里检查历史对话和选中的记忆。
- 异地访问和系统通知仍需联网，会用到私有连接和推送服务。

## 没收到回答怎么办

在电脑上运行 `ollama list`，检查模型名是否一致、是否已经安装到本机、内存是否足够。提示无法连接时，确认 Ollama 正在默认地址运行。提示模型不可用时，更新 Ollama，选择本地对话模型并重启执行器。仅支持向量嵌入的模型和云端标签无法使用。模型被替换、超时或回答未通过安全检查时，任务会退回待处理状态，并留下阻塞记录。重新执行前请先核对任务。
