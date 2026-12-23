# 个人秘书 · Recurring commitments

每月复核一笔 48 万元的年约。最初要比较报价，后来改成先核验退出条款，最终决定解约。即使换电脑、休假或中途改变主意，下一次跟进也应该记得上次的决定，以及「不自动签约，不付款」这条边界。

## 用一个隔离案例验证

在已安装 ContextDock 的代码仓库里运行以下命令。

```sh
python examples/secretary_year.py
```

脚本把时钟推进到不同日期，使用两个临时个人工作区、实际 SQLite 事务和备份恢复。它检查从 2024 年到 2028 年的 9 次复核、8 版意图、7 次个人选择，最后检查到 2035 年也不会重启已结束的事项。记录中的偏好与业务情节是合成的。这里验证的是调度、记忆和本地待办，脚本不会接入真实邮箱、锁屏设备或支付系统。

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

删除最新指令后，之前的明确选择可能重新生效。省略来源会删除这个主题下全部个人选择，保留已经形成的复核历史。来自已授权信息流的反馈仍按该来源管理。

## 运行与迁移

独立个人服务启用轮询时自动检查。也可运行 `contextdock secretary run --interval 30` 持续检查，或用 `contextdock secretary tick` 检查一次。电脑关机或进程退出期间没有实时检查。恢复后每个到期事项只补一份简报，`skipped` 记录额外错过的次数。每轮最多处理 50 项。待办的锁屏投递另需个人服务在线、设备配对和通知授权。单独运行命令行检查不会代为投递。

`--every` 接受 `hour`、`day`、`week`、`month`、`year`。`--zone` 接受 IANA 地区、UTC 或固定偏移，例如 `+08:00`。月末以首次日期为锚点，1 月 31 日顺延到 2 月最后一天后，3 月恢复 31 日。闰日也会在闰年恢复。夏令时跳过的时间向后移动一个时差，重复的当地时间只取第一次。

仅支持独立、未启用运行时加密库的个人空间。在电脑上显式启用 `stream configure --mobile on` 后，获准编辑个人空间的配对设备可以只读查看秘书内容。管理、修订、确认和选择都留在电脑端。关闭开关可撤销查看权限。

个人 `backup` 与 `restore` 携带意图、历史、选择、已生成待办和下次检查时间。建议使用 `backup --encrypt`。设备授权、实时来源、临时反馈和外部执行许可不会随迁。转移后只在一台电脑运行，以免两个独立副本重复提醒。
