# 编程项目的多 Agent 交接

[English](projects.md) · [返回首页](../README.zh-CN.md) · [远程访问与执行器](remote.zh-CN.md)

让多个编程工具共用一份本地项目记录。换工具时，接手的 Agent 可以查阅关键决策、涉及文件、测试结果和剩余任务。写入交接本身不会调用模型。

[试用演示](#试一次交接) · [接入客户端](#接入实际项目) · [交接任务](#完成第一次交接) · [Git 与面板](#记录-git-状态和查看面板) · [同一 Wi-Fi](#同一-wi-fi-扫码连接) · [迁移记录](#把记录带到另一台电脑) · [24 个 MCP 工具](#24-个-mcp-工具) · [存储与使用边界](#存储与使用边界)

## 试一次交接

安装 ContextDock 后，在任意目录运行以下命令。

```bash
contextdock --lang zh demo --board
```

两个本地 MCP 客户端会在临时项目中按脚本完成一次交接。名为 `codex` 的客户端创建“补充空输入的回归测试”任务，名为 `claude` 的客户端读取交接、领取任务并写回示例结果。终端显示 `done` 后，打开它打印的本机地址查看只读面板。按 Ctrl+C 停止演示并清理临时数据。

演示使用真实 MCP 进程，无需调用模型，不会改动你的项目或实际执行示例测试。想免安装体验，也可以在解压后的源码目录中打开[浏览器模拟演示](index.html)。

## 接入实际项目

![ContextDock 本地项目面板中的协作示例](dashboard-zh.png)

进入**几个 Agent 共同工作的项目根目录**，选择要使用的客户端。先预览，再写入，最后检查。

```bash
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

新配置用 `contextdock` 启动，默认从项目根目录解析 `.`。客户端需要在 PATH 上找到它。旧版和 `--absolute-paths` 生成的固定配置需在移动后手动调整。自定义数据目录和本地忽略规则见[配置说明](client-config.zh-CN.md)。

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

按实际任务编号和 `task_version` 操作。新建任务从 1 开始，首次领取后为 2。用返回的新版本完成或释放任务。旧版任务首次升级时从 1 起算，旧参数 `--revision` 仍使用该任务对应的日志编号。

```bash
contextdock show task 1
contextdock --agent claude task claim 1 --task-version 1
contextdock task list --owner claude
contextdock --agent claude task finish 1 "第二页没有重复 ID。" --task-version 2
```

- 换会话后，用 `contextdock show task 1` 找回原始交接、最新任务状态和文件冲突。笔记与任务分别编号，查询笔记用 `contextdock show note 1`。
- `handoff` 把交接记录和可选的后续任务一起保存。`--to` 指定建议接手人，项目内其他人也能查看和领取。单独建任务可用 `contextdock task create "复核分页" --file api/search.py --to reviewer --request-id review-01`。同一 Agent 重试相同请求时沿用原编号。即使任务已转派，按最初创建参数重试也会返回当前任务，保留新的接手人。
- 已领取任务包含同一规范化路径时，新任务默认无法领取。检查只覆盖主动列出的路径，不会锁住实际文件。双方协调后可以使用 `task claim 1 --allow-overlap`。暂停时由原领取人执行 `contextdock --agent claude task release 1 --task-version 2`。
- 同一工具同时开多个会话时，建议使用不同的 Agent 名。每次领取成功请保存返回的版本号。同名 Agent 再次领取同一任务后，完成或释放时必须带上本次领取的版本。遇到冲突先查看任务记录，确认当前归属后再操作。
- 执行器意外退出后，其他执行器的心跳或重启会检查已过期的自动领取记录。任务恢复为待领取，对话显示本轮已过期。请先确认上次操作的实际结果，再决定是否重新派发。恢复过程会保留人工领取的任务，也不会自动重发。
- 可用 `contextdock search "第二页 游标" --all-words --kind handoff --from codex --to claude --file api/search.py` 查找上面的记录。默认按连续字符串匹配，`--all-words` 要求每个空格分隔的词都命中。

## 记录 Git 状态和查看面板

```bash
contextdock checkpoint --dry-run
contextdock checkpoint
contextdock watch --interval 5
```

先用预览检查可能共享的分支名和路径。第一次扫描干净的工作树只建立基线。分支、提交或已跟踪路径的状态变化时，会写入一条进展记录，最多列出 20 个路径。工具不保存源码或 diff，会跳过未跟踪文件、子模块改动、隐藏路径和部分敏感名称。连续修改同一文件而 Git 状态没变时，可能不会产生新记录。

`watch` 在前台定期检查，按 Ctrl+C 停止。另开终端运行 `contextdock board`，访问打印出的本机地址，通常是 <http://127.0.0.1:8765/>。端口占用时使用 `--port 0`。只读面板最多载入 300 条动态和 500 个任务，提示已载入任务间的文件重叠。关闭面板不影响共享。

## 同一 Wi-Fi 扫码连接

这是编程项目的短时局域网模式，无需 Tailscale。项目任务改派、执行器派发和完成推送请使用 [`remote` 模式](remote.zh-CN.md)。

1. 让手机和电脑连上**同一个可信的私人 Wi-Fi**。默认 HTTP 会明文传输访问凭据和项目内容。请避开公共网络，不要把端口映射到公网。
2. 在电脑上进入项目目录，运行 `contextdock --lang zh phone`，默认只读。
3. 启动后 5 分钟内，用手机扫描终端二维码或打开终端里的链接。每个链接仅能配对一次，请勿转发链接或二维码截图。

**想在手机上操作任务**，先按 Ctrl+C 停止服务，再运行 `contextdock --lang zh phone --edit`，扫描新二维码。你可以向指定 Agent 发送交接、附上后续任务、领取待办，以及完成或释放归属 `phone` 的任务。每次配对都共用 `phone` 这个名字，能操作之前用该名字领取的任务。只给可信的人开放编辑权限。

- **连接时长**从电脑启动命令时算起，默认 30 分钟，`--minutes` 可设为 5 到 240。浏览器允许使用 `sessionStorage` 时，刷新同一标签页可保持配对。点击手机上的「断开」撤销访问，或在电脑按 Ctrl+C 停止服务。重新运行命令即可生成新二维码。
- **扫码打不开时**，先检查路由器是否允许设备互访。如果电脑有多张网卡，运行 `contextdock --lang zh phone --host 192.168.1.15 --port 0`，把地址换成电脑在该网络上的实际私有 IPv4 地址（RFC 1918）。端口 0 表示自动选择空闲端口。原有的 `contextdock board` 仍仅供电脑本机只读访问。
- **需要 HTTPS 时**，加上 `--cert cert.pem --key key.pem`。证书须受手机信任，且主题备用名称（SAN）中须包含电脑所用的 IP 地址。

<p>
  <img src="phone-tasks-zh.png" width="270" alt="手机领取电脑上的任务">
  <img src="phone-handoff-zh.png" width="270" alt="在手机上给 Codex 发交接">
</p>

## 把记录带到另一台电脑

换电脑并保留任务状态及编号，请看[加密项目迁移](project-backup.zh-CN.md)。要合并记录，请看[明文交接指南](transfer.zh-CN.md)。写文件时必须明确选择范围。`--notes-only` 只包含日志，`--full` 还包含项目记忆的全部历史正文，包括已更正、归档和过期的内容。

```bash
contextdock export ../switch.contextdock.json --notes-only --dry-run
contextdock export ../switch.contextdock.json --notes-only
```

预览会列出被标记的记录编号和原因。核对后再执行第二行。常规导出遇到这些记录会停止。主动舍弃被标记内容时，在两行都加 `--skip-unsafe`。请在仓库外的私密目录选择一个新文件，目标文件系统必须支持硬链接。传输前请人工复核明文快照。

在另一台电脑的目标项目里执行以下命令。

```bash
contextdock import ../switch.contextdock.json --dry-run
contextdock import ../switch.contextdock.json --confirm SHA256
```

将 `SHA256` 替换为上一步返回的 `sha256`。导入保留来源并跳过重复记录。任务以历史笔记形式出现，不转移任务执行权。

## 24 个 MCP 工具

| 工具 | 用法 |
| --- | --- |
| `context_brief` | 读取 Markdown 摘要，默认 4,000 字符，可设为 500 至 32,000 |
| `context_read` | 读取近期动态与任务，或传入 `after` 获取增量 |
| `context_get` | 传入 `record_type`（`task` 或 `note`）和 `record_id`，获取原始交接、关联任务和文件冲突 |
| `context_wait` | 等待指定版本之后的新记录，最长 30 秒 |
| `context_find` | 在有效项目记忆和日志笔记中联合查询，使用 `source` 区分编号 |
| `context_search` | 用 `query` 搜索，结合 `kind`、`agent`、`to_agent`、`file` 和 `match_all` 筛选 |
| `context_write` | 记录决策、进展、阻塞、交接或普通笔记 |
| `context_handoff` | 传入 `body`，按需加 `to_agent`、`files`、`task_title` 和 `request_id` |
| `context_checkpoint` | 传 `dry_run=true` 预览 Git 状态，默认记录变化 |
| `memory_publish` | 发布已核对的项目记忆 |
| `memory_recall` | 按 `min_score` 筛选，查看 `matched_terms` 和别名 |
| `memory_list` | 分页列出记录和状态 |
| `memory_get` | 按编号获取当前版本 |
| `memory_history` | 查看历史版本与原文 |
| `memory_correct` | 按当前版本号更正正文 |
| `memory_archive` | 按当前版本号归档，使其退出召回 |
| `memory_restore` | 重新启用或恢复为一个新版本 |
| `memory_forget` | 删除记录及其历史版本 |
| `task_create` | 指定 `title`，可附 `files`、`to_agent` 和 `request_id` |
| `task_list` | 按 `status`、`owner` 或 `to_agent` 筛选 |
| `task_conflicts` | 查询哪些已领取任务涉及 `files` 中的路径 |
| `task_claim` | 按 `task_id` 领取任务，可传 `expected_task_version`，默认 `allow_overlap=false`。保存返回的 `task_version` |
| `task_release` | 以领取时的版本为 `expected_task_version`，释放自己的任务 |
| `task_finish` | 以领取时的版本为 `expected_task_version`，附上摘要完成任务 |

资源 `contextdock://project/brief` 提供 JSON 快照。`context_read` 默认返回最近 20 条动态，增量读取时把 `next_after` 作为下一次的 `after`。`has_more` 为真时继续翻页，从第一条回放用 `after=0`。搜索和任务列表使用 `next_before` 翻页。每页 1 至 50 条，每条笔记最多 4,000 字符和 20 个项目相对路径。

MCP 客户端只能操作启动时绑定的项目。为避免模型任意读写本机文件、切换工作区或接触口令，项目绑定、导出导入、备份和维护只在本机 CLI 提供。请按[执行器交接指南](agent-runtime.zh-CN.md)确认哪些内容会送到模型。

运行 `contextdock conflicts` 可查看已领取任务之间的所有重叠，传入路径可检查待领取的文件。兼容已有脚本，常规 JSON 命令可显式加 `--envelope` 获得统一的 `ok` 和 `result` 或 `error`。例如 `contextdock --local-time --envelope task list` 会在 UTC 时间旁增加本地偏移。机器协议继续使用 UTC。

## 移动、重命名和复制项目

从 v2.1.0 起，项目标记和本机登记信息一起识别项目。

1. 停掉旧客户端，备份 ContextDock 数据目录。**先在原目录用新版运行一次 `contextdock info`**。记下 `database`。旧版数据库会原地登记。已经移动的旧项目请用[预览并找回](project-recovery.zh-CN.md)。
2. 在同一台电脑、同一文件系统移动或重命名后，用相同的 `--home` 运行 `contextdock info`。数据库路径应保持不变。检查 `contextdock memory list`，并把各 MCP 客户端配置中绝对路径 `--project` 更新为新目录，重启后运行 `contextdock doctor`。
3. Git 的标记通常位于共享的 `.git/contextdock-id`，普通目录使用 `.contextdock-id`。标记只含随机值，请保留它，不要提交到版本库。备份时一并保留数据目录里的 `project-bindings.db` 和项目数据库。

用文件复制、跨盘迁移时，若出现「Copied project marker」，以下两个命令只选一个，使用实际的项目根目录。原目录可以已经移走。关联后两个目录中的 Agent 能读写**同一份**项目记录。

```sh
contextdock --project ./copy project link --from ./original
contextdock --project ./copy project separate
```

`link` 要求原地址和标记与本机登记信息匹配，`separate` 给副本分配独立记录。两者均拒绝覆盖已有绑定。普通 Git 克隆不携带标记。标记本身不能跨电脑传送数据，换机请使用[加密项目备份](project-backup.zh-CN.md)。

解除关联前停止使用副本的所有客户端。运行 `contextdock --project ./copy project unlink --from ./original --dry-run`，核对后去掉 `--dry-run`。原项目必须仍在场。该操作只删除副本登记，保留标记及原库。副本下次使用前，请选 `project separate` 新建独立空库，或再次 `project link --from ./original`。

## 存储与使用边界

- 用 `contextdock info` 查看 SQLite 数据库路径，默认在 `~/.contextdock/`。普通 Git 子目录和关联 worktree 共用主工作树的项目记录。把带有 `.contextdock-id` 的独立目录移进另一仓库后，该目录仍保留独立身份。写入前用 `info` 核对。此时 Git checkpoint 会拒绝采集外层仓库的变更。独立克隆通常各自隔离。非 Git 项目请让各客户端选择同一目录。
- 单独隔离记录可设置 `CONTEXTDOCK_HOME` 或在子命令前加 `--home /absolute/path`。初始化、命令行和面板都要指向同一目录。移动前先停用客户端并备份数据目录。个人空间与项目日志分别备份。
- 仅在可信的本机账号下使用。Agent 名没有身份认证功能。项目日志和导出的 JSON 为明文，本机其他进程可能访问面板。请勿写入密钥或敏感信息，自动检查可能漏报。先核对其他 Agent 留下的记录再操作。客户端读取的内容可能送到模型服务商。
- 停用某个 MCP 客户端时，删除相应配置里的 `contextdock` 项和指令文件里带标记的规则块。卸载软件会保留数据库。

[开发指南](../CONTRIBUTING.md) 包含测试命令及可选的真实 Codex 验证。[仅非商业用途免费，企业内部业务等商用须事先书面授权](../LICENSE)，依赖项遵循各自许可。
