# Changelog

## 3.5.0

**[按事项跟进](docs/quiet.md)** · 区分自己的承诺、等待他人的回复、团队的责任和待确认的选择。核对截止原文、时区和重试结果，针对一件事授权本机跟进。

- Fix Gmail collector validation when a long title is clipped at whitespace. Add an opt-in plain-text context mode with account-scoped threads, mailbox direction and bounded excerpts. Preserve ISO timestamps while masking common contact data.
- Link Gmail conversations, scoped references and exact Actions runs in the graph. The [Actions reader](docs/operations.md) requests recent runs and failed job names without opening URLs from messages.
- Follow provisional commitments through partial delivery and replies, distinguish different cutoffs and show source evidence. Keep a bounded, device-only transition history and make a verification draft available on the host.
- Rotate eligible items across attention windows. Suppress unsupported gaps during quiet discovery. Bind new follow-up grants to individual matters and remove pending automatic tasks when their evidence disappears or recovers.
- Extend Linux, Windows, macOS, Chromium and WebKit checks. Public tests use fictional fixtures.

## 3.4.0

**[主动发现](docs/quiet.md)** · 记住你在不同日期提过的问题，把新变化和当时的目的放在一起。减少你反复略过的提示，按授权跟进例外。

- Look across authorized sources for conflicting requirements, changes in dependencies, shifts in activity and gaps in recurring updates. Show the owner’s latest question alongside source excerpts.
- Learn from distinct feedback episodes and completed work blocks. Prioritize direct instructions. Suppress similar low-priority suggestions and allow an immediate correction.
- Delegate a single private follow-up per topic for 30 days. Withdraw pending work on loss of evidence or permission. Keep learning records and grants out of portable backups.
- Opt in on the host through Today → Secretary or `contextdock secretary quiet on`. Review via a trusted loopback model separately. See the [replay method and limits](docs/quiet-evaluation.md). Back up your space before upgrading.

## 3.3.1

**Frost · 让雪花跟随你切换设备。** 更新看板、主屏幕、通知和离线指南。Mac 可选 Finder 应用，Linux 可选桌面菜单安装包，终端和更新程序继续使用原格式。

- Use fresh icon URLs for browser and Home Screen caches. Older installs can still request the original paths. If a pinned icon stays stale, remove the shortcut, add it again and reconnect.
- Add a dedicated Apple touch icon, a maskable launcher and monochrome notification artwork. Android 13+ themed launchers can tint the Frost silhouette.
- Check embedded EXE images, Finder bundles, mobile resources and desktop launcher packages during CI. A release tag now reuses the tested branch commit.

## 3.3.0

**[跨年意图、语义图谱与限权排期](docs/secretary-field.md)** · 记住当初为什么改主意，按新的约束安排下一步。可用 `contextdock secretary focus` 查看一件需要本人决定的事。

- Inspect [inferred cross-source links](docs/semantics.md) with two literal excerpts. Local model review is opt-in. Corrections persist for the affected versions.
- Record outcomes and superseded instructions with [secretary checkpoint and recap](docs/secretary.md). Annual summaries, withdrawal history and current intentions survive personal backup and restore.
- [Delegate a private work block](docs/autonomy.md) within explicit time limits. Resolve competing priorities, move the same reminder and stop on calendar scope changes. Device grants and their alarms do not migrate.
- Handle all-day ICS dates in the commitment timezone and account for multi-day durations. Prevent a missed or interrupted block from being scheduled twice. Editing notification cadence does not count as progress.
- Desktop, CLI, web and companion downloads move together. Back up before upgrading. Keep source collectors running and re-pair phones as needed.

## 3.2.0

**[《差一点》](docs/first-song.md)** · 一个月，两次关键决定。案例事件发生时即记录图谱，已授权数据源在同步时关联同主题的邮件和日程。新增[定期复核、可修正的长期偏好与跨年回放](docs/secretary.md)。

