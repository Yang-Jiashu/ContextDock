# 从一条建议准备下一步

[English](stream-actions.md) · [返回项目](../README.zh-CN.md)

比如周五要做产品演示，记录中却一直缺少验收结果。打开建议，查看引用的原记录。确认值得跟进后，可以一次授权小渡写好核对简报、日历文件和邮件草稿，在 ContextDock 中建立有提醒时间的待办。邮件由你检查并发送，日历文件需要你导入日历应用。

## 选一种动作

| 命令参数 | 完成后得到什么 | 时间 |
| --- | --- | --- |
| `brief` | UTF-8 纯文本简报，包含标题、判断依据和建议 | 无 |
| `calendar` | 含同一份说明的 30 分钟日历事件 `.ics` | 必填，表示开始时间 |
| `mail` | 纯文本 `.eml` 草稿，无收件人，带未发送标记 | 无 |
| `todo` | 标题与建议标题一致的个人待办 | 可选，表示提醒时间 |
| `prepare` | 按简报、日历、草稿、待办的顺序分别生成并核对 | 必填，事件开始时提醒 |

时间需要带 UTC 偏移或 `Z`。确认后从下一次轮询开始执行。即使约定下周开会，也会提前准备文件。

## 先看内容，再授权

在独立个人空间里接入来源后，运行下面的命令。将 `KEY` 换成 `list` 返回的建议标识，日期换成实际核对时间。保持两次使用的语言和参数一致。

```sh
contextdock --lang zh stream list
contextdock --lang zh stream show KEY
contextdock --lang zh stream plan KEY prepare --due-at 2032-03-12T14:00+08:00
```

核对 `content` 正文、`evidence` 引用编号、`steps` 步骤、`outputs` 文件和 `due_at` 时间。预览本身不会创建计划或文件。确定要执行时，在十分钟内把本次预览的 `digest` 值替换到下行的 `DIGEST`。

```sh
contextdock --lang zh stream plan KEY prepare --due-at 2032-03-12T14:00+08:00 --confirm DIGEST
contextdock stream plans
```

同一份确认重试会返回原计划。重新预览并确认会授权一份新计划。批准时小渡重新读取来源。若依据或操作改变，需要重新预览。

在电脑上运行 `contextdock stream run --interval 10`，每十秒检查一次。按 Ctrl+C 停下，重新运行可继续。手动检查可执行 `contextdock stream run --once`，每次为最多八个计划各推进一步，无重试时 `prepare` 需要四次。电脑关机或没有轮询进程时不会推进。

## 如何确认结果

- `contextdock stream plans` 显示 `status` 状态、`completed` 已核对步数、`events` 时间线、已生成文件的 SHA-256 和待办编号。`done` 表示这些本地操作已核对。仍需自己确认是否完成了真实世界的验收、发信或参会。
- 在个人目录下的 `outbox` 找文件，默认路径为 `~/.contextdock/personal/outbox`。使用 `--home` 或 `CONTEXTDOCK_HOME` 时，以对应目录下的 `personal/outbox` 为准。请等计划完成再编辑文件。
- `retry` 表示读写暂时失败。每步最多尝试三次，间隔至少 5 秒、10 秒，在下一次符合条件的轮询重试。进程若在文件落地后中断，恢复时会校验内容，相同文件可直接复用。
- 继续下一步前后都会复核之前的文件。遇到文件被替换、编辑、删除或相同路径已有不同内容时，计划会以 `failed` 停止，不覆盖文件。来源断开、建议被关闭或证据变更导致原建议失效时，计划会以 `stale` 停止。
- 运行 `contextdock stream cancel 1` 停止后续步骤，或 `contextdock stream forget 1` 停止并删除计划详情，只保留用于防止重复执行的编号和确认摘要。将 1 换成实际计划编号。断开来源不会删除已批准的计划内容。取消或删除计划不会移除先前已生成的文件和待办，若不再需要请分别删除。

## 权限与隐私

计划、文件和引用内容在本机明文保存。共享项目和加密空间不能授权这些导出。计划与授权不会随个人备份迁移。产生的普通待办遵循个人备份规则。不要分享预览、执行记录或文件，除非你已检查其中的私人内容。

仅允许已定义的本地动作。建议里的文字不能指定路径、收件人、外部程序或脚本。接入来源、同意一条推断、转为记忆都不会自动授权计划。打开 `stream configure --mobile on` 会让所有具备编辑权限的配对个人会话看到证据并可授权本地动作。

## 实现与复核

执行顺序借鉴了 LongHorizonOS 的[文件证据校验](https://github.com/Yang-Jiashu/LongHorizonOS/blob/38e5e3a512f5a9f8b7bf562c11ec2c16403f58ed/src/lhos/verification/file_verifier.py)与[中断恢复](https://github.com/Yang-Jiashu/LongHorizonOS/blob/38e5e3a512f5a9f8b7bf562c11ec2c16403f58ed/src/lhos/runtime/recovery.py)。小渡在个人数据库中保存步骤和证据，无需另行启动 LongHorizonOS。可查看[实际实现](../src/contextdock/stream_actions.py)和[回归用例](../tests/test_stream_actions.py)。
