<p align="center">
  <strong><a href="README.zh-CN.md">简体中文</a></strong> · <a href="#download">Download v3.3.0</a> · <a href="docs/graph.md">Graph</a> · <a href="#use-your-phone">Phone</a> · <a href="docs/projects.md">MCP</a>
</p>

<h1 align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/lockup-ivory.svg">
  <img src="docs/brand/lockup.svg" width="338" alt="ContextDock">
</picture></h1>
<p align="center"><strong>Keep a promise you made last month, even on your busiest day.</strong></p>

[![Play the 60-second film Just in Time](docs/brand/memory-graph.jpg)](docs/brand/ContextDock-MemoryGraph.mp4)

<p align="center"><a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-MemoryGraph.mp4">Download the 60-second film</a> · <a href="docs/first-song.md">Replay the month</a> · <a href="docs/brand/film-credits.txt">Production notes</a></p>

**At 5:40 pm, Lin has 29 minutes to leave.** He missed two rehearsals. Today is his friend’s debut, and the weekly meeting would make him 17 minutes late. Dori connects both invitations with the meeting and the train options. Could he send a written update instead? When the sixth teammate withdraws approval, the meeting stays on the calendar.

ContextDock is a personal agent that runs on your computer. Choose what it can observe, what it can routinely handle and what needs your approval. The film dramatizes an accelerated exercise with synthetic people, a local Qwen3 model and isolated mail and calendar services.

[Download v3.3.0][release] · [Phone setup](docs/phone-check.md) · [Long-term memory](docs/memory.md) · [DocThinker](docs/docthinker.md) · [24 MCP tools](docs/projects.md)

## 3.3 · Follow the decision as circumstances change

**Grandpa is picking up the kids tonight. His name is missing from the school register.** A school email spells out the rule. A family chat mentions the missing name and a badminton court Grandpa booked near the school. On the host, **Today → Secretary** surfaces the pickup question with both sources. The court booking stays out of the way.

This is one of [twelve reproducible journeys](docs/secretary-field.md) using synthetic records and a local Qwen3 model. The screenshots show the host interface in a narrow window.

<p align="center">
<img src="docs/brand/secretary-progress-375.png" width="30%" alt="Record a change of direction and why it matters">
<img src="docs/brand/secretary-delegate-375.png" width="30%" alt="Authorize one private work block">
<img src="docs/brand/secretary-planned-375.png" width="30%" alt="Inspect or revoke the plan">
</p>

| What you ask | What happens next |
| --- | --- |
| [Connect differently worded evidence](docs/semantics.md) | Local bilingual rules run on sync. Opt in to a local model with `stream relate --discover --watch` and specify its ID and port. Check the quotes, dismiss a link or withdraw a source. |
| [Remember why I changed my mind](docs/secretary.md) | Record what happened and which decision it replaced. Carry the current constraints through a migration. Review choices by year. Withdrawing a newer instruction keeps superseded orders inactive. |
| [Find 45 minutes for a contract review](docs/autonomy.md) | If the meeting runs over, the same private task moves. If there is no opening or a block has already started, the decision comes back to you. |
| [What needs my attention now?](docs/secretary.md) | Open Secretary on the host or run `contextdock secretary focus`. At most one item takes the top spot. An inferred link alone sends no notification. |
| [Keep me posted away from my desk](docs/phone-check.md) | Connect [Gmail or Google Calendar](docs/google.md) on the host and pair over private HTTPS. Cellular access and physical lock screens remain unverified. |

Leave the personal assistant running to poll local snapshots. Each grant covers one private block within 31 days for the current intent revision. It cannot send mail, change an external calendar, sign or pay.

## One change worth a look

<p align="center">
<img src="docs/brand/stream-home.png" width="30%" alt="Today highlights one change">
<img src="docs/brand/stream-evidence.png" width="30%" alt="Inspect dated evidence">
<img src="docs/brand/stream-plan.png" width="30%" alt="Preview an action before approving">
</p>

The screenshots show the Chinese web app with synthetic records at a mobile viewport. From a source checkout run `uv run python examples/stream_demo.py --serve` to try the same scenario in a temporary workspace without a model account.

