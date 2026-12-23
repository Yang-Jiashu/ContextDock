# 一次授权，自动安排下一步

明天需要留 45 分钟核对合同。上午 9 点已经有会，秘书把核对安排在 10 点。会议临时延长到 11 点，原待办随之改到 11 点，同一件事只留一个提醒。若一个更紧急的委托需要这个时间段，尚未开始的低优先级工作会重新排期。

时间安排写入 ContextDock 的私人待办。日历只读，秘书不会发邮件、邀请他人、签约、转账、启动外部 Agent 或替你完成长期目标。自然语言备注用于帮助人理解事项。请把必须遵守的时间限制填入授权字段。

## 用一份日历验证

在电脑的独立个人空间执行。示例使用 Bash、Python 3.11+ 和空白工作区，日期取 UTC 的明天。已经有事项时，请用 `secretary list` 查出实际编号和版本号。日历文件应放在个人数据目录之外。

```sh
DAY=$(python -c 'from datetime import datetime,UTC,timedelta; print((datetime.now(UTC)+timedelta(days=1)).date())')
FILE=$(mktemp -d)/work.ics
write_calendar() {
    cat > "$FILE" <<CAL
BEGIN:VCALENDAR
BEGIN:VEVENT
UID:meeting-one
DTSTART:${DAY//-/}T090000Z
DTEND:${DAY//-/}T${1}0000Z
SUMMARY:Morning meeting
END:VEVENT
END:VCALENDAR
CAL
}
write_calendar 10
contextdock stream connect calendar "$FILE"
```

核对预览，确认允许持续读取此文件后，把下方的 `DIGEST` 换成预览返回的摘要。

```sh
contextdock stream connect calendar "$FILE" --confirm DIGEST
contextdock secretary track "合同续约" --why "保留退出权" --next "核对解约日期" --constraint "不可签约或付款" --at "${DAY}T20:00" --zone UTC --every month
contextdock autonomy grant 1 --revision 1 --not-before "${DAY}T09:00+00:00" --deadline "${DAY}T18:00+00:00" --minutes 45 --window-start 09:00 --window-end 18:00 --priority 3
write_calendar 11
contextdock autonomy tick
contextdock autonomy list
```

对比两次的 `start` 和 `todo_id`。时间应从 10 点推迟到 11 点，待办编号不变。`evidence` 中的 `signal:1@2` 表示第一条日历记录的第二版，`block:2` 表示另一项安排。审计记录保存在本机，不复制会议正文。`list` 包含全部未关闭安排和最近 100 条变更。

- **撤回**　用 `contextdock autonomy revoke 1` 撤销授权并撤下提醒。这里的 1 是 `grant.id`，可能与事项编号不同。修改时长、期限或优先级也需先撤回。
- **完成**　可以改用 `contextdock autonomy done 1`，也可在待办中勾选完成。这只完成本次安排。需要保留工作进展时，用 [secretary checkpoint](secretary.md) 写入结果。
- **清理示例**　用 `contextdock secretary stop 1 --revision 1` 停止月度跟进，用 `contextdock stream disconnect 1` 断开示例日历。请核对实际事项和来源编号。

## 决策边界

| 场景 | 系统如何处理 |
| --- | --- |
| 明确授权 | 每个活跃事项同时最多一项委托，绑定当前版本。共可保留 64 项。每次 15 至 180 分钟，截止时间在未来 31 天内。 |
| 时间紧张 | 按优先级 5 至 1、较早截止、较早授权依次安排。首次至少提前 5 分钟。已开始的工作不被其他委托挤走。 |
| 不同作息 | `--not-before` 和 `--deadline` 必须带时区。每日窗口按事项时区解释，默认 09:00 至 18:00，含周末，不能跨午夜。跨夏令时切换的窗口会跳过。 |
| 个人偏好 | 同主题有效的 `morning` 或 `afternoon` 可优先选择当天上午或下午，无法满足时仍考虑当日其他空档。过期或可能反转的推断不参与排期。 |
| 临时阻塞 | 日历读取失败、找不到空档时撤下提醒，保留 `review`，后续周期重新判断。等待、受阻、一年没有实质进展、需要本人复核或关联目标已失效时暂停安排。 |
| 开始后发生冲突、日历中断，或到时未确认完成 | 记录 `active_conflict` 或 `missed`，交本人处理，避免反复推迟。超过截止时间后失效。 |
| 事项版本变动、日历来源集合变化 | 原授权永久失效。即使以后恢复原设置也需重新授权。授权、关联的临时待办和执行日志不随个人备份迁移，普通待办照常保留。 |

`contextdock personal` 运行且个人流轮询启用时，约每 30 秒检查一次。手动执行 `autonomy tick` 也会先同步再重排。只依据已授权日历的**本地快照**和其他委托安排，不会发现未导出的事件。使用 [Google 日历采集器](google.md) 时还需定期刷新快照，确保采集时间范围覆盖委托时段。ICS 全天事件按事项时区的自然日计算，结束日期不包含在内。定时事件采用明确的结束时间或正值 `DURATION`，都没有时保守预留 24 小时。二者冲突或时长不合法会暂停安排。没有连接日历时默认拒绝授权，显式传入 `--calendar-free` 才允许仅在委托之间避让。该选项不会忽略已连接的日历。

只有本机独立个人空间可发起委托或查看决策记录。已配对设备按已有待办权限查看和勾选安排。每次授权只涵盖一项专注安排，不自动续期。定期复核长期意图仍按 `secretary` 的独立策略运行。

## English quick reference

Delegate one private focus block with `autonomy grant INTENT_ID --revision N --deadline ISO_WITH_OFFSET --minutes 45`. Use `autonomy tick` to refresh local snapshots and reconcile plans. Check `autonomy list` for current slots, evidence references, and history. Use the **grant ID** for `autonomy revoke ID` or `autonomy done ID`. The latter closes only this block. Desktop grants expire on an intent revision or calendar source change. No external calendar entries, messages, payments or worker jobs are created. Refresh source exports separately and keep the personal service running for automatic replanning.
