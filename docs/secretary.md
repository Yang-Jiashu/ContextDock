# 个人秘书 · Recurring commitments

每月复核一笔 48 万元的年约。最初要比较报价，后来改成先核验退出条款，最终决定解约。即使换电脑、休假或中途改变主意，下一次跟进也应该记得上次的决定，以及「不自动签约，不付款」这条边界。

## 用一个隔离案例验证

在已安装 ContextDock 的代码仓库里运行以下命令。

```sh
python examples/secretary_year.py
```

脚本把时钟推进到不同日期，使用两个临时个人工作区、实际 SQLite 事务和备份恢复。它检查从 2024 年到 2028 年的 9 次复核、8 版意图、7 次个人选择，最后检查到 2035 年也不会重启已结束的事项。记录中的偏好与业务情节是合成的。这里验证的是调度、记忆和本地待办，脚本不会接入真实邮箱、锁屏设备或支付系统。

## 3.3 · 跨年还记得为什么改变主意

图书馆本打算增加开放天数，后来发现夜班职工最需要的是晚间开放。秘书需要记下理由、保留预算上限，知道哪项工作被搁置、哪个决定已作废。下面的例子使用新的独立个人空间，实际操作时请替换事项编号和版本号。

```sh
contextdock secretary track "图书馆开放计划" --why "优先增加开放天数" --constraint "不超过人员预算" --next "征询夜班职工" --at 2027-01-31T09:00 --zone Asia/Shanghai --every month --policy adaptive
contextdock secretary checkpoint 1 --revision 1 --status waiting --outcome "调查已发出" --evidence "问卷批次 2027-01" --next "跟进未回复的工区"
contextdock secretary checkpoint 1 --revision 2 --status changed --outcome "调查显示夜间需求更强" --why "优先保障晚班职工" --next "申请晚间开放"
contextdock secretary checkpoint 1 --revision 3 --status blocked --outcome "照明尚未验收" --next "联系工程负责人"
contextdock secretary recap 1
contextdock secretary checkpoint 1 --revision 4 --status completed --outcome "照明验收通过，已经按期开放"
```

- **这次办到了哪一步**　`checkpoint` 同时记录结果、变更版本、收回旧提醒和过时的时间安排。提供 `--evidence` 可留下本人填写的依据编号，不会自动验证内容。不要填入密钥或第三方隐私。此字段会随个人备份迁移。
- **要不要继续**　`progress` 表示有进展，`waiting` 等待回应，`blocked` 记录阻塞。以上都需要写明下一步，等待与阻塞会阻止继续自动安排专注时间。只有 `changed` 可同时更新理由，必须填写新的理由和下一步。填写 `completed` 会终止委托，不再生成新复核。
- **现在还有效的决定**　`recap` 从当前有效版本重建 `continuity.current`，保留约束和待办，暂停或结束时 `unresolved` 为空。最近一项有效结果在 `last`，被取代的决定只供对照，见 `previous_decision` 和 `changed_at`。改写理由、范围或下一步后，旧结果不会继续出现在定期简报中。重新改回旧措辞也不会恢复已失效的结果。
- **只在需要时追溯**　`progress` 展示最近五项里程碑，可能包含已作废的结果。较早结果按年份与状态计数，另列待确认复核、距最近更新的天数和不确定因素。等待、受阻、连续一年无更新、偏好证据不足或反转会被分别标出。计时提醒和恢复运行本身不算新进展。`secretary show ID` 可核对意图版本与简报记录。
- **跨来源证据**　`related` 在查看时从当前已授权图谱读取最多三条同主题的语义关联。它不会被写成永久结果，也不能授予执行权限。来源撤销后再次查看，相关引文随之消失。手动写入的结果与证据编号单独保留。
- **长程偏好**　`patterns` 按 UTC 年和不同日期归纳主动记录的选择。同一天重复记录只计一天，同日矛盾不计支持票。某一选择至少有三天支持且占当年记录天数的四分之三，才会列为该年的主要选择。可用 `evidence` 里的来源编号复核。历年对照分为首次、持续、转向、证据不足。年度趋势不改变现行指令，不代表对心理状态的诊断。

