# 在两台电脑之间合并项目记录

[English](transfer.md) · [项目协作](projects.zh-CN.md) · [项目记忆](project-memory.zh-CN.md)

目标项目已有数据时，可以用经过核对的 JSON 快照合并共享记录。如果要在空项目里恢复整份项目日志和任务，请用加密的 `project backup` 与 `project restore`。代码文件需单独复制或克隆。

## 在原电脑导出

进入项目目录，选择仓库外的私密目录和一个新文件名。目标文件系统需要支持硬链接。

```sh
contextdock export ../handoff.json --dry-run
contextdock export ../handoff.json
```

**文件是明文，分享前请逐项核对。** 从 2.1 开始，有共享项目记忆时默认导出 `contextdock.project.v2`，包含日志笔记和每条项目记忆的**全部历史版本**，包括已替换的旧正文、已归档和已过期的内容，以及创建者、编辑者、时间、有效期和来源笔记关联。预览会列出笔记数 `notes`、记忆数 `memories`、版本数 `revisions` 和 SHA-256 摘要。若其他 Agent 仍在写入，请核对最终摘要是否与预览一致。

- 只想分享笔记或接收端仍为 2.0 时，两条导出命令都加 `--notes-only`。这会生成 `contextdock.notes.v1`，无项目记忆时也默认采用该格式。笔记中仍可能包含此前分享的对话摘录、附加文字、项目相对路径或记忆编号。
- 私人空间、个人记忆表、请求去重键、代码文件留在本机。任务事件作为历史笔记转移。导入不会领取任务、启动 Agent 或执行指令。
- 若 `blocked` 为真，先检查 `issues` 和 `flagged`。凭据、本机路径和文件引用检查可能漏报。确认可以舍弃被标记的内容时，在预览和正式导出时都加 `--skip-unsafe`。任一版本或其来源笔记被标记，就会跳过该记忆的整条历史，请核对 `memories_skipped`。
- 每个文件上限为 10 MiB、10,000 条笔记和累计 10,000 个记忆版本。已有文件不会被覆盖。

## 在新电脑导入

私下传输已核对的文件。进入目标项目，先执行预览，通过可信渠道与发送端核对 `sha256`。把下方的 `DIGEST` 换成实际的 64 位摘要。

```sh
contextdock import ../handoff.json --dry-run
contextdock import ../handoff.json --confirm DIGEST
contextdock memory list
```

可选的 `--confirm` 会在导入时再次校验文件的全部字节。摘要本身无法证明作者身份。向 Agent 提供导入内容前，请先核实其中的信息和指令。

- `imported` 和 `skipped` 分别表示新增和跳过的笔记数。v2 还会报告新增记忆数 `memories_imported`、更新记忆数 `memories_updated`、新增版本数 `revisions_imported` 和跳过的记忆数 `memories_skipped`。本机编号可能不同，来源笔记关联会自动调整。
- 重复导入同一文件会跳过已有内容。两端历史一致时只追加新版，旧快照不会回滚本机新版本。独立发布的两条记忆即使正文相同也保留两份。
- 若 `blocked` 为真，请查看 `conflict_details`。两端分别改写了同一版本（`diverged`）或本机已遗忘该记忆（`forgotten`）时，整批导入会被拒绝，包括新增笔记。保留两份记录，私下对比，必要时另行发布核对后的决策。只需合并日志时可重新导出只含笔记的快照。
- 快照记录导出时的状态。在一台电脑遗忘记忆不会清除其他电脑和旧文件里的副本。本地保留已遗忘记忆的标识，防止误导入同一条记忆。请妥善保管和清理旧文件。
