# 主动发现 · Quiet discovery

[English](#english) · [命令行 · CLI](#cli)

[![电脑上的主动发现面板，含用户原话、依据与四个反馈选项](readme/quiet-zh.png)](quiet-evaluation.md)

**默认关闭。** 在电脑上用 `contextdock --lang zh personal --open` 打开独立个人空间。前往「今天 → 秘书 → 主动发现 → 开启发现」。如需添加来源，先在「今天 → 洞察 → 信息来源」核对预览，逐项[授权读取](stream-sources.zh-CN.md)。开启发现不会连接新账户，也不会自动添加待办。

### 先看依据，再决定是否委托

以[澄海发布示例](../examples/check_secretary.py)为例。你在两个不同日期问过模拟推送能否用于验收。一个来源写着「允许模拟推送」，另一个来源后来写着「必须真机验收，禁止模拟推送」。

1. 秘书会问「两份记录有出入，哪份仍适用？」展开「查看依据」，对照原文、日期和来源。两条规定可能适用于不同版本，仍需你核实。
2. 选「有用」可以提高类似线索的优先级。选「少看此类」会收起这条线索。「稍后 24 小时」延后一天，「已处理」结束本次提示。可在「关注的主题」里回看，在「近期处理」里核对操作。
3. 需要秘书继续留意澄海时，展开「自动跟进这个主题」，核对主题后选「允许跟进 30 天」。在授权期内，如有值得跟进的变化，秘书最多维护一条无日期的私密待办，提示你核对适用范围。点「撤销授权」会撤回尚未完成的自动待办。

**谁能看到。** 发现记录和控制项仅在本机提供。能查看个人待办的已授权设备也能看到这条待办的主题和下一步。此功能不会主动发消息、开启推送、修改日历或调用外部服务。原有的提醒和「洞察」通知另行设置。

### 为什么有时很安静

- 先处理[长期意图](secretary.md)中需要你决定的事项。主动发现一次最多置顶一条，通常在 24 小时内不再换成另一条。新冲突可以例外。反复提到的主题可能只出现在关注列表。没有看到定期更新，也可能只是导出或同步滞后。
- 90 天内，同主题同类变化的最近两次偏好反馈都选了「少看此类」，且来自不同日期、不同事件，秘书会减少类似提示。新冲突仍可出现。置信分用于辅助判断，不能证明结论正确。
- 开启期间，若同一主题和时区在过去 180 天内最近三个有记录的日期都在上午或都在下午标记专注任务完成，这个时段可优先用于你[另行授权的排期](autonomy.md)。它不会自行取得排期权限。

### 暂停或清除

「暂停发现」会撤销自动跟进授权，撤回未完成的自动待办，保留反馈和时段记录。点「继续发现」后，自动待办需要重新授权。增减来源、修改所关联的意图也会使相关授权失效。

「忘记发现记录」会关闭发现，清除该功能的记录、偏好、授权和自动待办。原始来源和长期意图保留，再次开启后可能重新发现同一主题。要停止读取某个来源，请在「洞察」中断开。发现数据保存在本机明文数据库中，不随个人便携备份迁移。项目空间和启用运行时加密库的个人空间不支持此功能。

## English

**Off by default.** On the host computer, run `contextdock --lang en personal --open` to open a standalone personal workspace. Choose **Today → Secretary → Quiet discovery → Enable discovery**. To add a source, review its preview in **Today → Insights → Sources** or [connect it individually](stream-sources.md). Enabling discovery grants no new account access or automatic to-do permissions.

### Check the evidence before delegating

In the [Chenghai release example](../examples/check_secretary.py), you asked on two dates whether simulated push notifications count toward release acceptance. One source allows simulated notifications. A later source requires a physical device and forbids simulation.

1. The Secretary asks which record still applies. Open **Evidence** to compare dates, sources and excerpts. Check whether both rules cover the same version.
2. **Useful** can raise the priority of similar suggestions. **Show less** puts this one aside. **Snooze 24h** defers it for a day. **Done** closes this instance. Review topics under **Interests** and actions under **Recent activity**.
3. For continuing help, open **Follow this topic automatically**, check the topic and choose **Allow for 30 days**. When a change needs attention, the Secretary maintains at most one private, undated to-do for this topic. In this example, it asks you to verify the scope of the two rules. **Revoke** withdraws the pending automatic to-do.

**Visibility.** Discovery history and controls stay on the host. Devices authorized to read personal to-dos can see the topic and next step. Discovery sends no messages, enables no push alerts and makes no calendar changes. Existing reminders and Insights notifications have separate settings.

### Why it may stay quiet

- Decisions about [existing commitments](secretary.md) take priority. Discovery highlights at most one issue at a time and usually waits 24 hours before highlighting a different one. A new conflict can break that interval. A recurring interest may stay in the list. A missing update could reflect an outdated export or a sync delay.
- Choosing **Show less** on the last two distinct events of the same topic and kind, on different dates within 90 days, reduces similar suggestions. New conflicts can still surface. Confidence scores are estimates.
- While discovery is enabled, marking focus blocks done consistently in the morning or afternoon can guide [separately authorized scheduling](autonomy.md). The last three recorded dates in the past 180 days must agree for the same topic and time zone. This pattern grants no scheduling permission.

**Pause discovery** revokes automatic follow-ups and withdraws pending automatic to-dos. Feedback and timing records remain. Resume and grant permissions again if needed. Adding or removing a source or revising a linked commitment can also invalidate permissions.

**Forget discovery history** disables discovery and clears its records, preferences, permissions and automatic to-dos. Original sources and commitments remain, so the same topic may reappear if you enable discovery again. Disconnect a source in Insights to stop reading it. Discovery data lives in the local plaintext database and stays out of portable personal backups. Project workspaces and runtime vaults are unsupported.

## CLI

已连接来源后，在同一台电脑运行。以下命令使用本机规则，无需模型。`tick` 同步来源并检查一次，`show` 读取当前快照。`focus` 为 `null` 时没有置顶项。

After connecting sources, run these commands on the host. They use local rules and require no model. `tick` syncs sources and checks once. `show` reads the current snapshot. A null `focus` means nothing is highlighted.

```sh
contextdock secretary quiet on
contextdock secretary quiet tick
contextdock --lang en secretary quiet show
```

按需选择下列操作。用当前 `cards` 中的 `key` 替换 `KEY`，用 `grants` 中的授权编号替换 `ID`。授权后运行 `tick` 或保持个人服务轮询。电脑休眠或进程退出期间不会持续检查。

Choose individual actions below. Replace `KEY` with the current card’s `key` and `ID` with the permission’s `id` in `grants`. After granting, run `tick` or leave the personal service polling. Checks stop when the computer sleeps or the process exits.

| 操作 · Action | 命令 · Command |
| --- | --- |
| 记录反馈 · Also accepts `less`, `snooze`, `done` | `contextdock secretary quiet feedback KEY useful` |
| 授权此主题 30 天 · Allow this topic for 30 days | `contextdock secretary quiet grant KEY` |
| 撤销授权 · Revoke permission | `contextdock secretary quiet revoke ID` |
| 前台持续检查 · Check every minute in the foreground | `contextdock secretary quiet run --interval 60` |
| 暂停 · Pause | `contextdock secretary quiet off` |
| 清除发现记录 · Forget discovery history | `contextdock secretary quiet forget` |

### 可选的本地模型复核 · Optional local review

只在电脑上已经运行可信的兼容服务时，才使用下列命令。服务需要在 `127.0.0.1` 接受支持 JSON Schema 的 Chat Completions 请求。用实际模型名和端口替换示例。接收方会看到当前目标或最近一次相关发言、时间和最多五条外部摘录，可能包含私人信息。请核对该服务的日志和转发设置。

Use these commands only with a trusted server already listening on `127.0.0.1` with Chat Completions and JSON Schema support. Replace the sample model ID and port. The server sees the current plan or latest relevant owner statement, timestamps and up to five source excerpts. Check its logging and forwarding policies first.

```sh
contextdock secretary quiet tick --model Qwen3-4B-Instruct-2507 --port 18876
contextdock secretary quiet run --model Qwen3-4B-Instruct-2507 --port 18876 --interval 60
```

- `tick --model` 仅复核本轮，默认最多一项。`--limit` 可设为 1 至 10。证据不变时会复用相同模型和端口的判断。模型不能授予权限。
- `run --model` 让后台轮询等候指定模型。退出前台进程后，未复核的新线索继续等待。再次运行该命令可继续。改用 `run` 不加模型参数，恢复本机规则。暂停后再次开启也会恢复规则，需重新授权自动待办。
- `tick --model` reviews one batch only. The default limit is one, with `--limit` accepting 1–10. An unchanged evidence set can reuse a decision for the same model and port. A model cannot grant permission.
- `run --model` makes other polling services wait for that reviewer. After you stop it, new unreviewed signals wait. Restart it to continue, or use `run` without `--model` to return to local rules. Pause and resume also restore rules and require fresh permission for automatic follow-ups.

[评测方法与边界 · Evaluation and limits](quiet-evaluation.md)
