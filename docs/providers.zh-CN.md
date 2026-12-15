# 选择 Agent，接入自己的 API

[English](providers.md) · [桌面端](desktop.zh-CN.md) · [个人助手](personal.zh-CN.md) · [手机访问](remote.zh-CN.md) · [Agent 交接](agent-runtime.zh-CN.md)

想让 Codex 写上线方案，再让 DeepSeek 找遗漏？在电脑上启动两个执行端，选好谁起草、谁复核，确认要发送的内容即可。你选择的服务商能收到获批的文本，并可能按用量收费。

## 从聊天页直接添加

在最新主分支的仓库根目录运行 `uv run contextdock --lang zh personal --open`。点 **连接 Agent**，为助手取一个唯一的名字，选择执行器和连接方式。可先测试，再点 **启动并选中**。用不同名字重复添加，可同时连接同一家的两个模型。聊天页可以随时停掉在该页面启动的助手。停止服务或断开本机配对会清除这些连接。

[![在本机选择 DeepSeek API](showcase/providers-zh.png)](deepseek-harness.zh-CN.md)

使用[手机模式](desktop.zh-CN.md)前，在电脑端选好助手。手机只能选择正在运行的助手。切换网关或重启执行器后请重新预览。原生 CLI 可能附加自己的运行信息，例如临时工作目录。只向信任的服务发送文本。

## 在电脑上选择执行端

运行 `contextdock desktop`。选中执行端，点 **配置 API**，填写本次使用的地址、协议、模型 ID 和密钥，再点 **本次使用**。桌面窗口仅在内存中保留密钥。需要下次复用地址和模型时，可以用下面的 CLI 命名配置。

