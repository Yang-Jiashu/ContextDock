# 持续关注 1.0 · 让小渡替你记住还在等的结果

[English](attention.md) · [个人助理](personal.zh-CN.md) · [手机连接](phone-check.zh-CN.md)

**[ContextDock v3.0.0](../README.zh-CN.md#下载)** 包含持续关注 1.0.0。在个人助理网页新建和管理关注。使用原生客户端时，请将电脑和手机应用都升级到 v3.0.0，选择「手机可操作」后配对。

「持续关注」用于你指定结果和核对时间的事项。如果想从记录中发现意料之外的变化，例如经常收到的进展突然中断，请看[洞察](stream-mind.zh-CN.md)。

周五要拍手机演示，周三的测试报告写着「模拟推送通过」。后来验收标准改成了「关掉 Wi-Fi，在 iPhone 锁屏时通过手机流量收到通知」。小渡会标出旧答复依赖的资料已变化。到了开拍前，如果你已经勾选实拍完成，它就保持安静。

## 用一分钟重放这次变化

在[快速启动包](../packaging/quickstart/README.md)主菜单选 **8 持续关注体验** 可直接进入交互演示。也可以在源码根目录用 Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/) 依次体验终端版和交互版。

```sh
uv sync --locked
uv run python examples/attention_demo.py
uv run python examples/attention_demo.py --serve
```

前一次在终端走完整个流程。加上 `--serve` 会另建临时个人空间，打开仅限本机的真实网页，停在需要复核的那一步。[演示脚本](../examples/attention_demo.py)使用虚构记录和预设回复，无需模型、账号或手机。它会实际预览、确认导入两版 DocThinker 记录，执行一次本地交接，再核对旧回复是否已从当前依据中撤下。

1. 在「今天」点开提醒，展开「判断依据」。核对目标步骤、DocThinker 的 v2 决定和关联的拍摄偏好。原答复仍可在历史对话中查阅。
2. 到「目标」勾选实拍步骤，再回到「今天」。提醒消失。重新打开这一步，仍需核对时卡片会再次出现。
3. 按 Ctrl+C 停止服务。演示空间随正常退出清理。请勿在演示中填写个人信息，也不要转发一次性链接。

下文假定已在当前环境中安装此版 `contextdock`。若使用 uv，可在仓库中给命令加上 `uv run` 前缀。

## 给自己设一条关注

运行 `contextdock --lang zh personal --open`，从「今天」或「目标」进入「持续关注」。点「新建关注」，填写在意的事、期待的结果和核对时间。可选一个未完成的目标步骤和一条有效记忆。确认后，小渡跟踪这一步和记忆的指定版本。

也可以点「从记录中找」。小渡在本地比对近期目标步骤、有效记忆和已完成对话中你提过的词，最多给出三个建议。点「用这条起草」后仍可修改。只有确认保存才会开始关注。匹配词只能帮助找线索，不能证明事情已发生，也不代表小渡读过你的邮箱或日历。

| 核对时看到的情况 | 小渡的处理 |
| --- | --- |
| 未见完成确认 | 提醒你核实。线下已办妥可点「已处理」 |
| 关联步骤已有 Agent 回复 | 等你判断是否达标，保留未勾选状态 |
| 关联记忆改版，或旧回复依赖的资料已失效 | 提示重新核对。编辑时确认新的记忆版本 |
| 关联资料已删除、过期或不可用 | 暂停提示，待你重选依据或恢复资料 |
| 目标步骤已完成，或关注已暂停、处理、忽略 | 不提示 |

「今天」只显示最早到期且需要你确认的一项，完整列表在「持续关注」。**已处理只结束关注，不会替你完成目标。** 点「一小时后」可推迟核对。「不再关注」会收起该项。删除关注会保留原目标和记忆。

在详情点「起草提问」，默认只用目标和预期起草。需要引用记忆或关联步骤时在「判断依据」中勾选。核对最终预览和目标助手后再发送。查找线索、核对和起草都不会调用模型。

## 在终端查看与修改

把示例时间换成自己的时间，保留 UTC 偏移或 `Z`。后续命令使用实际返回的关注 `id` 和最新 `revision`。下面示例假设新记录编号为 1。

```sh
contextdock attention suggest "手机通知"
contextdock attention create "拍摄开场" --expect "收到锁屏通知的实拍录像" --at 2030-09-06T09:00+08:00 --request-id video-1
contextdock --local-time attention list
contextdock attention show 1
contextdock attention snooze 1 --revision 1 --until 2030-09-06T10:00+08:00
contextdock attention resolve 1 --revision 2
```

