# 把 Gmail 和 Google 日历接到个人助理

电脑上的 `contextdock collect` 打开 Google 授权页。选择要接入的账户，每个采集进程只读一种来源。手机、网页和模型不能发起账户登录。采集器不会发送邮件、取消会议、单独请求附件或读取联系人。若只需要传统邮箱或订阅日历，使用[IMAP / ICS](stream-sources.zh-CN.md) 即可。

## 一次配置

1. 在 [Google Cloud](https://console.cloud.google.com/) 为自己的项目开启需要的 Gmail API 和 Google Calendar API，配置 OAuth 同意页。个人测试项目需要把自己加为测试用户。单位账号还可能需要管理员同意。
2. 创建**桌面应用** OAuth 客户端，下载 JSON，放在电脑上仅本人可读的专用目录。下面使用 `google-desktop.json`。在这个目录打开终端。文件和采集快照不要放进项目、网盘、Git 或聊天。
3. 分别执行所需的命令。浏览器授权后保持对应窗口运行。授权码经本机随机端口回传，访问令牌和刷新令牌只保留在进程内。进程退出后要重新授权。预览一次可以省略 `--interval 300`。

```sh
contextdock collect gmail --client google-desktop.json --label INBOX --limit 20 --out mail.jsonl --interval 300
contextdock collect google-calendar --client google-desktop.json --out agenda.jsonl --interval 300
```

Gmail 使用 `gmail.readonly`，Google 授权范围覆盖整个邮箱，采集器默认只请求一个标签最近 1 到 100 封邮件的主题、时间、片段及标识。标签请用 ID。日历使用 `calendar.events.readonly` 和 `calendar.calendars.readonly`，读取主日历标识、时区和事件标题、起止时间、状态及标识。按 UTC 日期取过去 60 天、当天及未来 90 天，展开重复日程。超过 1000 项或网络、授权、解析失败时保留上次完整快照。失败期间这份快照可能过时。查看采集终端的最近结果，再据此决策。

## 可选的 Gmail 正文和会话

需要核对截止日期，或判断某封来信后是否已有回复时，可以在电脑上给 `gmail` 加 `--context`。先用小范围标签试读。下例只运行一次，收件箱和已发送邮件需分别授权，选择同一个 Google 账户。每个标签和读取模式使用独立的新文件。采集器拒绝用正文模式覆盖已有的片段快照，反向切换也一样。

```sh
contextdock collect gmail --client google-desktop.json --label INBOX --limit 10 --context --out inbox-context.jsonl
contextdock collect gmail --client google-desktop.json --label SENT --limit 10 --context --out sent-context.jsonl
```

此选项会向 Gmail 请求完整邮件。返回结果可能含其他邮件头、HTML 和小型内嵌附件。采集器只选取一段 UTF-8 纯文本，尝试去掉引用、签名、联系方式和敏感信息，不会另行获取附件。正文最多保留 1,800 个字符。长邮件优先选取截止日期或请求附近的一段连续原文。纯文本缺失、编码不支持或响应过大时，改用经过筛选的 Gmail 摘要。检测到凭据或验证码时，可能只保留主题或隐藏提示。链接通常会被遮盖，GitHub Actions 运行链接仅保留标准运行地址。

快照用账户和会话的哈希值关联收发件，从 Gmail 标签判断方向。`text` 表示筛选后的正文，`excerpt` 表示截取或回退。哈希值可以关联记录，过滤也可能漏掉隐私或省略关键信息。请在本机检查文件并回到原邮件核对。按下节方法分别预览和确认所选文件，替换示例中的 `mail.jsonl` 和对应的摘要值。需要持续采集时再追加 `--interval 300`。

## 预览并确认持续读取

在同一目录另开终端。以下命令先预览，再把各自输出里的 digest 替换到确认命令。确认前不要对外分享预览。授权包括未来进入快照的内容。采集快照和个人工作区缓存都是本机明文，使用受保护的个人电脑。仅支持独立、未启用加密保险库的个人空间。

```sh
contextdock stream connect mail mail.jsonl
contextdock stream connect calendar agenda.jsonl
contextdock stream connect mail mail.jsonl --confirm MAIL_DIGEST
contextdock stream connect calendar agenda.jsonl --confirm CALENDAR_DIGEST
contextdock stream sync
contextdock stream graph
contextdock personal
```

采集进程每 300 秒向 Google 请求一次快照，个人助理运行时约每 30 秒核对快照。可调整采集间隔到 60–86400 秒。使用 `contextdock stream sources` 查看来源，使用 `contextdock stream disconnect ID` 撤销指定缓存与连线，再停止对应的采集进程，按需删除本机快照并在 [Google 账户](https://myaccount.google.com/connections) 撤销应用授权。已单独保存的记忆和待办需要分别管理。授权手机查看前请阅读[可见范围](stream-sources.zh-CN.md)。

**锁屏测试**需要在手机上完成[配对、授权和系统通知设置](phone-check.zh-CN.md)。浏览器确认系统显示请求后会回传一次短期回执。它不能判断手机是否锁屏、专注模式是否隐藏了通知或用户是否看见。桌面本地网页使用独立会话，不回传这个远程回执。

## Desktop setup in English

Enable the Gmail API and Google Calendar API in your own Google Cloud project. Configure consent and add yourself as a test user if needed. Download a Desktop OAuth client as `google-desktop.json` in a private directory outside the workspace. Run one collector per terminal using the first block. Approve the chosen account in the browser. Run the preview and confirmation block under [预览并确认持续读取](#预览并确认持续读取) in the same directory, replacing both digest placeholders after reviewing the previews.

The read-only Gmail permission covers the mailbox. By default the collector requests only IDs, times, subjects and snippets from one label. The primary calendar collector reads event IDs, titles, status and times in a 151-day window. Neither collector makes separate attachment requests or sends messages. A failed poll or truncated calendar leaves the last complete snapshot in place. Inspect collector output for stale data. Snapshots and the connected local cache are plaintext. Keep them private. Each process retains its Google tokens only in memory. Restarting requires fresh consent. The personal service reads local changes every 30 seconds while running. Use `contextdock stream disconnect ID`, stop the collector and remove private snapshots separately. Revoke access from your Google Account when finished. [Phone checks](phone-check.md) cover private HTTPS pairing and notification settings.

### Optional Gmail message context

To check a deadline or find a reply across labels, try the [one-time context commands](#可选的-gmail-正文和会话) with a small limit. Approve the same account for `INBOX` and `SENT` if you want both. Use a new private file for each label and mode. The collector refuses to switch an existing snapshot between snippets and context. Preview and confirm each file separately with `contextdock stream connect mail`, substituting its filename and digest in the commands above. Add `--interval 300` to each collection command only if you want continued reads.

**Gmail only.** `--context` requests full messages. Google may include other headers, HTML and small inline attachments in memory. The collector selects one inline UTF-8 plain text body, skips attachments and tries to remove quoted history, signatures, contact details and sensitive content. It retains at most 1,800 characters. Long messages use a single passage around a deadline or request when found. With no usable plain text or an oversized response, it tries a filtered Gmail snippet. Suspected credentials or login codes can leave only the subject or a placeholder. It masks ordinary links and keeps canonical GitHub Actions run references without query strings or fragments.

The snapshot records hashed mailbox and thread identifiers, direction when available from Gmail labels, and `text` for the filtered body or `excerpt` for a passage or fallback. These hashes can link records. Filters may miss private details or omit important context. Review the private file before connecting it and check the original message before acting.
