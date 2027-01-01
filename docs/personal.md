# Plan your day with Dori in ContextDock

[中文说明](personal.zh-CN.md) · [Home](../README.md) · [Trace a memory in Graph](graph.md) · [Manage a coding project](remote.md) · [Harnesses and API settings](providers.md)

Dori is ContextDock’s personal assistant. Your computer stores your conversations, goals, to-dos and saved memories. You can manage to-dos and preferences without a phone, Tailscale or an AI account. For model replies, connect Codex, Claude Code, DeepSeek Harness, local Ollama or a direct API.

**v3.0.0** · Start locally. Use [Check connection](phone-check.md) before joining by phone. Read-only phones can see recent chats and completion alerts. Choose full access to edit and send tasks. [Revoke old devices](devices.md) from the computer.

**Notice changes you did not schedule.** In the ordinary personal space on your computer, open **Insights → Sources → Connect my journal** and review the consent and cache details. You can also [connect local sources](stream-sources.md). Open a suggestion to [inspect the evidence](stream-mind.md) and [preview a plan](stream-actions.md). Source caches are stored in plaintext on this device. This feature is unavailable in projects and encrypted spaces.

To encrypt personal records on disk, select [Encrypted space](vault.md). In the CLI start with `contextdock personal --create-vault --open`, adding `--import-existing` to copy the ordinary records and keep the original. On subsequent launches use `personal --vault` for each session including a separate read-only viewer. Omitting this flag opens the ordinary space.

Connect two workers and [start a relay](relay.md) on Today. Preview both recipients and confirm before the first reply is automatically shared for review.

Choose **Graph** at the top or use the graph button beside a goal or memory. Trace the original reply or find a path between records. **Add related** selects up to five. Review and edit the excerpts before appending them to your draft. Check the full message before sending.

**Choose your appearance.** The web app follows your system by default. On Today, tap the sun or moon beside the date to switch between [Dawn](showcase/dock-en.png) and [Moonlight](showcase/moonrise-en.png). Choose **Settings → Appearance → System** to return to automatic switching. The preference stays in your browser for the current origin, so you can choose different settings on your phone and computer.