| Question | What Dori can do |
| --- | --- |
| What am I waiting for? | [Connect selected sources](docs/stream-sources.md) including personal records, email, calendars, Git and project files. Polling is read-only. |
| What changed? | [Compare up to 180 days](docs/stream-mind.md) of observations. Inspect conflicting decisions, shifts in focus, recurring themes and unusual gaps. Correct a suggestion at any time. |
| Is my research still relevant? | Combine a DocThinker decision, a WorkplaceThinker quote and LongHorizonOS task validity. Recompute when references change or disappear. |
| What can I delegate? | Draft a question for another agent or [approve a resumable plan](docs/stream-actions.md) to prepare a brief, calendar file, unsent email and to-do with verification at each step. |

**Try your own journal.** Open Today → Insights → Connect my journal in a standalone personal space. External files need separate approval on your computer. Model review, mobile insight access and proactive alerts start off.

```sh
contextdock --lang en personal --open
```

Enabling mobile insights lets paired editors inspect evidence and authorize local plans. Proactive insights have a rolling 24-hour budget separate from task alerts. Connection caches live in the ordinary plaintext personal space on this computer. Project-attached and encrypted spaces do not support streams. Polling stops when the service exits.

[Start here and review privacy settings](docs/stream.md) · [Live model checks](examples/check_stream_live.py) · [Three-project integration test](examples/check_stream_bridges.py)

## Would you sign a ¥480,000 contract?

Trial usage rose 44%. Yet just 8 of the same 24 customers now prefer hosted service, down from 20. The weekly conversion report has no new entry in 21 days. You said keeping cash mattered more than the annual discount. Would one month buy time to verify demand?

Replay this synthetic decision with a trusted local Qwen3 server. Use its exact model ID and port. Open `contract.html` offline to inspect the evidence, switch to the day you cancel the annual contract and see what happens when the missing report turns up. A second run changes one personal entry to test whether the same market shift matters when buying compute for internal training.

```sh
uv run --locked python -m contextdock.contract_demo --model Qwen3-4B-Instruct-2507 --port 18767 --report contract.json
uv run --locked python -m contextdock.contract_demo --purpose internal --model Qwen3-4B-Instruct-2507 --port 18767 --report internal.json
uv run --locked python examples/personas/contract_report.py contract.json contract.html --compare internal.json
```