| 执行端 | 电脑上需要准备什么 | 自定义 API 协议 |
| --- | --- | --- |
| `codex` | [Codex CLI](https://developers.openai.com/codex/cli/)，本机登录或配置网关 | `responses` |
| `claude` | [Claude Code](https://code.claude.com/docs/en/setup)，本机登录或配置网关 | `messages`，地址以 `/v1` 结尾 |
| `dsh` | [DeepSeek Harness](deepseek-harness.zh-CN.md) 的 `dsh` 命令和密钥 | `chat` |
| `deepseek` | 直连 DeepSeek API，设置 `DEEPSEEK_API_KEY` | `chat` |
| `api` | 兼容的服务地址和准确的模型 ID | `chat`、`responses` 或 `messages` |
| `ollama` | [本机 Ollama 模型](ollama.zh-CN.md) | 使用 Ollama 设置 |
| `stdio` | [自己信任的外部程序](stdio.zh-CN.md) | 使用 `--adapter` |

把 CLI 装在项目目录外，确保电脑的 PATH 能找到它。指定配置后，执行端会使用该配置中的模型和地址。使用命名配置的 CLI 即使连接本机服务也要提供密钥。直接调用 API 无需安装对应厂商的 CLI。内置执行端处理经你确认的文本请求，不会接管打开的 IDE。

## 先试一次 Codex 起草、DeepSeek 复核

在即将启动 ContextDock 的终端中设置 `DEEPSEEK_API_KEY`。可以用密码管理器，也可以按下面的方式在隐藏输入框中粘贴密钥，避免密钥出现在命令历史中。

**macOS 或 Linux 的 Bash**

```bash
read -rsp 'DeepSeek API key: ' DEEPSEEK_API_KEY
echo
export DEEPSEEK_API_KEY
```

**Windows PowerShell**

```powershell
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'DeepSeek API key' -AsSecureString)).Password
```

安装并登录 Codex 后，启动两个执行端。

```sh
contextdock personal --open --worker codex=writer --worker deepseek=reviewer
```

在[接力](relay.zh-CN.md)中让 **writer** 写三步上线方案，再让 **reviewer** 找出一条遗漏的回滚条件。检查两个接收方和待发送内容后确认。希望自己先读完初稿再决定发给谁时，可以分两次对话操作。

`deepseek` 与 `dsh` 默认都使用 `https://api.deepseek.com` 上的 `deepseek-flash`。想用 DeepSeek Harness 复核，装好 `dsh` 后把第二个参数改成 `--worker dsh=reviewer`。要换模型，可按下文保存一份配置，使用账号实际可用的模型 ID。

## 保存自己的网关配置

把下方示例地址和模型 ID 换成服务商提供的值。参照上面的隐藏输入方式，用网关专属密钥设置 `WORK_API_KEY`。以下命令都在电脑上执行。

```sh
contextdock provider set work --protocol chat --base-url https://gateway.example/v1 --model vendor/model --key-env WORK_API_KEY
contextdock provider list
contextdock provider check work
contextdock personal --open --worker api:work=analyst
```

- **填到 API 根地址即可。** 服务商要求带版本号时，保留 `/v1`。直连执行端会按协议补上 `/chat/completions`、`/responses` 或 `/messages`。使用 HTTPS，地址中不要放账号密码、查询参数或片段。HTTP 只允许 `127.0.0.1`、`localhost` 或 `[::1]`。本机免密服务可以省略 `--key-env`，用 `api` 直连。
- **每个网关单独设置密钥。** `--key-env` 后面填以 `_KEY` 或 `_TOKEN` 结尾的大写环境变量名。不要把真实密钥放进命令参数、配置名、地址或模型 ID。命名配置中的 `OPENAI_API_KEY`、`ANTHROPIC_API_KEY` 和 `DEEPSEEK_API_KEY` 仅限各自官方 HTTPS 地址。第三方网关请另设变量和密钥。
- **分清本机检查和联网检查。** `list` 不联网，`configured` 表示本机参数足以创建 API 连接。`check` 仅向根地址下的 `/models` 发一次 `GET` 请求，按配置携带鉴权信息并核对完整模型 ID。不会发送提示词或项目内容。有些网关不提供模型列表，可向服务商确认协议和权限，再批准一次简短请求。
- **修改和删除。** 重复执行同名的 `provider set` 会替换原配置。`contextdock provider remove work` 会删除这份配置。改动后重启执行端。删除配置不会吊销密钥，用完后请关闭终端或清除环境变量。

也可以只用环境变量。设置 `CONTEXTDOCK_API_BASE_URL`、`CONTEXTDOCK_API_MODEL`、`CONTEXTDOCK_API_KEY` 和可选的 `CONTEXTDOCK_API_PROTOCOL`（默认 `chat`），然后运行 `contextdock personal --open --worker api`。

## 在不同会话里复用配置

`--worker 引擎[:配置名][=执行端名]` 可以重复使用。例如 `--worker api:work=writer --worker dsh:work=reviewer` 会让一个执行端直连网关，另一个通过 Harness 访问同一网关。直连执行端使用非流式响应，DeepSeek Harness 使用流式响应，请先确认网关支持两种模式。省略执行端名时会用配置名，未指定配置则用引擎名。同一会话中名字要唯一，`phone` 留给配对设备。

| 场景 | 命令 |
| --- | --- |
| 从已配对的手机使用个人助手 | `contextdock personal --remote --worker api:work` |
| 手机派发共享项目任务 | `contextdock --project . remote --edit --worker api:work=analyst` |
| 在已有项目会话中等待一次确认派发，完成后退出 | `contextdock --project . worker api --profile work --name analyst --once` |
| Codex 使用 Responses 网关 | `contextdock worker codex --profile responses-gateway` |
| Claude Code 使用 Messages 网关 | `contextdock worker claude --profile messages-gateway` |

先建立对应的配置。配置名用小写英文字母开头，最多 48 位，可含数字、下划线和连字符。`api` 和 `deepseek` 是预留的环境配置名。本机只保存协议、地址、模型 ID 和环境变量名。配置位于数据目录的 `providers` 子目录，按 `--home`、`CONTEXTDOCK_HOME`、`~/.contextdock` 的顺序确定数据目录。请使用项目目录外自己信任的私有位置，例如 `contextdock --home ~/.contextdock provider list`。

外出前先[配置私有 HTTPS 并配对手机](remote.zh-CN.md)。电脑要保持唤醒，会话要持续运行。有编辑权限的手机可选择在线执行端。密钥只需在电脑上配置。共享项目的其他成员能看到交接内容和结果，涉及私人信息的请求请留在个人空间。
