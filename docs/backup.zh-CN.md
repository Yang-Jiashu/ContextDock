# 换电脑时迁移个人助理

[English](backup.md) · [桌面控制窗口](desktop.zh-CN.md) · [个人助理](personal.zh-CN.md)

ContextDock **v3.2.0** 支持在 Windows、macOS 和 Linux 之间迁移普通个人空间和加密空间。v1.4.1 只支持明文备份和恢复。ContextDock 不会上传这些文件。请妥善保管，只恢复自己信任的文件。

**升级到 3.2.0 前**，请停用旧客户端，用当前版本单独备份，保留这份副本以便回退。个人备份包含记忆的历史版本、关系和导入来源。若已保存[持续关注](attention.zh-CN.md)，请在两台电脑上都使用 v3.2.0，以便保留关注设置和关联记录。项目记录和 DocThinker 源库需分别备份。请勿用 1.x 客户端打开升级后的空间，旧客户端无法识别新版的失效规则。
项目笔记、任务和共享记忆请按[项目加密迁移](project-backup.zh-CN.md)单独处理。使用过 `contextdock --project DIR personal` 时，还需单独[备份项目里的私人助理](attached-backup.zh-CN.md)。

**本机来源连接不会随备份迁移。** [主动关注](stream-mind.zh-CN.md)的本地路径、临时证据、反馈、推断和执行计划只在原设备保存。在新电脑上重新选择并授权来源。已经明确保存的私人记忆或待办会按普通记录迁移。

**3.2 新增**　个人备份可保留[秘书](secretary.md)的意图版本、选择依据、复核历史和本地待办。恢复后检查下次复核时间。邮箱和日历仍需重新连接，手机仍需配对。

## 先确认要迁移哪个空间

| 数据来源 | 创建备份 | 在新电脑上恢复 |
| --- | --- | --- |
| [加密空间](vault.zh-CN.md) | `contextdock backup --vault ./personal.cdvault` | `contextdock restore --vault ./personal.cdvault` |
| 普通个人空间，导出时加密 | `contextdock backup --encrypt ./personal.cdenc` | `contextdock restore --encrypt ./personal.cdenc` |
| 旧版明文备份 | 请妥善保管现有文件 | `contextdock restore ./personal.contextdock` |

使用桌面窗口时，先选定空间，再到「检查环境」里选择「备份加密空间」或「加密备份」。恢复仍需使用命令行。

- **加密空间**沿用原口令，未解锁时也可以复制密文。请先向全新目录试恢复，验证副本。启动时勾选「加密空间」或运行 `contextdock personal --vault`。参见[加密空间迁移与限制](vault.zh-CN.md)。
- **普通个人空间**在电脑上以明文保存。使用 `--encrypt` 可以为导出文件单独设置备份口令，下文介绍这种方式。运行 `contextdock backup` 时如果省略两个保护选项，会生成可以直接读取的 SQLite 文件。

**想把普通空间升级为加密空间？** 先停止原服务，在存有资料的电脑上运行一次 `contextdock personal --create-vault --import-existing`。程序会把资料复制进新建的加密空间，原明文文件仍会保留。两个空间此后各自独立。迁移加密空间时请用 `--vault`。如果两种空间同时存在，桌面窗口默认勾选「加密空间」，不带选项的 `contextdock personal` 会打开普通个人空间。

## 在原电脑上备份

1. 等重要任务完成。正式换机时建议先停止服务，以免漏掉备份后的改动。服务运行时也可以生成同一时刻的一致快照。
2. 在私密的本地目录中打开终端，避开共享仓库和自动同步的云盘，使用一个新文件名。

   ```sh
   contextdock backup --encrypt ./personal.cdenc
   ```

3. 按提示输入并确认独立的备份口令，至少 12 个字符。请将口令单独保存在密码管理器里，避免写入命令行历史。**口令丢失后无法找回。**
4. 核对返回的文件路径和记录数，把这一个文件安全地复制到新电脑。确认恢复成功前请保留原始数据。

默认数据目录为 `~/.contextdock`。命令会读取已设置的 `CONTEXTDOCK_HOME`，也可以在子命令前用 `--home` 指定优先使用的目录。本页的独立个人空间备份不含项目数据。针对个人资料的备份和恢复命令仅在使用 `--attached` 时接受 `--project`。

## 在新电脑上恢复

安装相同版本的 ContextDock，**首次启动个人助理前**先恢复数据。在备份文件所在的目录运行第一条命令，按提示输入备份时的口令。确认恢复成功后再启动桌面窗口，取消勾选「加密空间」即可打开刚恢复的普通个人空间。

```sh
contextdock restore --encrypt ./personal.cdenc
contextdock desktop
```

如果之前已经启动过助理，请改用全新的本地目录。以后启动这个独立空间时也要指向同一目录。

```sh
contextdock --home ./my-new-space restore --encrypt ./personal.cdenc
contextdock --home ./my-new-space desktop
```

恢复**旧版未加密备份**时省略 `--encrypt` 并使用原文件名，例如 `contextdock restore ./personal.contextdock`。口令输错或加密文件被篡改时，恢复会在写入正式数据库前停止。已有个人数据库不会被合并或覆盖。

## `--encrypt` 的保护范围

- 导出的文件使用 AES-256-GCM 加密并验证完整性，每次备份都生成新的随机盐和随机数。口令通过本机 scrypt 派生密钥（N = 131072，r = 8，p = 1），需要约 128 MiB 内存。快照大小须低于 64 GiB。
- 本机运行中的数据库、本机临时工作副本和以前生成的明文备份仍未由 ContextDock 加密。建议开启系统全盘加密，妥善保护数据目录。文件名、文件大小和终端中的记录数仍然可见。
- 两条迁移命令都需要足够的临时空间，且目标磁盘要支持硬链接。若移动存储设备不支持硬链接，请先在电脑内置磁盘上生成备份文件再复制。

## 恢复后要检查什么

核对记忆、目标、待办、对话历史和已完成的答复。进行中的任务会解除认领，未完成的对话会显示已过期，需要重新确认后才能执行。原电脑可能已完成此前的工作，请先核对结果，避免重复发送。

模型安装、登录状态、执行器凭据、定时派发授权、设备配对和通知订阅都不会迁移。请重新连接模型、逐台配对、开启通知并发送测试消息。需要继续的定时派发请重新核对并创建。
