# ContextDock

让 Codex、Claude Code、Cursor、VS Code、Gemini CLI、OpenCode 和命令行在同一台电脑上共用一份项目记录。换工具或换会话后，接手的 Agent 可以看到上次做了什么、改动在哪里、哪些检查通过了，以及下一步由谁负责。

[English](README.md) · [浏览器交互演示](docs/index.html) · [独立安装包构建指南](packaging/README.md) · [Apache 2.0](LICENSE)

![ContextDock 本地面板，示例数据](docs/dashboard-zh.png)

## 一分钟试用

零安装体验可以直接在浏览器打开解压后的 docs/index.html。这个演示用标签页的临时数据模拟接力，不连接外部服务。

从源码安装需要 Python 3.11 或以上版本。解压源码包，在包含 `pyproject.toml` 的目录执行以下命令。

```bash
uv tool install .
contextdock demo
```

已有 Python 虚拟环境也可以使用 `python -m pip install .`。下载的是 wheel 时，执行 `python -m pip install ./contextdock-0.2.0-py3-none-any.whl`。安装时需要下载依赖。安装完成后可离线运行，ContextDock 本身无需模型密钥。

`contextdock demo` 用两个独立的 MCP 服务进程在临时目录里模拟一次交接。它不会调用付费模型，也不会污染项目记录。运行 `contextdock demo --board` 还可打开终端打印的本机地址查看示例，按 Ctrl+C 退出。

## 接入实际项目

进入**你希望几个 Agent 一起工作的项目根目录**，只选择实际使用的客户端。

```bash
cd /path/to/your-project
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
contextdock board
```

第一条 init 预览将写入的文件。第二条合并项目配置，并在指令文件中添加交接约定。如果你已有自己的规则，可以去掉 `--instructions`。面板默认地址为 <http://127.0.0.1:8765/>，端口占用时用 `contextdock board --port 0`。面板只负责查看，关闭它不影响 Agent 间共享。

| 客户端 | 项目配置 | 加上 --instructions 后还会更新 |
| --- | --- | --- |
| Codex | `.codex/config.toml` | `AGENTS.md` |
| Claude Code | `.mcp.json` | `CLAUDE.md` |
| Cursor | `.cursor/mcp.json` | `.cursor/rules/contextdock.mdc` |
| VS Code 编辑器托管 MCP（vscode） | `.vscode/mcp.json` | `.github/copilot-instructions.md` |
| Gemini CLI（gemini） | `.gemini/settings.json` | `GEMINI.md` |
| OpenCode（opencode） | `opencode.json` | `AGENTS.md` |

可以用 `contextdock init vscode gemini opencode --instructions` 接入后三项。doctor 检查本地配置与数据库健康情况。包含注释或尾逗号的 JSON 文件需要手动编辑。OpenCode 新配置使用 v2 格式，已有 v1 配置保留原格式。

- 重开项目或启动新会话。Codex 只在受信项目加载项目配置，可用 `codex mcp list` 检查。Claude Code 首次加载项目配置时会要求批准，可用 `claude mcp list` 检查。Cursor 在 MCP 设置中启用 contextdock。
- 生成的配置包含本机 Python 环境和项目的绝对路径。保留该安装环境，提交代码前检查差异，避免把机器路径带给其他人。同名服务器配置冲突时会停止，重复执行相同的初始化不会重复添加。
- 配置中客户端名也是默认的 Agent 名。多个 Codex 会话要区分任务归属时，可在各自 worktree 的配置里使用不同的 `--agent` 值，例如 `codex-ui` 和 `codex-api`。
- 其他支持 MCP stdio 的客户端可以通过 `contextdock --agent reviewer config` 打印标准 JSON 配置片段，或直接启动 `contextdock --project /absolute/path --agent my-agent serve`。GUI 客户端若找不到命令，使用可执行文件的绝对路径。

### 第一次交接

可以在 Codex 里输入下面这句话。

> 用 ContextDock 读取当前项目上下文。请把刚才的改动、涉及文件、测试结果和剩余风险写成 handoff，交给 claude。把还要补的测试建成任务，告诉我编号。

在 Claude Code 里继续。

> 用 ContextDock 读取交接记录并查看未领取任务。先核对当前分支上的改动，再领取对应的测试任务。完成后写回测试结果和遗留问题。

客户端须实际调用 MCP 工具才能共享内容。附加的项目指令会提醒 Agent 在启动和交接时读写，无法强制模型自动调用，也不会同步私人对话、隐藏推理、编辑器状态或代码文件。不同工作树请在记录里写清分支与提交号。

## 人和脚本也能参与