- Follow case approvals, withdrawals and private schedule conflicts in the graph. Links between distinct connected sources require a distinctive matching subject.
- Keep recurring commitments across restarts and personal backup/restore. A local secretary can prepare briefs, manage a reminder and defer decisions to the owner.
- Use [read-only desktop Google OAuth](docs/google.md), IMAP or ICS from the installed CLI. Test remote Web Push browser receipts. Cellular and physical lock screens remain unverified.
- Updated the app icons, wordmark, guides and desktop / companion builds. Back up before upgrading, then re-pair the phone and enable notifications.

## 3.1.0

**[同一份通知，谁需要行动？](docs/decision-validation.zh-CN.md)** · 先核对本人当前选择和历史事实，再判断限制、豁免与办结情况。附 48 万元年约的跨日回放及两批合成对照场景。

- Inspect current choices and historical evidence with [stream perspective](docs/stream.md). Review recurring measurements and matched groups before a commitment.
- Require an explicit actionable verdict and a source quote for structured notices. Check numeric constraints, superseded requirements, individual exemptions and same-source completion records. Open-ended reviews can now check scope before drafting advice.
- Replay a ¥480,000 purchase over three dates and change its purpose. Run [paired evaluations](examples/personas/README.md) with an optional trusted local model, then verify recorded results offline.
- Back up your workspaces before upgrading. Existing privacy controls apply. Model suggestions alone cannot trigger actions or device push notifications.

## 3.0.0

**[个人洞察](docs/stream.zh-CN.md)** · 授权读取指定资料，核对变化与异常沉默。每条建议都有依据，可以纠正、推迟或转成可恢复的本地行动计划。

- [Connect selected sources](docs/stream-sources.md) including DocThinker, WorkplaceThinker and LongHorizonOS snapshots. Optional collectors for IMAP, iCalendar and GitHub ship in the source archive.
- Compare dated evidence, user-authored goals, previous periods and missing updates. Enable optional loopback model review with explicit model and port. Feedback affects subsequent ranking.
- Preview, approve and verify resumable local plans. Authorizations, source caches, model reviews and device feedback stay on the original machine. Reconnect after migration.
- Use the bilingual personal web UI to review changes, inspect evidence and prepare work. Mobile stream access and quiet Web Push are opt-in. Native phone apps continue to expose the existing personal features.
- Improve expired Web Push subscription recovery and opening results on mobile. Add independent publisher signing checks and private iPhone Ad Hoc tooling.
- Upgrade after backing up personal and shared workspaces. Keep the old installer until you have checked the restore. Android preview keys change on rebuild. The unsigned iPhone device archive needs provisioning.

## 2.4.0

**[持续关注 1.0.0](docs/attention.zh-CN.md)** · 记录你在等什么、何时核对。把目标、长期记忆和 Agent 答复放在一起核实。电脑和手机只在今天页突出一条到期提醒。新版快速启动包选择 **8** 体验临时演示。

- [Personal Attention](docs/attention.md) tracks expected outcomes in the private workspace. Review suggestions locally, inspect sources and decide which records to send. A model answer alone cannot complete a goal.
- Preview selected WorkplaceThinker and LongHorizonOS snapshots. Confirm one digest to save the proposed watch and its evidence together. Follow revisions of imported DocThinker decisions and flag stale replies.
- Use the CLI and paired web app to manage watches. Native iPhone and Android clients can review, defer and resolve the next check in the foreground. Optional web notifications omit personal text.
- Restore older private backups. After first saving a watch, use a watch-aware version to restore the new private backup format. Back up before upgrading.
- Ask workers to compare specific requirements with observed facts, preserve reference IDs and flag missing evidence. Check real model replies and handoffs separately with the [live evaluation guide](docs/live-eval.zh-CN.md).
- Preview an exact calculation for supported fixed-total questions before sending a selection of English or Chinese records. Ambiguous selections and unrelated questions receive no calculation.
- Include the interactive attention demo in the Starter ZIP and verify that its contents match the Quickstart build.

## 2.3.0

**同一段对话，换个 Agent 接着做。** 在电脑上[选择执行器或接入自己的 API](docs/providers.zh-CN.md)，用配对手机切换助手，确认前核对模型和上下文。iPhone 用 Safari 添加到主屏幕即可开启任务通知。原生 IPA 需要自行签名，模拟器包仅供 Mac 上的 Xcode 使用。[升级与迁移](docs/project-backup.zh-CN.md)