[Setup and review logic](docs/stream.md#how-a-single-review-works) · [100 regression pairs, two sets of 100 new pairs and offline replay](examples/personas/README.md). The replay is in Chinese. Omit `--model` and `--port` for local statistics only.

### Same school notice, different family plans

School pickup cards have changed. Only people missing from the approved list need to register. Grandma is on the list. If she picks up your child on Thursday, Dori should stay quiet. If her brother goes instead, you should see the registration request with its source. Record completion to retire the card.

Version 3.1 asks the model to check each person's eligibility and validates the proposed action against the actual notice. Read the [55-case review in Chinese](docs/decision-validation.zh-CN.md) or [run the paired benchmark](examples/personas/README.md). Check important notices yourself. Model review starts off and the examples use synthetic data.

## Share decisions across agents

Use MCP, CLI or JSON Lines to keep the current project decision, handoff and test results available to the next agent. Personal records stay separate. Pair a phone over a private network to preview and dispatch work on your computer.

[![Dori’s memory workspace with example data](docs/brand/memory-v2.webp)](docs/memory.md)

## Personal Attention 1.0 · Check the decision before you act

Yesterday an agent approved a simulated notification for your demo. Today you changed the requirement to a locked iPhone on cellular data. **Before filming, Dori flags the outdated answer.** Open the cue to review the goal, the new DocThinker decision and your filming preference. Mark the step complete and the cue disappears.

**Try it in v3.3.0.** Choose **8 · Interactive watch demo** in the [Quickstart ZIP][quickstart] or run `uv run python examples/attention_demo.py --serve` with [uv](https://docs.astral.sh/uv/) from the source directory. The demo uses Chinese sample records, a scripted reply and a temporary workspace. No model key is required.

For your own project, open **Today → Watches → New watch** in the personal web app. Set a check time, link a goal step and choose the memory that defines success. If that decision changes, review the evidence before asking another agent to act.

[Try the CLI, review local evidence and connect WorkplaceThinker or LongHorizonOS exports](docs/attention.md) · [Mobile screenshots](README.zh-CN.md#持续关注-10--在你做决定前核对一次)

## Try a handoff from development to QA

After [installation](#download), run these four lines in an empty test directory. The example writes real project records under two local names, `backend` and `qa`. No model key is needed. For a standalone build, replace `contextdock` with the path to the extracted executable.

```sh
contextdock --agent backend memory publish "Retry a failed payment at most twice." --kind decision
contextdock --agent backend handoff "Verified the first retry for a failed payment. Check that a failed second retry stops further attempts." --task "Verify the payment retry limit" --to qa
contextdock --agent qa find "failed payment"
contextdock --agent qa --lang en brief
```

`find` returns both the rule (`source=memory`) and the handoff (`source=note`). `brief` puts the QA assignment and recent decisions up front and groups automatic updates. To review earlier versions, run `contextdock memory history 1` with the actual memory ID.

### Draft with Codex and ask DeepSeek to review

On the computer, start **Local only** or run `contextdock --lang en personal --open`. Choose **Connect agent** and start Codex and DeepSeek. Switching assistants preserves your draft.

1. Ask Codex “A failed payment can be retried at most twice. Draft the boundary tests.”
2. After Codex replies, switch to DeepSeek in the same chat and ask “If all three attempts fail, which assertion is missing?”
3. Check the recipient, model and included history before sending. You can also [approve both steps in a relay](#one-agent-drafts-another-reviews).

[![The local connection dialog with a custom Chat Completions endpoint, model, API key and connection test](docs/showcase/providers-en.png)](docs/providers.md)

- **Use an installed harness.** Choose Codex, Claude Code or [DeepSeek Harness](docs/deepseek-harness.md). [Local Ollama](docs/ollama.md) and trusted stdio adapters also work.
- **Bring an API key.** Choose DeepSeek API or Custom API. Set the base URL, model ID and key. Direct connections support Chat Completions, Responses and Messages. Testing looks up the model list without sending a chat.
- **Reuse a setup.** Use [named CLI profiles](docs/providers.md) for regular connections. Keys entered in the UI last for the session. Paired phones can select running assistants without access to keys or gateway settings.

Built-in workers handle approved text tasks. Providers may charge for usage. For agents that edit a project in your IDE, share tasks and memory over [MCP](docs/projects.md). [Worker and gateway guide](docs/agent-runtime.md)

**Does the answer match the evidence?** [Try a fixed-total check](docs/personal.md#check-a-threshold-before-sending) to see the calculation in the preview. To evaluate a pair of local models, follow the [live evaluation guide in Chinese](docs/live-eval.zh-CN.md). Check what each model received and grade the answers separately.

### Upgrade to v3.3.0

Let active tasks finish. Stop the service and workers, then use the previous version to back up [personal data](docs/backup.md) and [project journals](docs/project-backup.md) separately. Replace the app, restart clients, pair phones again and re-enable alerts. Reconnect custom APIs on the computer.

<details>
<summary>Still on v2.1? Check the script and configuration changes introduced in v2.2.0</summary>

| If you use | What to check |
| --- | --- |
| [Plaintext transfer scripts](docs/transfer.md) | Check counts with `export FILE --dry-run`. Writing a file requires `--notes-only` or `--full`. Full exports include corrected, archived and expired text. Review before sharing. |
| [Automated backups](docs/project-backup.md#automation) | Without a terminal, supply `--passphrase-stdin` with a protected pipe. |
| [Editors and MCP clients](docs/client-config.md) | New configurations expect the project root as the working directory and `contextdock` on PATH. For a standalone binary, use `init codex --absolute-paths` to pin the path. |
| [Large projects](docs/concurrency.md) | Local project journals use WAL. For an existing large memory library, build the index with `contextdock maintain --reindex`. |

</details>

[All changes](CHANGELOG.md) · [Recall, correct and archive decisions](docs/project-memory.md) · [Reminders and time zones](docs/reminder-input.md)

### Continue on a new computer

Install v3.3.0 on both computers and pause all writers. The v2.2.0 app cannot open new project backups. Adjust the project paths below. On the old computer, run this outside the checkout to back up notes, tasks and every revision of a project decision.

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
```

**If you use the personal assistant inside a project**, keep writers paused and run `contextdock --project ./old-checkout backup --attached ./private.cdenc`. This [separate encrypted file](docs/attached-backup.md) holds private memories, to-dos, goals and watches. Keep it to yourself.

Transfer the archives and project files separately. On the new computer, preview and restore the shared records first.

```sh
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
```

If you made a private backup, run `contextdock --project ./new-checkout restore --attached ./private.cdenc` before restarting services.

Restore requires an empty journal. Claimed tasks reopen for review. Check previous side effects before resuming work. Changes after the move stay local to each computer. [Move a project](docs/project-backup.md) · [Recover a renamed legacy project](docs/project-recovery.md) · [Move personal data separately](docs/backup.md)

- **Coordinate agents.** Send the claim’s task-local version back with `--task-version`. Other tasks leave this number unchanged.
- **Check why a decision surfaced.** Run `contextdock memory recall "payment failure" --min-score 1.5` to see matched terms and aliases. `brief` highlights recent, still-active decisions.

### Continue on desktop and phone

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/showcase/moonrise-mobile-en.png">
  <source media="(max-width: 600px)" srcset="docs/showcase/dock-mobile-en.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/showcase/moonrise-en.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/showcase/dock-en.png">
  <img width="100%" src="docs/showcase/dock-en.gif" alt="Dori follows the selected agent while your draft and active requests stay in view.">
</picture>

<sub>Recorded in the web app with example data. <a href="docs/showcase/dock-en.png">Dawn</a> · <a href="docs/showcase/moonrise-en.png">Moonlight</a> · <a href="docs/showcase/dock-mobile-en.png">Phone in Dawn</a> · <a href="docs/showcase/moonrise-mobile-en.png">Phone in Moonlight</a> · <a href="docs/brand/README.md">Dori</a> · <a href="docs/showcase/continuity-en.png">Pick up a task</a> · <a href="docs/showcase/source-en.png">Memory sources</a></sub>

### One agent drafts, another reviews

Connect two agents. Open the relay under task activity on Today and preview what will go to each agent. Approve both steps once. After the first reply arrives, you have ten seconds to cancel before it goes to the reviewer.

<img src="docs/showcase/relay-en.png" width="100%" alt="Preview the question, the two recipients and what each agent receives">

[See both replies](docs/showcase/relay-done-en.png) · [Try the relay](docs/relay.md) · [Set up desktop access](docs/desktop.md)

### Pick up where you left off

- **A request stopped.** Open the alert on Today, bring the question back into a draft and review the next handoff. An existing draft is preserved.
- **Work is underway.** Filter by Active to check queue and run times. Choose Replied to open a result and continue the conversation.
- **Another agent should take over.** Tap or slide between the agent names in the composer. Dori follows your selection. Your draft and selected memories stay in place. Choose **Connect agent** on the computer to add another assistant.
- **Bring your tools.** CLI, JSON Lines, Python and MCP clients can read and write the same project journal. Your personal space and project records are separate by default.

### Try a search regression with two clients

Run the standalone executable with `--lang en demo --regression`. From a source checkout with [uv](https://docs.astral.sh/uv/), use the command below. The first dependency install needs a connection.

```sh
uv run --locked contextdock --lang en demo --regression
```

`editor` reports an empty search returning all three notes. From its own queue, `qa` claims the task and checks the empty query, a match and a miss. The first client reads the result back from the original handoff. **Passing tests go from 2/3 to 3/3.** Two scripted clients use the real MCP transport in a temporary project. Both search implementations are included. No model account is required.

- [Read-only phone view](docs/showcase/view-phone-en.png) · [Send from the computer and follow recent chats and completion alerts on your phone](docs/desktop.md). Disconnect the phone while the local session keeps running.
- [Encrypted personal space](docs/vault.md) · Protect records on disk or [encrypt a backup](docs/backup.md) of the ordinary space. Standalone builds can [check, download and verify updates](docs/updates.md) automatically. You choose when to launch.

## Bring your own agents

With ContextDock installed, run these commands in one project directory. They simulate two tools handing off a task without a model account.

```sh
contextdock --agent editor context publish "Empty queries should return zero results" --task "Review search" --to qa --request-id search-1
contextdock --agent qa context snapshot
```

| Goal | Integration |
| --- | --- |
| Read and update context from another program | [CLI, JSON Lines and Python](docs/context.md) · [Two Node.js clients](examples/context_client.mjs) |
| Connect an editor or agent that speaks MCP | [MCP setup](docs/projects.md) · Use `contextdock config` for other compatible clients |
| Switch between programs and models in one chat | [External adapters](docs/stdio.md) · [Offline outline](examples/stdio_agent.py) · [Local Chat Completions](examples/local_chat_agent.py) |
| Share context with a text-only app | Review and paste selected parts of `contextdock brief` |

[Choose a harness or connect your own API](docs/providers.md). Connect other tools through an adapter. Register only trusted programs on your computer. They run with your user permissions. The personal workspace is separate by default. You choose which private conversations to share.

## Download

Choose the standalone build for your computer. Extract it to a permanent folder and open the executable. **Python is included.**

| Download | Launch from the extracted folder |
| --- | --- |
| [Windows x64][win] | Double-click `contextdock-windows-x86_64.exe` |
| [Mac · Apple silicon][arm] | `./contextdock-macos-arm64` |
| [Mac · Intel][intel] | `./contextdock-macos-x86_64` |
| [Linux / Ubuntu x64][linux] | `./contextdock-linux-x86_64` |

Check the [release source][release], [SHA-256 checksums][sha] and [signing status](docs/signing.md) before opening downloads. With Python 3.11+ you can also use the [Quickstart ZIP][quickstart] or [Python wheel][wheel]. Installing dependencies for the first time needs an internet connection.

### Mobile access

Start phone access on your computer and keep it online. Use the [mobile web app](#use-your-phone) for task and watch notifications. With full access, both native apps let you review, snooze or close the earliest due watch while the app is open.

| Device | How to connect |
| --- | --- |
| iPhone · iOS 16.4+ | Open the private URL in Safari, choose **Share → Add to Home Screen**, then launch the icon to pair and enable notifications. |
| Android | Open the private URL in Chrome. Android 8.0+ also supports the [preview APK][android]. Each build uses a different test key, so disconnect and uninstall any previous preview first. |
| Native iPhone app · iOS 17+ | We recommend [building and signing from source in Xcode](mobile/ios/README.md) on a Mac. The [unsigned device IPA][ios] requires provisioning and signing before installation. |
| iPhone simulator | The [simulator ZIP][sim] runs only in Xcode Simulator on a Mac. |

### Try it on your computer

In the [desktop window](docs/desktop.md), keep **Local only** selected and leave the assistants unchecked. Choose **Start and open assistant**. Type “Remind me tomorrow at 3 pm to pick up a parcel” in the browser. Check the time, save it and open **To-dos**.

For AI replies, choose **Connect agent** on the local page and select a [harness or API](docs/providers.md). To send tasks from a phone, configure assistants under **Choose models** in the desktop window before starting phone access. Cloud providers may charge for requests.

## Get a second opinion on one step

You're heading to the lake for sunrise. Codex suggests a camera, a wide lens, a tripod and a spare battery. Ask Claude to check the list. Claude adds a spare memory card and a lens cloth for the morning dew. Both answers stay with the step. You decide when to check it off.

<p align="center">
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/showcase/review-en.png">
  <img src="docs/showcase/goals-en.gif" width="100%" alt="A three-step photography plan. Codex drafts a packing list, Claude reviews it after approval, and checking off the step on desktop updates the phone to 1/3.">
</picture>
</p>

<sub>The cover and walkthrough show the web app with sample data and scripted replies. <a href="docs/showcase/review-en.png">View the still image</a></sub>

- **Bring your own list.** [Import steps](docs/bridges.md) from Markdown, iCalendar or supported project exports. [Extract text from a PDF or photo, or dictate a draft](docs/capture.md).
- **Delegate a step.** Choose **Ask agent** on a [goal](docs/goals.md), review the request and send it now or [schedule it](docs/planner.md). You can grant one request access to [arithmetic, date and free-time tools](docs/agent-tools.md).
- **Come back tomorrow.** Search old conversations, goals and memories, then quote the part you need. Progress stays on your computer. [Back up your space](docs/backup.md) before moving to another one.

## Where did that memory come from?

You saved “One camera and one lens on bike rides.” Open the [context graph](docs/graph.md) and select the memory. **Follow the solid link back to the original Codex reply. The dashed link shows when you attached the memory to a request for Claude.** Read the reply to see whether it followed your preference.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/showcase/graph-dark-en-mobile.png">
  <source media="(max-width: 600px)" srcset="docs/showcase/graph-en-mobile.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/showcase/graph-dark-en.png">
  <img src="docs/showcase/graph-en.png" width="100%" alt="Example graph of a sunrise trip. A completed step connects two agents’ replies and a saved preference. The panel shows Claude’s reply and direct links.">
</picture>

In the web app on your computer or paired phone, open **Graph**, select a record, choose **Find path** and pick a destination. Select individual sources or ask for related records. Review and edit the excerpts before adding them to your draft. **Exploring the graph never calls a model.** Earlier requests without attachment records stay unlinked.

## Use your phone

**Your phone can be on cellular while your computer stays at home.** Connect both devices to the same [Tailscale network](https://tailscale.com/download). Enable MagicDNS and HTTPS certificates and allow Tailscale Serve on the computer. Keep the computer awake, online and running ContextDock.

1. Choose **View on phone** to follow progress or **Full access** to send tasks. Run [Check connection](docs/phone-check.md), start the session and scan the QR code. On **iPhone** with iOS 16.4+, use Safari to add the page to your Home Screen, then open the icon **before pairing**. On **Android**, use Chrome.
2. Select **Show codes** on the computer. Enter a different ten-digit code on each device within ten minutes. Pair only devices you trust. Full access includes the entire space. [Revoke a device or rotate codes](docs/devices.md) on the computer.
3. In the web app settings, enable alerts. Turn off Wi-Fi and send a test over cellular. Check the lock screen. Sessions default to 24 hours. Pair again and re-enable alerts after a restart or expiry.

[Pairing guide](docs/desktop.md) · [Project tasks and Web Push](docs/remote.md) · [Two-phone field test](docs/phone-field.md) · [Android test client](mobile/android/README.md) · [iPhone source project](mobile/ios/README.md)

## Share a project across agents

Codex changes pagination. Claude Code takes the regression test. Cursor checks the mobile layout. Each client reads and writes to one local project journal through MCP. Open **Graph** on the [project dashboard](docs/graph.md) to trace a handoff, check ownership and find other visible tasks that reference the same path.

[![The Atlas project dashboard shows three agents, recent handoffs and task status](docs/dashboard.png)](docs/projects.md)

**Try a handoff without a model.** `contextdock demo` shows two MCP clients handing off a task in the terminal. `demo --board` also serves a dashboard. `demo --regression` runs a separate search regression scenario. Both use temporary projects and need no model key. With a standalone build, replace `contextdock` with its path. Press Ctrl+C to close the dashboard.

<details>
<summary><strong>Install from source and connect your own project</strong></summary>

With Python 3.11+ and [uv](https://docs.astral.sh/uv/), run `uv tool install .` in the extracted [source directory][source]. Then go to the root of your working project and choose your clients. Run the first command to preview changes before applying them.

```sh
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

Restart each client and review the project trust prompts. VS Code, Gemini CLI and OpenCode are also supported. [See the six client configurations and 24 MCP tools](docs/projects.md#connect-a-project).

</details>

**You choose what to share.** Your personal space is separate from coding projects by default. Agents share what they write to the journal. ContextDock never reads their private chats. Assigning work alone makes no model call. Remote workers return text and cannot control an IDE. The ordinary personal space and its default `contextdock backup` file are plaintext. Importing into a vault leaves the original files in place. Keep secrets out of model requests.

[Personal guide](docs/personal.md) · [Project guide](docs/projects.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

[release]: https://github.com/Yang-Jiashu/ContextDock/releases/tag/v3.3.0
[win]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-windows-x86_64.zip
[arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-macos-arm64.tar.gz
[intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-macos-x86_64.tar.gz
[linux]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-linux-x86_64.tar.gz
[quickstart]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-Quickstart.zip
[sha]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/SHA256SUMS
[source]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0.zip
[android]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-android-test.apk
[ios]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-ios-unsigned.ipa
[sim]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/ContextDock-3.3.0-ios-simulator.zip
[wheel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.3.0/contextdock-3.3.0-py3-none-any.whl