旧版 3.2 的个人备份可直接恢复。首次写入会创建里程碑表，新版备份请在同版本或兼容的新版本恢复。备份时会校验结果、版本和当前状态。执行授权仍保留在原设备上。

### English quick reference

Use `secretary checkpoint ID --revision N --status waiting --outcome "Survey sent" --next "Review outstanding replies"` to carry a result into the next review. Use `progress` or `blocked` for progress or an unresolved dependency. Use `changed` with a new `--why` and `--next` to supersede the old decision while keeping its boundaries. A `completed` checkpoint takes only the outcome and optional evidence reference. It retires the schedule.

`secretary recap ID` separates current intent and unresolved work from previous decisions. It includes the last five outcomes, annual counts, dated choice patterns, open review, and live evidence from connected sources. Inferred patterns never authorize actions. Checkpoints survive backup and restore, while live source evidence and execution authority remain device-local.

## 在电脑上配置

打开独立个人空间的「秘书」入口，或在命令行运行以下示例。把首次时间替换成真实的本地时间。示例中的 ID 和版本号以新建空间为例，修改前可用 `show` 核对。

```sh
contextdock secretary track "48 万年约" --why "更看重可退出性" --next "核验退出条款" --constraint "不自动签约，不付款" --topic "合作方续约" --at 2027-01-31T09:00 --zone Asia/Shanghai --every month --policy adaptive --request-id renewal-1
contextdock secretary list
contextdock secretary show 1
contextdock secretary choose "合作方续约" remind --source review-1
contextdock secretary choose "合作方续约" brief --source my-standing-order --explicit
contextdock secretary preference "合作方续约"
contextdock secretary revise 1 --revision 1 --next "确认解约回执"
contextdock secretary pause 1 --revision 2
contextdock secretary resume 1 --revision 3
contextdock secretary finish 1 --revision 4
```

- `track` 建立明确委托。相同 `--request-id` 的重试只产生一条记录。指定 `--goal-id` 可以关联现有个人目标。简报按已确认的步骤顺序选择下一项，统计进度和逾期数。目标已完成、归档或步骤被移除时，秘书改为请你核对，停止生成该目标的提醒。
- `revise` 只修改传入的内容。用 `--unlink-goal` 解除关联。未改变周期或时区时，下一次检查时间保持不变。旧版本提交会返回当前版本号。
- `pause`、`stop`、`finish` 和改写都会关闭旧提醒。`resume` 恢复暂停的事项。`stop` 终止跟进，`finish` 表示已完成。两者都保留历史且不能恢复。
- `secretary ack 1 --revision 1 --review-id 1` 只处理本次提醒。待办完成也不会结束整个意图。用 `show 1 --before N` 按 `next_before` 分页查看早期简报。
- `show` 会即时列出最近一次同步后仍可用的同主题线索，最多 3 条。撤销对应来源后，这些线索会消失。线索原文不写进意图历史，也不能替你发号施令。

## 自动处理的范围

| 策略 | 每次检查时做什么 |
| --- | --- |
| `brief`，默认 | 合并本期进度，生成私人简报，不打扰 |
| `remind` | 为未处理的复核保留一条私人待办，同一事项不会逐期堆积 |
| `adaptive` | 依据同主题的个人选择和近期反馈，在静默整理与提醒间选择 |
| `review` | 保留一项需本人确认的复核和提醒。确认只是标记已看过 |

所有策略都没有发送邮件、改约、执行命令或支付的权限。文字边界会随意图保存供复核，系统不承诺理解任意自然语言并强制执行。秘书的提醒是普通个人待办，拥有个人待办访问权的设备可以看到标题和下一步。标题请勿填写敏感信息。

### 为什么提醒，为什么保持安静