```bash
contextdock write "搜索接口统一使用 cursor 分页" --kind decision --file api/search.py
contextdock --agent codex write "请检查第二页有无重复项" --kind handoff --to claude
contextdock --agent claude read
contextdock search "分页"
contextdock brief
contextdock task create "验证连续翻页"
contextdock task list --status open
```

将以下示例中的 1 换成实际任务编号。

```bash
contextdock --agent claude task claim 1
contextdock --agent claude task finish 1 "连续翻页测试已通过"
```

暂停工作时用 `contextdock --agent claude task release 1` 释放已领取的任务。需要给不支持 MCP 的模型提供近况时，可以复制面板摘要或执行 `contextdock brief > handoff.md`，分享前先人工核对。

## 把记录带到另一台电脑

```bash
contextdock export switch.contextdock.json
# 在新电脑上，进入要接手的项目，检查文件并预览
contextdock import switch.contextdock.json --dry-run
contextdock import switch.contextdock.json
```

导出是明文快照。请先核对内容再传输。上限 10 MiB 和 10,000 条记录，目标文件必须不存在，目录须支持硬链接。导入会标注原始来源，自动跳过重复内容。任务进展会作为历史记录带过去，任务归属仍留在原项目。两台电脑后续的改动需要再次导出和导入。

## MCP 接口

| 工具 | 用法 |
| --- | --- |
| `context_brief` | 给小窗口模型的交接摘要，优先保留定向消息和未完成任务。默认 4,000 字符，支持 500 至 32,000 字符 |
| `context_read` | 不给 after 时取近期动态、任务和较早的决策或定向消息。保存 next_after 作为增量游标 |
| `context_wait` | 给出 after 等待新记录，最长 30 秒，超时后返回当前状态 |
| `context_write` | 保存正文 body、kind、相对路径 files 和收件标签 to_agent。重试同一条时传同一个 request_id |
| `context_search` | 对正文、路径、类型和 Agent 名做 Unicode 字符串匹配。使用 next_before 翻页 |
| `task_create` / `task_list` | 新建任务或按 open、claimed、done 筛选 |
| `task_claim` / `task_release` / `task_finish` | 领取、释放、完成任务。任务和对应动态在同一事务提交 |

支持 `decision`、`progress`、`handoff`、`blocker` 和 `note`。正文上限 4,000 字符，最多附 20 个相对文件路径。工具只记录这些路径，不读取文件。MCP 资源 `contextdock://project/brief` 提供最近 10 条动态及任务的 JSON 快照。

默认返回最新 20 条动态，limit 为 1 到 50。传入 after 时按 ID 从旧到新返回增量，after=0 从首条开始。若 has_more 为真，继续用 next_after 翻页，避免直接跳到最新 revision。首次快照最多含 50 个任务，使用 task_list 翻页可查更早任务。面板最多载入 300 条动态和 500 个任务，历史内容可用命令行搜索。

## 本地存储和边界

- 每个客户端单独启动 stdio 进程，按项目定位同一个 SQLite 文件。默认目录为 `~/.contextdock/`，用 `contextdock info` 查看数据库路径。可在初始化前设置 `CONTEXTDOCK_HOME`，或在命令前加 `--home /absolute/path`。以后用 CLI 和面板也要指向同一目录。
- 对普通 Git 仓库使用主工作树的绝对路径作为隔离标识，副工作树共享历史。在有 Git 的情况下可从仓库子目录执行。同一 Git 仓库内的子项目共用记录，需要单独隔离时，初始化、运行 CLI 和面板时都传入相应的 `--home /absolute/path`。两个独立克隆、两个同名目录会分开。非 Git 项目请使用相同的项目路径。移动项目后路径会变化，重新配置前可先备份旧库。
- 数据以明文保存在本机。仅在互相信任的同一系统用户下使用。Agent 名用于协作，没有身份认证，定向交接对项目内所有参与者可见。任务认领能防止同时领取，不能锁定代码文件。面板只监听本机回环地址，本机其他进程仍可能访问它。
- 工具会拦截少数常见密钥格式，不能保证识别所有秘密。不要写入凭据、私人对话或未获授权的数据。读取的内容可能送到所用模型的服务商。请把其他 Agent 的记录视为待核实的输入。
- 卸载时移除对应配置中的 contextdock 项和可选的标记规则。关闭相关客户端和面板后再备份或清理 info 显示的项目数据库。卸载 Python 包不会删除数据库。

## 开发与验证

项目采用 [Apache-2.0 许可证](LICENSE)。构建独立安装包时请保留随包附带的依赖许可。

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run python examples/check_codex.py
uv build
```

最后一个 Python 示例需要 Git 和支持 app-server 协议的 Codex CLI。它在临时 HOME 中通过真实 Codex 客户端核对工具、双向读写和资源读取，不执行模型推理。核心测试使用独立 MCP 进程和临时数据库。