**Upgrade from 2.2** · Finish running tasks and back up personal and shared data separately. Install 2.3.0 on both ends of a migration before creating new project backups. Restart clients, pair devices again and re-enable notifications. [Upgrade guide](docs/project-backup.md)

- [Choose a harness or bring an API](docs/providers.md). Use the official DeepSeek Harness, the direct DeepSeek API or a custom Chat Completions, Responses or Messages endpoint. Reuse named profiles and configure separate gateways for Codex and Claude Code.
- Start, test and switch assistants from the computer. Keep API keys out of profiles and phone controls. Bind confirmations to the selected model and worker across the web, Android and iOS.
- Ship an [unsigned iPhone device build](mobile/ios/README.md) for developers who can provision and sign it, plus a separate simulator ZIP. Use the [Home Screen web app](README.md#use-your-phone) for completion alerts on iOS 16.4+.
- Bind remote pages and notification links to one server session. A stale confirmation cannot claim a task in another project at the same address.
- Require the displayed revision when deleting private memory from a phone. Check project suggestions again before inserting them. Respect read-only pairing in the native companion apps.
- Move project-specific private data in its [own encrypted archive](docs/attached-backup.md). Upgrade the destination before writing a new project backup. Older project snapshots remain readable.
- Preserve independent project markers inside a Git checkout. Support project names with Unicode spaces and joiners and return the actual file digest for notes-only exports.
- Keep idle workers off the write lock and retry short database contention without repeating model calls. Recognize required-password validation messages and distinguish credential filtering from adapter errors.
- Prioritize recent and reassigned handoffs after imports. Group task transitions in `find` and preserve language names such as C++ and C# in recall.

## 2.2.0

**Upgrade from 2.1** · Back up project and personal data separately. Stop old workers before replacing the application. Restart clients and reload paired browsers so they can preview linked handoffs. Update export scripts before running them against this version. [Migration guide](docs/project-backup.md) · [Agent setup](docs/agent-runtime.md) · [CLI changes](docs/transfer.md)

- Dispatch linked handoff text from any project agent after preview. Opt into a dedicated Codex Responses provider with isolated settings.
- Check shared and personal writes for credential patterns. Plaintext CLI export requires `--full` or `--notes-only`. Preview with `--dry-run`. Project backup and restore support explicit piped passphrases.
- Read established journals without taking a writer lock. Use WAL for local projects, disconnect copies with `project unlink` and check or compact a journal with `maintain`.
- New client registrations use portable paths and local ignore rules. Existing pinned setups stay intact.
- Show recent decisions in the brief, group automated activity, search shared notes and memories with `find` or `context_find` and index larger project libraries.
- Keep long conversation titles and linked memory options inside their controls in WebKit, including during mobile transitions.
- Parse the reminder examples as displayed and support explicit offsets in due times. Add opt-in local time fields and consistent CLI JSON envelopes.

## 2.1.0

- Register existing project journals in place. Same-filesystem moves keep the journal, copies require an explicit choice, and `project recover` can reconnect a previously moved 2.0 project after review.
- Move project notes, tasks and versioned decisions with [encrypted snapshots](docs/project-backup.md). Restore into an empty project. Interrupted claims reopen without worker credentials. Personal backups and source files travel separately.
- [JSON export](docs/transfer.md) now includes shared memory history in plaintext by default. Inspect it before sending. Use `--notes-only` for v1 handoffs and `import --dry-run` before merging.
- Each task has its own `task_version` starting at 1 on creation or upgrade. Older clients can keep using journal revisions. Conflicts report both current values.
- Highlight recent active decisions in `brief`. Project recall exposes matching terms and aliases, with an inclusive minimum score of 1.5 across CLI, Context v1 and MCP.

## 2.0.0

- Keep personal preferences, decisions, experiences and findings across sessions. Review sources, add graph links, correct a record, set an expiry, archive or restore a revision. Personal backups retain the new metadata.
- Find relevant local memories and completed conversations while drafting. A paired phone can opt in for that session. Attach reviewed records to one worker or both relay participants. Changed dependencies invalidate previews and retire affected answers from automatic reuse.
- Publish and recall versioned project decisions through CLI, MCP, Python and Context v1. A separate DocThinker integration reads selected long-horizon memories or research exports into a personal space. DocThinker can query explicitly shared project memory through the Python adapter.
- Upgrade from 1.x on the same computer after [backing up](docs/backup.md). Keep a pre-upgrade copy for rollback. Version 1 clients do not understand retirement rules. Old handoff copies, deliveries and backups can still contain previously shared text.

## 1.5.0

- Ask one agent to draft and a second to review in the same chat. Preview both recipients and approve automatic forwarding. A ten-second grace period follows the first reply. Disconnecting the originating device cancels pending review permission.
- Choose an encrypted personal space on desktop or use `personal --create-vault`. The vault stores authenticated ciphertext on disk and unlocks in memory. Importing existing records leaves the original plaintext copy intact.
- Check Tailscale prerequisites and private HTTPS ports with **Check connection** or `phone-check`. Revoke one paired phone or replace unused codes from the computer.
- Add credential-gated Authenticode and Developer ID signing, Apple notarization and GitHub build provenance. Check each release for actual signing status.

- Share recent conversations and task alerts with a read-only phone. The computer keeps its own private editing session when the phone disconnects. Choose full access to edit the entire personal space from your phone.
- Back up a personal space with a passphrase from the desktop or `backup --encrypt`. Restore into an empty space with `restore --encrypt`. Existing plaintext backups remain supported. Disk encryption is still recommended.
- Check for stable versions from the desktop or `check-update`. Optionally check at startup. Standalone builds can download and verify updates automatically. Confirm before launching alongside the previous version. The CLI equivalent for preparation is `stage-update`.
- Run `demo --regression` to follow two scripted MCP clients as they hand off a failing search test and verify a fix in a temporary project.
- Report the ContextDock package version in MCP initialization. Previously, the SDK version appeared in its place.

## 1.4.1

- Choose Dawn or Moonlight beside the date on Today. Open Settings → Appearance to follow the system again. Each browser remembers the choice for the current origin.
- Read activity labels, chat replies, goal progress and selected graph paths in either palette. Standalone boards follow the system or a saved preference on the same origin.
- Dori follows an arc when switching agents, including when you change your mind mid-hop. The web workspace respects reduced motion.
- The CLI, context protocol, stored data and native companion workflows remain compatible with 1.4.0.

## 1.4.0

- Follow interrupted, active and answered requests from Today. Filter the latest 20 chats by their last turn. Open an interrupted chat to reuse the question in an empty draft without sending it.
- Choose an agent directly inside the web composer. Follow Dori with a touch gesture or the keyboard. The setup guide has local and remote instructions for users without a connected agent. Search with Ctrl + K or Command + K.
- Review paths and numbered selections in the context graph, create a first memory from an empty graph and restore recent records after an empty search.
- Filter task status and agents on the project board without losing the selection at a mobile breakpoint. Both native companions group chats by status. Android follows the system appearance and iOS keeps per-chat drafts for the session.
- The personal API adds a task update timestamp to each turn. The CLI, shared context protocol and database format remain compatible with 1.3.

## 1.3.0

- Exchange shared project context through the [versioned CLI, Python and JSON Lines interface](docs/context.md). Discover capabilities, page through incremental updates, switch to read-only mode, and claim and finish tasks at a known revision. Existing MCP clients use the same journal.
- Register [trusted local adapters](docs/stdio.md) to answer reviewed requests in personal chat or project tasks. Try an offline outline or a local Chat Completions service. External programs run with the computer user's permissions.
- Switch agents from a touch and keyboard accessible dock. Dori follows the active selection. The graph keeps focus links in dense views, supports smoother touch gestures and avoids expanding suggestions through a reused preference. Motion follows system preferences.
- Reject stale previews after changing destinations or memories. Recover interrupted worker claims without resending them. Preserve creation retries after reassignment, reject stale same-name completion and check the scheduling deadline again after waiting for a write lock.
- Recover from a first-load failure after pairing. Reconcile expired web push subscriptions. Keep Android drafts on preview failure and distinguish iOS reminders by workspace, even for identically named projects.

## 1.2.0

- Explore goals, to-dos, chats, individual replies and saved memories in the [context graph](docs/graph.md) on desktop and mobile web. Search earlier records, refocus, inspect directed links and find a shortest path in the loaded neighborhood.
- Select up to six sources, preview and edit excerpts, and append them to a draft. The app rechecks sources before preview and checks sources and links again before appending. Sending still needs confirmation.
- Record explicit memory attachments for newly dispatched turns. Earlier turns stay unlinked where no record exists. Backups preserve the new links and older backups still restore.
- Open the project dashboard’s read-only graph to trace handoffs and switch between filtered tasks that reference the same path. The graph uses the records already visible on the board.

## 1.1.1

- Redraw [Dori](docs/brand/README.md) as a single silhouette with a notched tail and two cutout eyes. The artwork pack includes transparent and reversed SVGs, PNGs, a Windows icon and English and Chinese share cards.
- Apply the amber and ink palette to the web workspace, desktop launcher, mobile companions, project dashboard and offline guides. Update both READMEs with current screenshots and walkthroughs.
- On narrow phones, reserve more space for the selected worker and keep the draft actions accessible.

## 1.1.0

- Meet [Dori](docs/brand/README.md), the kingfisher on the new desktop launcher, web workspace, project board and mobile companions. The Today view puts reminders and recent chats side by side on larger displays.
- Use **Pick up** in the web app to prepare a next step, handoff or gap check. Review the goal, progress and optional quote before appending. Each chat keeps its own draft and selected context in the current tab until reload or disconnect.
- Save an editable preference with an optional link to the original question, agent and reply. Links survive backup and restore. Earlier workspaces and memories without links still work.
- Prevent a background refresh from losing a newly sent conversation. Recheck quoted sources before appending and keep the original draft if another device changed them.
- Use **Choose models** in the desktop launcher. Android remains a test build, and the iOS app is available as source. Use the paired web app for the new handoff and memory controls.

## 1.0.0

- Create persistent goals with 1–12 editable steps. Import a Markdown checklist, supported JSON fields from LongHorizonOS, WorkplaceThinker and DocThinker, or individual iCalendar events. Steps use the existing to-do and reminder system.
- Dispatch, schedule and review work by step. A step change invalidates pending approval, even after reopening a completed step. Search older conversations, goals, to-dos and memories. Move the private workspace with local backup and restore.
- Grant arithmetic, date and free-slot tools for one web request. The model chooses up to two calculations, with three model calls at most. Tool results appear alongside the answer. Restoring a backup never restores tool grants or live dispatches.
- Configure private access and choose an installed Ollama model from desktop controls. Upgrade the Android test client and iOS source project with scheduling, goal progress and search. Web Push remains the iPhone remote completion channel.
- Add native packaging checks for Windows x64, macOS Apple silicon and Intel, and Ubuntu x64. These workflows require a GitHub runner. The first release of a source tree does not imply store approval, signing or certification on each OS.

See the [personal guide](docs/personal.md) or [中文指南](docs/personal.zh-CN.md).

## 0.7.0

- Start a private personal space from the desktop control window. Choose local or phone access and combine Codex, Claude and a local Ollama worker.
- Review a suggested worker, prepare a day plan from to-dos, import document or image text and dictate in supported browsers. Share editable copies, open email drafts and export timed to-dos as iCalendar events.
- Approve a single future message within a running session. Dispatch checks the original conversation, memories, worker and timing. Sessions keep pending approvals in memory.
- Add an Android test client with optional foreground polling, and an iOS source project. Web Push remains the iPhone alert path. No app store release or device signing credentials are included.

See the [desktop](docs/desktop.md), [personal](docs/personal.md) and [Chinese](docs/personal.zh-CN.md) guides. The previous MCP, project and remote commands remain available.

## 0.6.0

- Start a separate personal space with `contextdock personal` on the local computer. View today, manage to-dos and reminders, and save memories. Local rules prepare drafts without a model.
- Start optional Codex and Claude workers, switch models between turns and preview each request before sending. Only manually selected memories and a limited amount of recent conversation accompany the current message.
- Pair trusted devices with `personal --remote` for full access to the space. Subscribe to due reminders and completion alerts. Notifications omit message text.
- The previous dashboard is available at `/board`. Existing project commands and MCP remain available. With an explicit `--project`, confirmed requests and copies of selected memories become part of the project's shared journal. Deleting a memory leaves historical copies intact.

See the [personal guide](docs/personal.md) or [中文指南](docs/personal.zh-CN.md) for installation, upgrades and privacy.

## 0.5.0

- Use `contextdock remote` to reach a computer over cellular data or Wi-Fi. Pair each browser with a separate 10-digit code over private HTTPS via Tailscale Serve or a protected reverse proxy. The regular `board` and short-lived `phone` modes remain available.
- Filter by agent, review task counts and opt into Web Push alerts for new completions. Notifications omit project names and task text. Pair again and re-enable alerts after restarting the service.
- Add `--edit` to send handoffs and assign or reassign open tasks. Confirm dispatch separately to request a text response from a named Codex or Claude CLI worker. Model charges may apply.
- Start an editable follow-up draft from a completed task or its notification, then choose the next agent. Drafts leave out original handoff text and file paths.
- Launch both workers with `contextdock remote --edit --worker codex --worker claude` and stop them with the service. Claude Code disables tools and MCP. Codex runs in a read-only sandbox with shell, browser and plugins disabled.

See [remote setup](docs/remote.md) or the [中文指南](docs/remote.zh-CN.md) for upgrades, browser requirements and limits.

## 0.4.0

- Pair a phone browser with `contextdock phone` on a trusted private Wi-Fi network. The computer hosts the journal and must stay awake. The usual `board` command remains local to the computer.
- Access is read-only by default. With `--edit`, send handoffs with optional tasks, claim work and finish or release tasks owned by the shared `phone` label.
- Each QR code or link pairs one browser within five minutes. Sessions expire 30 minutes after startup by default. Use `--minutes` to adjust the duration or disconnect early.
- HTTP sends data in plaintext. To enable HTTPS, supply `--cert` and `--key` with a certificate trusted by the phone and valid for the selected private IP address.

## 0.3.0

### Collaboration

- Send a handoff and open a linked task in one transaction. Retry the same request with a stable `request_id`. View the intended recipient, related files and original handoff on the task.
- Check declared paths with `conflicts`. Claiming a task now checks for overlaps with claimed work. Use `--allow-overlap` after coordinating shared edits.
- Preview a Git checkpoint, record tracked status changes on demand or use `watch` to poll in the foreground. File contents stay out of the journal.
- Filter searches by sender, recipient, type and file. Require all search terms with `--all-words`. Filter tasks by owner and recipient.
- Use `show task ID` or `show note ID` to recover either side of an old handoff.
- Added four MCP tools for a total of 14 — `context_get`, `context_handoff`, `context_checkpoint` and `task_conflicts`. The dashboard shows overlap warnings for loaded tasks.

### Reliability

- Briefs prioritize directed messages, active work and blockers. Search reads individual file paths so JSON formatting no longer produces matches.
- Client initialization stages changes before applying them and attempts rollback on write errors. `doctor` identifies disabled servers and reports instruction status. `init --instructions` refreshes unmodified legacy blocks and preserves user edits.
- Preview export issues with `export PATH --dry-run`. Normal exports stop when records are flagged. Add `--skip-unsafe` to omit flagged records after review. Snapshots still need a manual check for sensitive data.
- Earlier snapshots with redundant slashes and `./` paths now match canonical records during import and retries.
- The board matches exact IDs, preserves the last valid snapshot on refresh errors and handles Unicode clipping and clipboard failures.

### Upgrading

Stop clients and back up the journal shown by `contextdock info` before upgrading. Existing journals gain task metadata columns on first use. Old tasks start without file declarations. Preview `contextdock init codex claude --instructions --dry-run` with your client names, rerun without `--dry-run` and restart your clients. If an executable moved, review its path in each project configuration.

## 0.2.0

Added configurations for VS Code, Gemini CLI and OpenCode, compact briefs, offline note transfer, local diagnostics and standalone builds.

## 0.1.0

Introduced the local SQLite journal, MCP server, CLI, project dashboard and task ownership for Codex, Claude Code and Cursor.