- `create` 可加 `--step GOAL_ID ITEM_ID` 和 `--memory ID REVISION`。使用目标步骤的待办 ID 和个人记忆版本。可从 `suggest` 的建议中核对这些编号。
- `update ID --revision REV --intent ... --expect ... --at ...` 会重新启用关注并完整替换内容。要保留关联，请再次传入对应选项。其他操作有 `pause`、`resume`、`dismiss` 和 `delete`，都需要 ID 和 `--revision`。
- 发生冲突时先重新 `show`。使用 `contextdock --envelope attention ...` 可读取错误中的 `current_revision`。`contextdock watch` 仍用于记录 Git 变化。

## 从已有项目带入证据

### DocThinker · 跟踪一条记忆的版本

按 [DocThinker 导入指南](docthinker.zh-CN.md) 准备研究记忆导出页，替换会话 ID 和预览返回的顶层 `digest`。

```sh
contextdock docthinker preview memories.json --scope research --session "#00001"
contextdock docthinker import memories.json --scope research --session "#00001" --confirm PREVIEW_DIGEST
```

确认后到「记忆」核对内容，再在「持续关注」中选中它。「判断依据」可以追溯来源 ID、范围和源版本。重新导入同一来源的新版内容后，旧的本地记忆版本和依赖它的答复可能不再适用。**这是单向导入**，外部记录的修改或撤回需要再次核对。

### WorkplaceThinker 和 LongHorizonOS · 从快照选一件事

只使用你有权处理的本地 UTF-8 JSON 文件，每份不超过 2 MiB。两个工具分别使用各自的导出格式，ContextDock 无需启动它们。

- 在 [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker) 中将 `WorkplaceInsightHarness.analyze_information` 的完整结果保存为 `case.json`，需包含 `harness`、`work_graph` 和 `evidence`。小渡从直接引用低敏感度原文的工作事项中提出核实问题，同一证据只提一次。人物画像和推测不会作为事实导入。[分析结果示例](../tests/test_attention_workplace.py)
- 在 [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS) 中将 0.1 格式的 `lhos status --json` 或 `lhos graph --json` 输出保存为 `status.json`。小渡优先核对过期或无效的上游任务，也可跟进已就绪但未验证的任务。跳过正在执行、已验证或仍受阻的任务，不会读取产物或重启任务。[状态示例](../tests/test_attention_horizon.py)

先预览所需的文件。预览不会保存关注和记忆。

```sh
contextdock attention intake workplace case.json --at 2030-09-06T09:00+08:00
contextdock attention intake horizon status.json --at 2030-09-06T09:00+08:00
```

查看 `target`，逐项核对 `source_id`、`expectation`、`memory_note` 和 `omitted_references`。若有省略，先回原工具查清上下文。选定一项，复制**该项**的 `digest` 替换下方占位符。只运行要保存的那条。

```sh
contextdock attention intake workplace case.json --at 2030-09-06T09:00+08:00 --confirm WORKPLACE_ITEM_DIGEST
contextdock attention intake horizon status.json --at 2030-09-06T09:00+08:00 --confirm HORIZON_ITEM_DIGEST
```

可用 `--id SOURCE_ID` 缩小预览范围。确认会同时保存一条关注和它引用的私人快照记忆。文件内容、目标空间或时间改变后需重新预览。重复相同确认不会新建副本。没有候选时检查导出格式和事项状态。这些快照不会自动同步，后续请手动确认、更新或结束关注。

## 手机、隐私和备份

- **手机网页**。在电脑运行 `contextdock --lang zh personal --remote`，按[私网配置指南](phone-check.zh-CN.md)配对。iPhone 从 Safari 添加到主屏幕后从图标启动，Android 可用 Chrome。提前在设置中开启通知，保持电脑在线。推送只显示通用提示，不含原文。相近时间的多项提醒会合并，离线期间错过的通知不会在重启后补发。重新配对后请检查通知设置。
- **原生客户端**。[iPhone](../mobile/ios/README.md) 和 [Android](../mobile/android/README.md) 在前台可核对优先事项、标为已处理或推迟一小时。完整依据和管理功能请用网页。此版本的原生应用不发送持续关注锁屏推送。只读配对无法访问关注。
- **数据边界**。普通个人空间在本机明文保存。命令行历史、预览、导出文件及能编辑的配对设备可能显示私人信息。使用[加密空间](vault.zh-CN.md)时，命令写成 `contextdock attention --vault list` 等形式。在项目前置 `--project DIR` 会选择附属于该项目的私人空间，不能与 `--vault` 同用。关注不进入项目日志，但在项目中明确发送的提问会共享。
- **换机前**。使用[个人备份](backup.zh-CN.md)或[项目附属私人备份](attached-backup.zh-CN.md)，在支持持续关注的版本中恢复。删除关注不会删除导入的私人记忆、原始文件、既有消息或备份。