`choose` 记录你给出的选择。同一主题和来源 ID 只能使用一次。最近连续 3 个有选择记录的不同 UTC 日期都选了同一项，才作出推断。一天内的重复操作不能刷高置信度。日期之间允许间隔。最近一天出现矛盾时暂停自动提醒。推断超过 180 天没有新证据也会静默。最近 30 天同主题的最后两次反馈都为推迟、忽略或拒绝时，同样优先静默。

`--explicit` 表示本人明确指定，一直有效到你再次指定或删除。长期选择出现反转时，`possible_change` 会提示复核，不会擅自覆盖明确指令。`years` 显示历年原始选择计数，`confidence` 是近期不同日期的一致度指标。`cues` 仅标注你在理由或约束里写下的关注点。它们不能证明心理状态。自动处理只认 `brief` 和 `remind` 两种选择。

```sh
contextdock secretary forget-preference "合作方续约" --source my-standing-order
contextdock secretary forget-preference "合作方续约"
```

删除当前明确指令后，之前的选择仅供历史回顾，不会重新触发自动提醒。新的选择可重新建立偏好。省略来源会删除这个主题下全部个人选择，保留已经形成的复核历史。来自已授权信息流的反馈仍按该来源管理。

## 运行与迁移

独立个人服务启用轮询时自动检查。也可运行 `contextdock secretary run --interval 30` 持续检查，或用 `contextdock secretary tick` 检查一次。电脑关机或进程退出期间没有实时检查。恢复后每个到期事项只补一份简报，`skipped` 记录额外错过的次数。每轮最多处理 50 项。待办的锁屏投递另需个人服务在线、设备配对和通知授权。单独运行命令行检查不会代为投递。

`--every` 接受 `hour`、`day`、`week`、`month`、`year`。`--zone` 接受 IANA 地区、UTC 或固定偏移，例如 `+08:00`。月末以首次日期为锚点，1 月 31 日顺延到 2 月最后一天后，3 月恢复 31 日。闰日也会在闰年恢复。夏令时跳过的时间向后移动一个时差，重复的当地时间只取第一次。

仅支持独立、未启用运行时加密库的个人空间。在电脑上显式启用 `stream configure --mobile on` 后，获准编辑个人空间的配对设备可以只读查看秘书内容。管理、修订、确认和选择都留在电脑端。关闭开关可撤销查看权限。

个人 `backup` 与 `restore` 携带意图、历史、选择、已生成待办和下次检查时间。建议使用 `backup --encrypt`。设备授权、实时来源、临时反馈和外部执行许可不会随迁。转移后只在一台电脑运行，以免两个独立副本重复提醒。

## 电脑上先看一件事

在「今天 → 秘书」查看置顶原因，或执行以下命令。

```sh
contextdock secretary focus
contextdock secretary recap 1
contextdock secretary show 1
```

`focus` 返回一件事的当前版本、目的、下一步和原因。若为 `null`，本次没有需要置顶的事项。请按实际返回的编号查看详情。普通列表保留全部事项。这个排序不会触发推送、代替本人确认或改变已经授予的排期权限。

1. 先处理尚未过期但需要复核的[排期委托](autonomy.md)。优先级高的先看，再按截止时间排列。
2. 其次处理已到期、明确要求本人决定的复核。
3. 再看[近期关联](semantics.md)的冲突、依赖和变更。只检查最新三条关联，要求观察时间在当前版本生效之后的最近 14 天内，且新记录的事件时间在今天前后 14 天内。只命中同一主题的记录不参与排序。
4. 最后是未处理的普通提醒。相同类别的提醒按原定时间排序。

新消息有时在完整主题前带有项目编号。若只有一个对应的编号，秘书也可以找到原主题的依据。存在不同编号时需在事项中明确编号，避免混淆同名项目。输入有误时，可在电脑图谱里否决关联，或在事项里记录本人的新决定。

On the host, `secretary focus` chooses at most one current item. Open scheduling exceptions take priority, then owner decisions, recent conflicting or changed evidence, dependencies and pending reminders. A null result keeps the desk quiet. This is a read-only ranking. It never grants permission to act.
