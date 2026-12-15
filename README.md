<p align="center">
  <strong><a href="README.zh-CN.md">简体中文</a></strong> · <a href="#download">Download v2.2.0</a> · <a href="docs/graph.md">Graph</a> · <a href="#use-your-phone">Phone</a> · <a href="docs/projects.md">MCP</a>
</p>

<h1 align="center"><img src="src/contextdock/icon-192.png" width="36" alt=""> ContextDock</h1>
<p align="center"><strong>Change agents. Keep the decisions.</strong></p>

The developer changed the payment retry limit to two. QA is still testing for three. **ContextDock** keeps the decision, the test results and the next task together, so a new agent can check the current rule and trace who changed it.

Dori keeps personal memories on your computer. Different agents can work from the same project through MCP, the CLI or JSON Lines. With a private network and your computer online, you can review handoffs, dispatch tasks and receive completion alerts on your phone.

[Download v2.2.0][release] · [Pair a phone](docs/phone-check.md) · [Long-term memory](docs/memory.md) · [Connect DocThinker](docs/docthinker.md) · [24 MCP tools](docs/projects.md#24-mcp-tools)

[![Dori’s memory workspace with example data](docs/brand/memory-v2.webp)](docs/memory.md)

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

Ask Codex to draft tests for the retry decision. In the same chat, switch to DeepSeek and ask “If the payment fails three times, which assertion is missing?” Review the destination and included history before sending. To approve both steps together, use the two-agent relay.

**Available on the main branch, ahead of the v2.2.0 downloads.** Run `uv run contextdock --lang en personal --open` in this repository. Choose **Connect an agent**. You can start several assistants and keep your draft when you switch.

[![The local connection dialog with a custom Chat Completions endpoint, model, API key and connection test](docs/showcase/providers-en.png)](docs/providers.md)

- **Use an installed harness.** Choose Codex, Claude Code or [DeepSeek Harness](docs/deepseek-harness.md). Local Ollama and trusted stdio adapters also work.
- **Bring an API key.** Choose DeepSeek API or Custom API. Set the base URL, model ID and key. Direct connections support Chat Completions, Responses and Messages. Testing looks up the model list without sending a chat.
- **Reuse a setup.** Use [named CLI profiles](docs/providers.md) for regular connections. Keys entered in the UI last for the session. Paired phones can select running assistants without access to keys or gateway settings.

Built-in workers handle approved text tasks. Providers may charge for usage. For agents that edit a project in your IDE, share tasks and memory over [MCP](docs/projects.md). [Worker and gateway guide](docs/agent-runtime.md)

### Upgrading from v2.1

Back up [personal data](docs/backup.md) and [project journals](docs/project-backup.md) separately. Stop workers before replacing the application, restart clients and reload paired browsers. Existing pinned configurations stay intact.

| If you use | What changes in v2.2.0 |
| --- | --- |
| [Plaintext transfer scripts](docs/transfer.md) | Check counts with `export FILE --dry-run`. Writing a file requires `--notes-only` or `--full`. Full exports include corrected, archived and expired text. Review before sharing. |
| [Automated backups](docs/project-backup.md#automation) | Without a terminal, supply `--passphrase-stdin` with a protected pipe. |
| [Editors and MCP clients](docs/client-config.md) | New configurations expect the project root as the working directory and `contextdock` on PATH. For a standalone binary, use `init codex --absolute-paths` to pin the path. |
| [Large projects](docs/concurrency.md) | Local project journals use WAL. For an existing large memory library, build the index with `contextdock maintain --reindex`. |

[All changes](CHANGELOG.md) · [Recall, correct and archive decisions](docs/project-memory.md) · [Reminders and time zones](docs/reminder-input.md)

### Continue on a new computer

You can move notes, tasks and every revision of a project decision together. Install the new version on both computers and pause writers. Run the first line outside the old checkout. Transfer the archive and source files separately, then run the last two lines on the new computer. Adjust both paths.

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
```

**If you use the personal assistant inside a project**, its private memories and reminders need a separate encrypted file. With both machines running the [updated source](docs/attached-backup.md), save it on the old computer with `contextdock --project ./old-checkout backup --attached ./private.cdenc` while writers are still paused. Restore the shared project first, then the private file before resuming work. The published 2.2.0 downloads lack this option.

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
- **Another agent should take over.** Tap or slide between the agent names in the composer. Dori follows your selection. Your draft and selected memories stay in place. Choose Connect agent for setup instructions when none is online.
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

Check the [release notes][release] for publisher signature and notarization status. Verify the [release source][release] and [SHA-256 checksums][sha]. Already have Python 3.11+? The [Quickstart ZIP][quickstart] downloads dependencies on first use.

**Try it without a model.** In the [desktop window](docs/desktop.md), keep **Local only** selected and leave the assistants unchecked. Choose **Start and open assistant**. Type “Remind me tomorrow at 3 pm to pick up a parcel” in the browser. Check the time, save it and open **To-dos**.

For AI replies, install and sign in to Codex CLI or Claude Code, or set up [a local Ollama model](docs/ollama.md). Stop the service, open **Choose models**, select your assistants and start it again. Cloud models may charge for requests.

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

[Pairing guide](docs/desktop.md) · [Project tasks and Web Push](docs/remote.md) · [Android test client](mobile/android/README.md) · [iPhone source project](mobile/ios/README.md)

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

**You choose what to share.** Your personal space is separate from coding projects by default. Agents share what they write to the journal. ContextDock never reads their private chats. Assigning work alone makes no model call. Remote workers return text and cannot control an IDE. The ordinary space and default CLI backups are plaintext. Importing into a vault leaves the original files in place. Keep secrets out of model requests.

[Personal guide](docs/personal.md) · [Project guide](docs/projects.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

[release]: https://github.com/Yang-Jiashu/ContextDock/releases/tag/v2.2.0
[win]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-windows-x86_64.zip
[arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-macos-arm64.tar.gz
[intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-macos-x86_64.tar.gz
[linux]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-linux-x86_64.tar.gz
[quickstart]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-Quickstart.zip
[sha]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/SHA256SUMS
[source]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0.zip
