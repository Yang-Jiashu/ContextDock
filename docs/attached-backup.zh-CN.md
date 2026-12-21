# 迁移项目里的私人助理

[English](attached-backup.md) · [项目迁移](project-backup.zh-CN.md) · [独立个人空间](backup.zh-CN.md)

如果你用 `contextdock --project DIR personal` 启动助理，保存的私人记忆、待办、目标和[持续关注](attention.zh-CN.md)就归这个项目里的助理管理。换机时需要为同一项目生成**两个独立的加密文件**。只有私人备份包含助理的私有数据表。此前已经发送到共享任务或交接记录中的内容仍保留在共享日志里。

迁移持续关注时，两台电脑请都使用 v2.4.0。先确认 `contextdock backup --help` 列出了 `--attached`。原版 2.2.0 下载包没有这个选项。更新后仍可恢复旧版共享项目备份。若要一起迁移私人资料，请更新后重新生成两份备份。

## 在原电脑上

先完成或暂停工作，停止所有可能写入数据的客户端和 Agent。打开项目目录以外的私密文件夹，将示例中的 `./old-checkout` 换成项目路径。若使用自定义数据目录，请在这台电脑的各条命令中保持相同的 `--home DIR` 参数，放在子命令之前。

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
contextdock --project ./old-checkout backup --attached ./private.cdenc
```

按隐藏输入提示为两个文件分别设置口令，每个至少 12 个字符，建议存进密码管理器。遗失后无法找回。私人备份和口令请自己保管。安全传输两个文件，确认迁移成功前保留原始数据。项目源文件需另行迁移。

## 在新电脑上

选择没有 ContextDock 历史记录的项目目录，先恢复共享日志。在两份备份都恢复并核对完成前，保持其他客户端和 Agent 停止运行。

```sh
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
contextdock --project ./new-checkout restore --attached ./private.cdenc --dry-run
contextdock --project ./new-checkout restore --attached ./private.cdenc
contextdock --project ./new-checkout personal --open
```

请核对私人备份与恢复报告里的记忆数 `memories`、待办数 `todos`、目标数 `goals` 和对话轮数 `turns`。预览在临时副本上验证，只显示记录数和文件信息，不会打印正文。启动助理后再检查一条熟悉的记忆和一个目标。执行器和设备需要重新连接与配对。

## 恢复中止时如何处理

- **找不到匹配项目。** 两个文件须来自原电脑上的同一份项目日志，备份时共享记录须一致。仅项目同名无法通过校验。如果两次备份之间发生过写入，请停止写入后重新生成两份备份。
- **已有私人资料，或恢复共享日志后又有变动。** 私人恢复不会合并或覆盖已有资料。请换全新的项目目录，或在两次恢复中指定同一个全新的 `--home DIR`。共享项目恢复时自动重开的中断任务可正常识别。执行器、待派发请求、工具授权和设备凭据不会迁移。
- **口令或文件不匹配。** `--attached` 需要对应的私人备份。独立个人空间备份、加密空间副本和共享项目备份都不能替代它。每个备份文件通过 scrypt 派生密钥，使用 AES-256-GCM 加密并验证完整性。

`--attached` 始终加密备份文件。本机项目数据库和临时工作文件仍可由本机用户读取，建议开启全盘加密。若需要自动化，可在每条备份或恢复命令后加 `--passphrase-stdin`，用安全管道提供单行 UTF-8 口令。请勿把口令直接写进命令参数、日志或终端历史。