Local-only mode keeps its access key in the current tab. Keep the tab open or restart the service for a new one-use link. For the Quickstart ZIP, see the [launcher guide](../packaging/quickstart/README.md#english).

[Track an expected result](attention.md) · [Keep and correct long-term memories](memory.md) · [Review DocThinker imports](docthinker.md) · [Share project decisions with agents](project-memory.md)

## Follow requests on Today

**Waiting for something?** Open **Watches → New watch**. Write down what would count as confirmation and when to check. You can link a goal step and a memory. If the step is still open at check time, Today shows the earliest due watch that needs review. Marking the watch handled leaves the goal step open. [Review the evidence and choose what to send](attention.md).

The summary prioritizes interrupted chats and paused schedules, then overdue to-dos, active requests and today's to-dos. Select the summary to reach the records. Agent activity groups the 20 most recent chats by the last request in each. Use the agent dashboard for the wider project. Timings use the last task status update on the host.

Choose **Use original question** in a stopped chat to restore the question to an empty draft. Existing drafts are preserved. Check the agent, selected context and tool permissions before confirming. Nothing is automatically resent. Use Ctrl + K or ⌘ + K to search personal records on the web.


## Install or upgrade

Use Python 3.11+ on Windows, macOS or Linux. Before upgrading, stop running services and clients and back up your data directory. The default is `~/.contextdock`, usually `%USERPROFILE%\.contextdock` on Windows. The backup may contain personal data. Keep it private.

| Installation | On your computer |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | Run `uv tool install .` in the extracted source directory. Use `uv tool install --force .` for upgrades. |
| Virtual environment | Activate it and run `python -m pip install --upgrade ./contextdock-3.0.0-py3-none-any.whl`, or run `python -m pip install --upgrade .` from source. |
| Standalone | [Choose a build for your OS and CPU](../packaging/README.md). Keep the original path or update existing MCP client configurations. |

Check `contextdock --version` against the build you installed. The wheel above is the v3.0.0 example. `contextdock check-update` queries GitHub for the latest stable release on demand. Standalone builds support [automatic staging and verified launch](updates.md). If Windows PowerShell cannot find a uv installation, run `uv tool update-shell` and reopen the terminal. For a standalone build, use your actual path, for example `& "C:\Tools\ContextDock\contextdock-windows-x86_64.exe" personal --open`.

## Get started on your computer

Run `contextdock personal` in a terminal and open the one-time link on this computer within ten minutes. Add `--open` to open the browser automatically. Local mode defaults to one link and a 24-hour session. By default, the service only listens on `127.0.0.1`. Keep the terminal open. Press Ctrl+C to stop.

| Try typing | What you can do |
| --- | --- |
| Remember I prefer short answers | Review the draft and save a preference. |
| Remind me tomorrow at 3 pm to pick up a parcel | Check the date and time, then save the to-do. Enable notifications to receive the reminder. |
| What do I have today? | Review today's overview. |

Local rules prepare drafts for review. AI replies require a connected model. You can also paste a reminder into **Add to-do** and choose **Review reminder** before saving. Times appear in your device’s time zone. See [reminder input and time zones](reminder-input.md). For alerts on the computer, open the settings in the top right of the page, choose **Enable alerts**, grant permission and select **Send test**.

## Pick up work in your browser

If you saved a trip checklist as a [goal](goals.md) on your computer, you can review it on your phone with full access. To draft a follow-up, use **Pick up** beside the message box on **Today** or **Chats**.

1. Choose **Next step**, **Handoff** or **Find gaps**. For the trip, try **Find gaps** and select your active goal. The preview includes its progress and first unfinished step.
2. If a recent reply is available, you can quote up to 600 characters. With a goal selected, the reply comes from a step in that goal. Without a goal, the option uses a recent reply in the current chat.
3. Check **Text to append** and choose **Append to draft**. Edit the combined text. With a model connected, select **Review** (↑ on small screens) to check the message before sending. If the source or draft changed, reopen **Pick up** to review the new version.

**Drafts are kept per browser tab.** With suggestions enabled, draft text goes to the computer hosting Dori for local matching. On paired phones this requires opting in for the session. Today and each chat keep separate drafts as you switch between them, including the linked goal step and selected memories. Reloading the page, closing the tab or disconnecting clears these drafts. They do not sync to another tab or device. Save important information as a goal, to-do or memory before switching devices.

## Attach document sources

In [OpenCoconut](https://github.com/Yang-Jiashu/OpenCoconut), save an excerpt and copy its reference. In a local, writable Dori session, open **Add content → Document sources**, paste 1–10 `oc:` references and click **Check sources**. Select excerpts across projects and insert them into the current draft. Review before sending. Reference IDs alone require access to the original local excerpt library. Paste a reference into the OpenCoconut home search to return to the passage.

Dori reads only those local excerpts. Previewing them does not send a message or write a long-term memory. Optional Python packages in the ContextDock environment add keyword search over selected quotes and notes ([DocThinker](https://github.com/Yang-Jiashu/Doc-thinker)) and rule-based suggestions about people and relationships from the quotes ([WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker)). Verify suggestions against the numbered sources. Neither package is bundled in standalone clients.

## Keep a memory linked to its reply

On a reply in the web app, choose **Remember**. Edit the suggested text before saving. The draft includes up to the first 500 characters of the answer. **Link original conversation** is checked by default. Clear it to save just the edited text.

Open **Memory** and choose **View original** on a linked entry to check the original question and answer. Selecting that memory for a new message attaches the saved text. The source link does not add the original exchange. Recent chat history can still include that exchange, so check the full outgoing preview.

## Choose a harness or connect your own API

On the local web page, select **Connect an agent** and name the assistant. **DeepSeek API** makes a direct request. [DeepSeek Harness](deepseek-harness.md) needs the installed `dsh` CLI. For another provider, choose **Custom API**, select Chat Completions, Responses or Messages, then enter the model ID, base URL and key.

<img src="showcase/providers-en.png" alt="The local connection dialog showing Custom API settings">

**Test connection** queries the provider’s model list without sending chat content. If the provider does not offer a list, check the model ID and protocol with them. Choose **Start and select**. Add more assistants from the same page. For phone access, configure assistants on the computer under **Choose models → Set API** before starting. Phones can select connected assistants but cannot configure keys.

Keys entered in the UI last for the current session. Use [named API profiles](providers.md) to reuse a URL and model. Check costs and only send content to providers you trust.

## Continue a conversation with another model

Install and sign in to Codex CLI or Claude Code on the computer. Make sure the commands are available in your terminal. Stop the previous service and run the command below. For Codex alone, omit `--worker claude`.

```sh
contextdock personal --worker codex --worker claude
```

1. Select Codex and ask “I have 30 minutes. Give me a checklist before I leave home.” Select any memories you want to share, such as a preference for short replies.
2. Review the preview before confirming. Calls to the model provider may incur fees. Workers give text replies and cannot operate your other apps.
3. After the reply arrives, switch to Claude in the same conversation. Ask “Pick the three most important things from that list.” Preview and confirm again. Each model gets only the context you send it.

Use up to 2,000 characters for your message and up to 500 characters per memory. Select at most 20 memories. The combined message has a 4,000-character limit and includes up to four recent completed exchanges that fit in full. Shorten the message or select fewer memories if needed. Previews expire after five minutes. Preview again after a worker change or if you remove a selected memory. The interface shows the latest 20 conversations with up to 30 turns each. Check the preview to see exactly which parts will be sent.

## Check a threshold before sending

Save three separate memories in a test space. Select just those three in a new chat with a connected agent.

- `There are 17 checks in total.`
- `11 checks passed.`
- `At least 2/3 must pass.`

Ask `Do we meet the target? How many more checks must pass? Show the math.` In the preview, **Exact check** shows that 11 out of 17 falls short of two thirds. You need at least 12 passes, so one more check must pass.

Dori calculates this locally from your question and the memories you select for this turn. The calculation appears only for supported wording with a clear, fixed total, a count and a threshold, when space permits. If you send the message, the agent receives the calculation too. Compare its reply with the preview before relying on it. For supported English and Chinese wording, a final statement of the remaining count that contradicts the calculation stops the task from being marked complete. The check covers only explicit counts in the final clause. Dori never rewrites the answer or automatically requests a replacement.

When you ask for a reference such as an order number and select a single memory, the preview can highlight a matching reference copied from that record. When there is one short, explicit requirement, permission or exception in a separate sentence, that sentence can appear alongside the identifier. Check **Current reference** against the full text before sending. This optional excerpt uses no history, does not replace earlier turns and cannot verify that the source itself is correct.

## Desktop controls and web actions

- Choose **3 Desktop** in Quickstart or run `contextdock desktop` to [control the service](desktop.md) using Tk. Before starting, select **Choose models** to enable one or more assistants. You can skip this for to-dos and reminders. For a local model, use [Ollama](ollama.md) with an installed model and support for the `:local` source selector.
- Use the paperclip for [dictation and file excerpts](capture.md). Choosing a file transfers it to the paired computer. Review before inserting. Dictation may use a remote speech service. Image OCR needs Tesseract.
- Open the day summary and select **Plan with AI** to create an editable draft with today's, overdue and untimed items.
- With multiple workers online, **Auto** retains the current conversation's worker if available. Otherwise, coding keywords favor Codex, writing and translation favor Claude, and other requests favor Ollama. Fallback order is Ollama, Codex, then the first available worker. Verify the destination before confirming.
- Select **Schedule this message** in the preview to [send once later](planner.md). Cancel in To-dos. Keep the computer awake. Stopping the service or signing out cancels pending requests. Closing the tab alone leaves them active.
- Use **Share** on a reply, to-do or day summary to edit a copy, open a mail draft or use the system share sheet. Confirm sending in the receiving app. A timed to-do can be exported as a 30-minute calendar event. Imported events are independent copies.

## Delegate a goal

Start with [a goal](goals.md) or [import steps](bridges.md). With a worker online, choose **Plan with AI**, review the question and send. Use **Make goal** on its answer to edit the steps before saving. To find previous conversations, memories, tasks or goals, tap the search icon. A quote goes into a draft.

Select **Ask agent** for a step. Optionally authorize [local tools](agent-tools.md) in the web preview. The model may request up to two calculations within three model calls. The tools only see supplied values. A second review creates a new request and needs its own approval. Mark steps complete after inspecting the result. Archived goals leave existing reminders in place.

## Move your personal space

For the ordinary space, run `contextdock backup --encrypt ./personal.cdenc` on the old computer. Keep the passphrase separately. On the new computer, run `contextdock restore --encrypt ./personal.cdenc` before first launch. Restore refuses to overwrite existing data. Without `--encrypt`, backups are plaintext. The ordinary database remains plaintext. For a vault use `backup --vault` and `restore --vault`. See [backup and restore](backup.md) for older files and migration limits.

## Pair a phone and enable alerts

1. [Install Tailscale](https://tailscale.com/download) on both devices, connect to the same tailnet and enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). The computer's DNS name appears in public certificate logs. Avoid sensitive names.
2. Choose one of the modes below. Keep the computer awake, online and running the service.
   - **View on phone**. Keep `contextdock personal --open` running on the computer, adding any `--worker` or `--adapter` options there. In another terminal using the same data directory, run `contextdock personal --remote --read-only`. Phones see active workers and the latest 20 chats, up to 30 turns each. They cannot send tasks, open the board, search records or access saved memories, goals or to-dos separately. Use a private personal space without `--project`. Press Ctrl+C in the second terminal to disconnect phones while local tasks continue.
   - **Full access**. Stop the local service after tasks finish. Run `contextdock personal --remote`, optionally adding `--worker codex --worker claude` for model replies. To use the computer too, pair its browser with another code at the same private URL.
3. Scan the QR or open the private URL. For iPhone notifications on iOS 16.4+, open in Safari, tap **Share → Add to Home Screen**, then launch from the icon before pairing. On Android use Chrome.
4. Enter a different 10-digit code for each browser or app within ten minutes of startup. Keep leading zeros. The default is three codes and 24 hours of access from startup. Adjust these with `--devices` (1–5) and `--hours` (1–168). Keep links, codes and terminal screenshots private.
5. Open settings in the top right of the page. Tap **Enable alerts**, grant permission and tap **Send test**. Before leaving home, turn off Wi-Fi on the phone and refresh the page over cellular data.

Full access includes to-do reminders, task completions and [watch notifications](attention.md). Read-only phones get completion alerts for visible conversations only. Open the page for the details. Notifications omit message text. Subscribe before the due time. Completed or deleted items no longer trigger reminders. A sleeping computer can miss an alert. Reminders more than five minutes overdue are not sent later. Set a separate alarm for critical events. Pair again and re-enable alerts after restarting the service. [Private HTTPS proxy and troubleshooting](remote.md#existing-private-https-proxy)

### Native companion previews

With full access, both native apps show the earliest due watch while open. Use the web app for watch notifications, editing and detailed evidence.

The [Android 8+ test build](../mobile/android/README.md) uses a temporary signing key. Changing keys requires uninstalling first. Optional foreground alerts poll every 30 seconds, subject to OS limits. The [iPhone companion](../mobile/ios/README.md) requires iOS 17+. For a device, build and sign the source in Xcode on a Mac, or sign the unsigned IPA yourself. The simulator ZIP runs only in the iOS Simulator on Mac. Use the Home Screen web app for iPhone lock-screen alerts. Both native clients accept Tailscale HTTPS addresses and keep sessions in memory. Each client and browser needs its own pairing code. Use `--devices 4` to pair both clients and both browsers.

## Who can see your data

- **Default personal space**. Your current coding project stays separate by default. Personal data lives in `personal/assistant.sqlite3` under the data directory. ContextDock uses the global `--home` directory first, then `CONTEXTDOCK_HOME`, then `~/.contextdock`. Changing directories here opens a different set of records.
- **Device access** depends on the session. All devices paired through full access can read and edit the entire space. Read-only phones can still see sensitive details in recent questions and replies. Pair only your own trusted devices. Browsers share cookies across HTTPS ports on the same hostname. Keep untrusted services off that hostname.
- **Explicit project selection**. For example, `contextdock --project . personal --worker codex` uses the current project. Messages you confirm for dispatch and copies of selected memories enter the shared handoff and task records. Other agents and users with access to that journal can read these copies. Keep private details out of shared projects.
- **Sharing and backups**. Ordinary project note exports omit private watches, to-dos and standalone memories. Sent conversation handoffs can appear in exported project notes. For a full backup, stop the service and copy the data directory.
- **Deleting a memory** leaves existing copies in conversation, handoff and task history. It cannot retract data already sent to a model provider. Check the preview for copies in recent exchanges too.

With full access, append `/board` to the paired address to open the task dashboard. The original `remote`, `phone`, `board` and MCP interfaces remain available.
