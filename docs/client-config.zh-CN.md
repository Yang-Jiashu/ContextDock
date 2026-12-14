# 多台电脑共用一份 MCP 配置

[English](client-config.md) · [支持的客户端](projects.zh-CN.md#接入实际项目)

## 使用可移植配置

每台电脑都需要安装 ContextDock。确认客户端能通过 `PATH` 找到可信的 `contextdock` 命令，并从项目根目录启动客户端。在项目根目录运行以下命令，按需替换客户端名称。

```sh
contextdock init codex claude cursor --dry-run
contextdock init codex claude cursor
contextdock doctor
```

新配置默认运行 `contextdock --project . --agent NAME serve`，其中 `.` 指服务启动时的工作目录。要查看其他客户端可用的 stdio 配置片段，运行 `contextdock --agent reviewer config` 即可，无需写入文件。新生成的配置默认省略本机绝对路径。`doctor` 和 `init` 的终端诊断仍含本机路径，分享日志前请先检查。

- **默认数据目录。** 每台电脑各自保存项目记录。要带走已有数据，请按[项目换机指南](project-backup.zh-CN.md)迁移。
- **项目内的数据目录。** 在项目根目录运行 `contextdock --home ./journal init codex`，配置里会写入相对路径 `--home ./journal`。其他命令也请使用同一数据目录。对于多人共享或云同步的文件夹，建议将数据保存在项目目录以外的私密位置。
- **项目外的自定义数据目录。** 初始化时若用 `--home` 或 `CONTEXTDOCK_HOME` 指定了外部数据目录，可移植配置会加上 `serve --require-home-env`。请在每台电脑的**客户端进程环境**中把 `CONTEXTDOCK_HOME` 设为这台电脑实际使用的数据目录绝对路径。变量缺失或为相对路径时，服务会拒绝启动。若有多个数据目录，请逐一核对。

查看 `init` 返回的 `launch_modes` 和 `notices`。重启客户端，调用 `context_get` 检查一条已知记录。`doctor` 只检查本地状态，不会执行客户端命令。

## 客户端工作目录或 PATH 不同

如果客户端不能从项目根目录启动，无法继承环境变量，或独立程序文件名里带有系统和架构名称，可以显式使用本机固定路径。使用独立程序时，将下面的 `contextdock` 换成实际可执行文件名。

```sh
contextdock init codex --absolute-paths --dry-run
contextdock init codex --absolute-paths
contextdock --agent reviewer config --absolute-paths
```

这类配置含本机可执行程序、项目和可选数据目录的绝对路径，请勿公开提交。项目移动后需更新固定路径。与旧版匹配的已有配置会保留。要切换模式，先备份设置，再仅删除原有 `contextdock` 服务项，重新预览初始化。恢复自定义选项前请核对内容。

## 避免把本地数据提交到 Git

`init` 会将 `.gitignore` 纳入变更预览。正式执行时会补齐 `/.contextdock-id` 和 `/.contextdock/` 两项规则。若项目内另设了数据目录，还会按该位置添加项目日志、登记表、SQLite 辅助文件和个人空间文件的忽略规则。其他数据库和客户端配置文件仍可由 Git 跟踪。

忽略规则无法移除已经被 Git 跟踪的文件，也无法覆盖任意名称的导出文件。备份和明文交接文件请放在仓库外。提交前先运行 `git status --short` 核对。
