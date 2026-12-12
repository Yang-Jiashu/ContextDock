# ContextDock

**把一件事交给个人助理，出门后用手机跟进。Codex、Claude 和 Ollama 可以接力处理，你能看到每一步的结果。**

[English](README.md) · [个人版指南](docs/personal.zh-CN.md) · [项目看板](#手机远程管理) · [1.0.0 更新记录](CHANGELOG.md) · [Apache 2.0](LICENSE)

[**下载 1.0.0**](https://github.com/Yang-Jiashu/ContextDock/releases/tag/v1.0.0) · [手机配对和锁屏通知](docs/remote.zh-CN.md) · [目标和跨模型复核](docs/goals.zh-CN.md)

第一次用，请在发布页选择你的电脑系统。也可以使用含中文图文指南的 [Starter.zip](https://github.com/Yang-Jiashu/ContextDock/releases/download/v1.0.0/ContextDock-1.0.0-Starter.zip)，需要 Python 3.11 或以上版本。iPhone 和安卓可从浏览器配对。

![个人助理的桌面端，使用示例任务和模拟对话](docs/personal-desktop-zh.png)

## 用一分钟试试 1.0

打开**目标**，选择**新建目标 → 出行准备**。编辑并保存清单，手机和电脑会显示同一份进度。安装了模型后，可以选“交给助理”，核对提供的资料，再让另一个模型复核。你决定什么时候勾选完成。

- **从现有资料继续**。[导入](docs/bridges.zh-CN.md) Markdown、日历或 LongHorizonOS、DocThinker、WorkplaceThinker 支持的 JSON 字段。点击放大镜查找旧对话和记忆，把选中的内容放进新草稿。
- **在一次授权内使用工具**。在网页版的发送预览勾选[本地工具](docs/agent-tools.zh-CN.md)，试问“三人各付 12.30 元，一共多少钱？”模型可选择计算、日期推算或查找空档。一次授权最多三次模型请求，可能计费。
- **把记录留在自己手里**。目标和进度保存在电脑上。换机时使用[个人备份](docs/backup.zh-CN.md)。备份未加密，请妥善保管。

[分步操作图解](docs/goals.zh-CN.md) · [个人助理的定义、参考项目与边界](docs/personal-agent.zh-CN.md)

## 常用功能

- 用[桌面窗口](docs/desktop.zh-CN.md)启停服务，勾选 Codex、Claude 和[本机 Ollama](docs/ollama.zh-CN.md)。
- 在网页版用[语音、PDF 或图片](docs/capture.zh-CN.md)整理草稿，确认后发送，也可以[预约稍后发送](docs/planner.zh-CN.md)。把回复转成待办、邮件草稿或通过系统菜单分享，有时间的待办可导出到日历。
- 外出时通过手机流量访问电脑。两种手机都可用网页版和 Web Push。另有 [Android 测试版](mobile/android/README.md)和 [iPhone 客户端源码](mobile/ios/README.md)，原生端目前仅覆盖部分功能。

## 在电脑上开始

下载了 Quickstart 快速启动包时，先安装 Python 3.11 或更高版本并完整解压。打开与你电脑匹配的启动文件，按菜单选择本机、手机或桌面窗口，再选择是否接入 AI。首次安装会下载依赖。[快速启动说明](packaging/quickstart/README.md)


如果下载的是源码，请在 Windows、macOS 或 Linux 电脑准备好 Python 3.11 及以上版本和 [uv](https://docs.astral.sh/uv/)，在解压后的源码目录打开终端。第一次安装执行第一行，之后只需执行第二行。

```bash
uv tool install .
contextdock --lang zh personal --open
```

保持终端开启。浏览器未自动打开时，用这台电脑打开终端显示的一次性链接，别把链接发给别人。已有旧版时用 `uv tool install --force .` 升级。[其他安装方式和备份](docs/personal.zh-CN.md)

**无需模型就能试** · 输入“记住我喜欢简短回答”或“明天下午3点提醒我取快递”，核对草稿后保存。输入“今天有什么安排”查看今日概览。这里用本地规则识别常见说法。没有连接模型时不会生成 AI 回复。

**想让 AI 接力** · 在电脑上安装并登录 Codex CLI 和 Claude Code，按 Ctrl+C 停止原命令，再运行下面这条。如果只用一个模型，删掉另一组 `--worker` 参数。

```bash
contextdock --lang zh personal --worker codex --worker claude
```

在对话中选择模型，勾选想分享的记忆，检查将发出的最近问答和本次内容，确认后才发送。下一轮可换模型继续。模型调用可能计费，执行器只回复文字。

## 在手机上继续

手机与电脑都连接同一个 [Tailscale 私网](https://tailscale.com/download)，开启 MagicDNS 和 HTTPS 证书。在电脑上运行以下命令，保持电脑唤醒。只需要待办和记忆时可去掉两组 `--worker` 参数。

```bash
contextdock --lang zh personal --remote --worker codex --worker claude
```

用手机扫码。iPhone 需要通知时，请先用 iOS 16.4 或以上版本的 Safari 将网页添加到主屏幕，从图标启动后再配对。安卓可用 Chrome。输入电脑上的一次性码，再点「开启通知」和「发送测试」。[手机设置与提醒](docs/personal.zh-CN.md#手机配对和提醒)

**只配对自己的可信设备**。个人空间默认与当前项目分开，所有配对设备都能查看和编辑空间内的个人数据。明确加上全局 `--project` 指定已有项目时，确认发给模型的内容和所选记忆副本会进入该项目共享的交接及任务记录。删除记忆不会删除历史副本。[了解数据范围](docs/personal.zh-CN.md#谁能看到记录)

## 手机远程管理

仅管理编程项目时，原有的 `remote`、`phone`、`board` 和 MCP 仍可使用。在个人版页面的同一网址打开 `/board` 可进入所在空间的管理页。想体验两个 Agent 交接，可运行 `contextdock --lang zh demo`，它使用临时项目，无需模型。也可以打开[浏览器交互演示](docs/index.html)。

**手机用 4G、5G 或其他 Wi-Fi 都可以。** 电脑端运行服务，手机通过 Tailscale 私网访问。只想在家里临时查看，可跳到[同一 Wi-Fi 扫码连接](#同一-wi-fi-扫码连接)。

1. 在电脑和手机上[安装 Tailscale](https://tailscale.com/download)，登录同一个私有网络并保持连接。在[管理页的 DNS 设置](https://login.tailscale.com/admin/dns)中开启 MagicDNS 和 HTTPS 证书。申请证书会将电脑域名写入公开证书日志。
2. **一条命令启动远程面板和两个文本执行器**。先在电脑上安装并登录 Codex CLI 和 Claude Code，再进入实际项目目录运行以下命令，保持终端开启。

   ```bash
   contextdock --lang zh remote --edit --worker codex --worker claude
   ```

   只用一个模型时删掉另一组 `--worker` 参数。只管理任务用 `contextdock --lang zh remote --edit`，只查看和接收通知用 `contextdock --lang zh remote`。关闭服务会停止随它启动的执行器。

3. 手机扫描终端里的网址二维码。**iPhone** 要接收通知，请使用 iOS 16.4 或更高版本，在 Safari 点「分享」→「添加到主屏幕」，从主屏幕图标打开后再配对。**安卓**用 Chrome 打开，也可先安装到主屏幕。
4. 启动后 10 分钟内输入电脑显示的 10 位一次性码，点「配对这台设备」。每台手机用不同的码。点「任务完成提醒」旁的「开启」，允许通知后点「测试」，确认手机收到通知。

**管理多个 Agent** · 点 Agent 卡片筛选进度，点「交接」发送消息并填写后续任务标题。在「协作任务」中可对待领取的工作点「指派」或「改派」。所有可编辑手机都使用同一个 `phone` 身份，请只配对可信设备。浏览器 Cookie 在同一主机名的 HTTPS 端口之间共享，请勿在这个主机名下运行不可信服务。

**接力复核** · 在完成通知打开的结果窗口中点「交接结果」，核对草稿并选择下一个 Agent。发送交接后，仍需单独确认才会调用模型。

**让模型回答** · 指派只更新任务接收人。用上面的命令启动后，把待领取任务指派给显示「执行器在线」的 `codex`，点「交给 codex 执行」，检查将发送的内容，再点「确认派发」。模型调用可能计费。执行器不会接管 IDE 或修改代码。[多执行器与数据范围](docs/remote.zh-CN.md#让两个执行器分工)

**通知与时效** · 订阅后，任务正式完成才触发 Web Push。关闭网页后也可收到提醒，实际送达取决于系统权限和推送服务。通知仅显示任务编号及完成状态。默认可配对两台设备，服务从启动起有效 24 小时。重启服务后需要重新配对并开启通知。

## 同一 Wi-Fi 扫码连接

这是编程项目的短时局域网模式，无需 Tailscale。项目任务改派、执行器派发和完成推送请使用上面的 `remote` 模式。

1. 让手机和电脑连上**同一个可信的私人 Wi-Fi**。默认 HTTP 会明文传输访问凭据和项目内容。请避开公共网络，不要把端口映射到公网。
2. 在电脑上进入项目目录，运行 `contextdock --lang zh phone`，默认只读。
3. 启动后 5 分钟内，用手机扫描终端二维码或打开终端里的链接。每个链接仅能配对一次，请勿转发链接或二维码截图。

**想在手机上操作任务**，先按 Ctrl+C 停止服务，再运行 `contextdock --lang zh phone --edit`，扫描新二维码。你可以向指定 Agent 发送交接、附上后续任务、领取待办，以及完成或释放归属 `phone` 的任务。每次配对都共用 `phone` 这个名字，能操作之前用该名字领取的任务。只给可信的人开放编辑权限。

- **连接时长**从电脑启动命令时算起，默认 30 分钟，`--minutes` 可设为 5 到 240。浏览器允许使用 `sessionStorage` 时，刷新同一标签页可保持配对。点击手机上的「断开」撤销访问，或在电脑按 Ctrl+C 停止服务。重新运行命令即可生成新二维码。
- **扫码打不开时**，先检查路由器是否允许设备互访。如果电脑有多张网卡，运行 `contextdock --lang zh phone --host 192.168.1.15 --port 0`，把地址换成电脑在该网络上的实际私有 IPv4 地址（RFC 1918）。端口 0 表示自动选择空闲端口。原有的 `contextdock board` 仍仅供电脑本机只读访问。
- **需要 HTTPS 时**，加上 `--cert cert.pem --key key.pem`。证书须受手机信任，且主题备用名称（SAN）中须包含电脑所用的 IP 地址。

<p>
  <img src="docs/phone-tasks-zh.png" width="270" alt="手机领取电脑上的任务">
  <img src="docs/phone-handoff-zh.png" width="270" alt="在手机上给 Codex 发交接">
</p>

## 接入实际项目

![ContextDock 本地项目面板中的协作示例](docs/dashboard-zh.png)

进入**几个 Agent 共同工作的项目根目录**，选择要使用的客户端。先预览，再写入，最后检查。

```bash
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

| 客户端 | init 参数 | 项目配置 | 可选的指令文件 |
| --- | --- | --- | --- |
| Codex | `codex` | `.codex/config.toml` | `AGENTS.md` |
| Claude Code | `claude` | `.mcp.json` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/mcp.json` | `.cursor/rules/contextdock.mdc` |
| VS Code 编辑器托管 MCP | `vscode` | `.vscode/mcp.json` | `.github/copilot-instructions.md` |
| Gemini CLI | `gemini` | `.gemini/settings.json` | `GEMINI.md` |
| OpenCode | `opencode` | `opencode.json` | `AGENTS.md` |

重启客户端，确认项目可信后按提示启用服务。Codex 用 `codex mcp list` 查看，Claude Code 批准项目配置后用 `claude mcp list` 查看。`doctor` 检查本地配置、指令版本和数据库状态。客户端仍须实际连接并调用工具才会共享内容。ContextDock 不会读取私人聊天、自动替模型作决定或同步代码文件。

- 去掉 `--instructions` 即可保留现有指令文件。升级时再次预览并执行上述初始化命令，未改动的 0.1 和 0.2 版指令块会更新。`preserved_instructions` 列出保留的自定义指令文件。
- 已禁用的服务会保持禁用。同名配置冲突、含注释或尾逗号的 JSON，以及 `opencode.jsonc` 需要手动处理。OpenCode 新配置用 `mcp.servers`，已有 v1 配置保留原格式。提交代码前请检查文件中的机器路径。
- 其他支持 MCP stdio 的客户端可以用 `contextdock --agent reviewer config` 查看配置片段，或启动 `contextdock --project /path/to/project --agent reviewer serve`。

## 完成第一次交接

**在 Codex 里输入**

> 用 ContextDock 把这次分页改动交给 claude。注明分支、改动文件、已跑的测试和剩余风险，同时创建一条验证第二页是否重复的任务。

**在 Claude Code 里继续**

> 用 ContextDock 读取交接摘要，核对当前分支和文件改动，领取分页测试任务。跑完测试后把结果写入任务并标记完成。

也可以直接从命令行参与。下面的例子会写入当前项目记录。

```bash
contextdock --agent codex handoff "已改用游标分页，请检查第二页有无重复项。" --to claude --file api/search.py --file tests/test_search.py --task "验证第二页" --request-id pagination-01
contextdock --lang zh --agent claude brief --max-chars 1200
contextdock task list --status open --to claude
contextdock conflicts api/search.py tests/test_search.py
```

把例子中的 `1` 换成实际返回的**任务编号**。领取并完成检查后，再按真实结果填写最后一条命令。

```bash
contextdock show task 1
contextdock --agent claude task claim 1
contextdock task list --owner claude
contextdock --agent claude task finish 1 "第二页没有重复 ID。"
```

- 换会话后，用 `contextdock show task 1` 找回原始交接、最新任务状态和文件冲突。笔记与任务分别编号，查询笔记用 `contextdock show note 1`。
- `handoff` 把交接记录和可选的后续任务一起保存。`--to` 指定建议接手人，项目内其他人也能查看和领取。单独建任务可用 `contextdock task create "复核分页" --file api/search.py --to reviewer --request-id review-01`。同一 Agent 重试相同请求时沿用原编号。
- 已领取任务包含同一规范化路径时，新任务默认无法领取。检查只覆盖主动列出的路径，不会锁住实际文件。双方协调后可以使用 `task claim 1 --allow-overlap`。暂停时由原领取人执行 `task release 1`。同一工具同时开多个会话时，建议给它们设置不同的 Agent 名。
- 可用 `contextdock search "第二页 游标" --all-words --kind handoff --from codex --to claude --file api/search.py` 查找上面的记录。默认按连续字符串匹配，`--all-words` 要求每个空格分隔的词都命中。

## 记录 Git 状态和查看面板

```bash
contextdock checkpoint --dry-run
contextdock checkpoint
contextdock watch --interval 5
```

先用预览检查可能共享的分支名和路径。第一次扫描干净的工作树只建立基线。分支、提交或已跟踪路径的状态变化时，会写入一条进展记录，最多列出 20 个路径。工具不保存源码或 diff，会跳过未跟踪文件、子模块改动、隐藏路径和部分敏感名称。连续修改同一文件而 Git 状态没变时，可能不会产生新记录。

`watch` 在前台定期检查，按 Ctrl+C 停止。另开终端运行 `contextdock board`，访问打印出的本机地址，通常是 <http://127.0.0.1:8765/>。端口占用时使用 `--port 0`。只读面板最多载入 300 条动态和 500 个任务，提示已载入任务间的文件重叠。关闭面板不影响共享。

## 把记录带到另一台电脑

```bash
contextdock export switch.contextdock.json --dry-run
contextdock export switch.contextdock.json
```

预览会列出被标记的记录编号和原因。常规导出遇到这些记录会停止。如需主动跳过，先运行 `contextdock export switch.contextdock.json --dry-run --skip-unsafe` 核对数量，确认后去掉 `--dry-run`。快照为明文，传输前请人工核对。上限为 10 MiB 和 10,000 条记录，目标文件必须不存在，目录须支持硬链接。

在另一台电脑的目标项目里执行以下命令。

```bash
contextdock import switch.contextdock.json --dry-run
contextdock import switch.contextdock.json
```

导入保留来源并跳过重复记录。任务进展会作为历史记录带过去，当前任务、归属和代码文件仍留在原处。后续更新需要再次传输。

## 14 个 MCP 工具

| 工具 | 用法 |
| --- | --- |
| `context_brief` | 读取 Markdown 摘要，默认 4,000 字符，可设为 500 至 32,000 |
| `context_read` | 读取近期动态与任务，或传入 `after` 获取增量 |
| `context_get` | 传入 `record_type`（`task` 或 `note`）和 `record_id`，获取原始交接、关联任务和文件冲突 |
| `context_wait` | 等待指定版本之后的新记录，最长 30 秒 |
| `context_search` | 用 `query` 搜索，结合 `kind`、`agent`、`to_agent`、`file` 和 `match_all` 筛选 |
| `context_write` | 记录决策、进展、阻塞、交接或普通笔记 |
| `context_handoff` | 传入 `body`，按需加 `to_agent`、`files`、`task_title` 和 `request_id` |
| `context_checkpoint` | 传 `dry_run=true` 预览 Git 状态，默认记录变化 |
| `task_create` | 指定 `title`，可附 `files`、`to_agent` 和 `request_id` |
| `task_list` | 按 `status`、`owner` 或 `to_agent` 筛选 |
| `task_conflicts` | 查询哪些已领取任务涉及 `files` 中的路径 |
| `task_claim` | 按 `task_id` 领取任务，默认 `allow_overlap=false` |
| `task_release` | 释放自己领取的任务 |
| `task_finish` | 附上结果摘要，完成自己的任务 |

资源 `contextdock://project/brief` 提供 JSON 快照。`context_read` 默认返回最近 20 条动态，增量读取时把 `next_after` 作为下一次的 `after`。`has_more` 为真时继续翻页，从第一条回放用 `after=0`。搜索和任务列表使用 `next_before` 翻页。每页 1 至 50 条，每条笔记最多 4,000 字符和 20 个项目相对路径。

## 存储与使用边界

- 用 `contextdock info` 查看 SQLite 数据库路径，默认在 `~/.contextdock/`。Git 子目录和关联 worktree 共用主工作树的项目记录。独立克隆通常各自隔离。非 Git 项目请让各客户端选择同一目录。
- 单独隔离记录可设置 `CONTEXTDOCK_HOME` 或在子命令前加 `--home /absolute/path`。初始化、命令行和面板都要指向同一目录。移动项目前先导出，备份数据库前先停用相关客户端。
- 仅在可信的本机账号下使用。Agent 名没有身份认证功能。记录和导出文件以明文存储，本机其他进程可能访问面板。请勿写入密钥或敏感信息，自动检查可能漏报。先核对其他 Agent 留下的记录再操作。客户端读取的内容可能送到模型服务商。
- 停用某个 MCP 客户端时，删除相应配置里的 `contextdock` 项和指令文件里带标记的规则块。卸载软件会保留数据库。

[开发指南](CONTRIBUTING.md) 包含测试命令及可选的真实 Codex 验证。项目采用 [Apache 2.0](LICENSE) 许可证，依赖项遵循各自许可。
