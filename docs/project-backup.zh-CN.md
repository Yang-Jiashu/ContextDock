# 把整个项目迁移到另一台电脑

[English](project-backup.md)

换电脑后想接着原来的任务编号、笔记和决策版本继续工作，用 **project backup**。它保存某一刻的完整项目记录。迁移后两台电脑各自写入的变化不会自动同步。

- 合并记录到已有项目，请参阅[明文交接指南](transfer.zh-CN.md)。`export --notes-only` 仅导出日志，`export --full` 还包含所有项目记忆的历史正文。
- 默认个人空间按[个人空间备份指南](backup.zh-CN.md)迁移。通过 `contextdock --project DIR personal` 打开的项目内私人数据请在恢复工作前[单独加密迁移](attached-backup.zh-CN.md)。
- **版本兼容性**。ContextDock 2.4.0 可以恢复旧项目备份。新版写出的项目备份采用新格式以核对配套的私人文件。请先升级接收端，原 2.2.0 下载包无法读取新格式。
- 源代码和工作文件需要另行复制或克隆。Git 仓库里没有 ContextDock 的项目日志。

## 在旧电脑上备份

在两台电脑上安装相同的新版 ContextDock。先暂停正在写入的客户端和工作进程，核对还在执行的外部操作。在仓库外的本机私人目录运行以下命令，把示例路径换成自己的项目目录。

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
```

在终端隐藏输入提示下，设置并确认一个至少 12 个字符的独立口令。把它单独存进密码管理器。**口令丢失后无法找回。** 备份不会覆盖同名文件。先保存到支持硬链接的本地磁盘，例如 NTFS、APFS 或 ext4，再通过安全渠道传输生成的文件。核对完新电脑的数据前，请保留旧电脑上的原始记录。

## 在新电脑上恢复

准备好项目文件夹，确保它在 ContextDock 中对应**全新的项目日志**。先预演恢复，再接入客户端和工作进程。

```sh
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
contextdock --project ./new-checkout info
contextdock --project ./new-checkout memory list
contextdock --project ./new-checkout task list
```

两次恢复都要输入口令。预演会验证备份并完整执行恢复检查，随后回滚。把 `notes`、`tasks`、`memories` 和 `revisions` 与旧电脑备份时的统计核对。目标已有记录时，请选择全新项目，或通过 `--home` 指定新的数据目录。后续命令和客户端也要使用同一数据目录。

用 `contextdock --project ./new-checkout memory history 1` 核对一条熟悉的决策，把 1 换成实际编号。即使文件夹改了名，系统仍会保留原来的项目来源用于去重。最后，更新 MCP 客户端里的项目路径并重启客户端。

## 迁移范围

- 备份包含**共享日志里的全部文字**，包括曾经从个人记忆发送到项目的内容、任务总结、相对文件路径、已归档或过期的记忆及历史版本、来源关联、原始编号、导入来源和重试标识。遗忘后仅保留防止重试复活的标记，但更早的备份里仍可能有原文。
- 待领取和已完成的任务保留各自的版本及日志修订号。迁移时仍在执行的任务会回到待领取状态，每条增加一条阻塞提醒，任务版本加一。`reopened` 表示这类任务数。再次领取前，先核对旧电脑上实际完成的工作，避免重复执行。
- 私人记忆表、工作进程凭证、手机配对、待执行派发、活动租约和工具配置均留在原机。恢复不会自动启动任务。
- 备份使用 scrypt 和 AES-256-GCM，项目专用文件头也受完整性保护。口令错误、文件损坏或数据不兼容时，恢复会停止。只恢复可信来源的文件。临时明文文件放在私有目录，正常完成或报错后清理。项目数据库在本机仍是明文，建议两台电脑都启用磁盘加密。

## 在自动化中使用

默认要求支持隐藏输入的交互终端。没有终端时会立即报错，避免等待输入。自动化可用 `project backup FILE --passphrase-stdin` 或 `project restore FILE --passphrase-stdin --dry-run`，从受保护的管道传入一行 UTF-8 口令。最少 12 个字符，最多 4096 字节。此模式只读一次，不再二次确认。不要把口令放进命令行参数、任务日志或版本库。请先验证能否恢复。
