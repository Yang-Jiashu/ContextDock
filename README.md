# ContextDock

**A personal agent for your computer and phone. Turn a goal into steps, ask Codex, Claude or Ollama for help and keep track of the results.**

[中文说明](README.zh-CN.md) · [Personal guide](docs/personal.md) · [Project dashboard](#use-your-phone) · [What's new in 1.0.0](CHANGELOG.md) · [Apache 2.0](LICENSE)

[**Download 1.0.0**](https://github.com/Yang-Jiashu/ContextDock/releases/tag/v1.0.0) · [Pair a phone and test alerts](docs/remote.md) · [Goals and second opinions](docs/goals.md)

Choose your computer in the release downloads or use the [Quickstart ZIP](https://github.com/Yang-Jiashu/ContextDock/releases/download/v1.0.0/ContextDock-1.0.0-Quickstart.zip) with Python 3.11+. Pair your iPhone or Android browser from the computer.

## Try 1.0 in a minute

Open **Goals → New goal → Prepare a trip**. Review the steps before saving. A connected phone sees the same list. With a worker online, select **Ask agent** on a step. Inspect the response and ask another worker for a second review before marking the step complete.

<p>
  <img src="docs/goal-today-zh.png" width="240" alt="Today's next step">
  <img src="docs/goal-phone-zh.png" width="240" alt="An example trip with three steps">
  <img src="docs/goal-results-zh.png" width="240" alt="Results from two simulated workers">
</p>

These browser screenshots use sample data and scripted replies.

- [Import a checklist](docs/bridges.md) from Markdown, iCalendar or supported fields of LongHorizonOS, DocThinker and WorkplaceThinker JSON. Search personal records and quote a result in a new draft.
- In the web preview, optionally [allow local tools](docs/agent-tools.md) for arithmetic, date offsets and free time slots. One approval permits up to three requests to the same model. Charges may apply.
- [Track progress](docs/goals.md) across sessions. [Move your private space](docs/backup.md) to a new computer using a local, unencrypted snapshot. Protect that file.

## More ways to work

- Start and stop the personal service in a [desktop window](docs/desktop.md). Choose Codex, Claude or a [local Ollama model](docs/ollama.md).
- On the web, [dictate or extract text](docs/capture.md) from documents and images, check the exact message and [send it later](docs/planner.md). Turn an answer into a to-do, open an email draft or share via the system menu. Export timed to-dos to a calendar.
- Pair a phone over private HTTPS, including over cellular. Both major platforms can use the web app with Web Push. The [Android test client](mobile/android/README.md) and [iPhone source project](mobile/ios/README.md) implement a subset of web features.

## Start on your computer

With the Quickstart ZIP and Python 3.11 or later, extract everything and start the launcher for your operating system. Choose local, phone or desktop mode, then optional AI providers. The first run downloads dependencies. [Launcher guide](packaging/quickstart/README.md#english)

To install from source, follow the steps below.


On Windows, macOS or Linux, install Python 3.11+ and [uv](https://docs.astral.sh/uv/). Open a terminal in the extracted source directory. Run the first command once to install, then use the second to start ContextDock.

```sh
uv tool install .
contextdock personal --open
```

Keep the terminal open. If the browser does not open, use the one-time link in the terminal on this computer. Keep that link private. To upgrade an existing uv install, use `uv tool install --force .`. [Other installation methods and backup](docs/personal.md)

**Without a model** · Try “Remember I prefer short answers”, “Remind me tomorrow at 3 pm to pick up a parcel” or “What do I have today?” Local rules turn familiar phrases into drafts for you to review. AI replies require a connected model.

**Continue with another AI** · Install and sign in to Codex CLI and Claude Code on the computer. Press Ctrl+C to stop the previous command and start again below. Remove either `--worker` pair if you only use one model.

```sh
contextdock personal --worker codex --worker claude
```

Choose a model, select any memories to share and review which recent exchanges and new text will be sent. Confirm to send. Choose another model for the next turn. Workers give text replies and model usage may incur fees.

## Continue on your phone

Connect the phone and computer to the same [Tailscale network](https://tailscale.com/download). Enable MagicDNS and HTTPS certificates. Run the command below on the computer and keep it awake. Omit both `--worker` pairs if you just want to-dos and memories.

```sh
contextdock personal --remote --worker codex --worker claude
```

Scan the QR code. For iPhone notifications on iOS 16.4+, add the page to the Home Screen in Safari and open the icon before pairing. On Android use Chrome. Enter a one-time code from the computer, then enable and test alerts on the page. [Phone setup and alerts](docs/personal.md#pair-a-phone-and-enable-alerts)

**Pair only your own trusted devices.** Your personal space is separate from the current project by default. Every paired device can view and edit personal data in the space. If you explicitly select an existing project with the global `--project` option, confirmed messages and copies of selected memories enter the shared handoff and task history. Deleting a memory leaves historical copies intact. [Who can see your data](docs/personal.md#who-can-see-your-data)

## Use your phone

For a coding project, the original `remote`, `phone`, `board` and MCP interfaces remain available. To see the dashboard for the current space, open `/board` at the same address as the personal page. To try two-agent handoffs without a model, run `contextdock demo` to create a temporary project or open the [interactive example](docs/index.html).

**Your phone can use cellular data or a different Wi-Fi network.** The computer serves the project through a private Tailscale network. For a short session at home, see [Pair on the same Wi-Fi](#pair-on-the-same-wi-fi).

1. [Install Tailscale](https://tailscale.com/download) on both devices, sign in to the same tailnet and stay connected. Enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). Issuing a certificate puts the computer's DNS name in public certificate logs.
2. **Start the dashboard and two text workers with one command.** Install and sign in to Codex CLI and Claude Code on the computer first. Run this in the working project directory and keep the terminal open.

   ```sh
   contextdock remote --edit --worker codex --worker claude
   ```

   Omit either `--worker` pair to use just one model. For task management alone, run `contextdock remote --edit`. For read-only access and notifications, run `contextdock remote`. Stopping the service stops the workers it started.

3. Scan the URL in the terminal. **iPhone** alerts require iOS 16.4 or newer. In Safari, tap **Share → Add to Home Screen**, then open the icon before pairing. **Android** users can open the URL in Chrome or install the web app first.
4. Within ten minutes of startup, enter a different 10-digit code from the terminal on each phone. Tap **Pair this device**. Under **Task completion alerts**, tap **Enable**, grant permission and tap **Test** to check delivery.

**Manage agents** · Tap an agent card to filter activity. Tap **Handoff** to send a message with an optional follow-up task. In **Tasks**, use **Assign** or **Reassign** on open work. All phones with edit access share the `phone` label. Pair only trusted devices. Cookies are shared across HTTPS ports on the same hostname, so keep untrusted services off that hostname.

**Hand off a result** · Open a completion alert, tap **Hand off result**, review the draft and select the next agent. Sending the handoff does not start a model call.

**Request a model response** · Assignment only changes the intended recipient. With the workers above running, assign an open task to `codex` marked **Worker active**. Tap **Run with codex**, review the payload and tap **Confirm dispatch**. Model usage may incur fees. The worker cannot control an open IDE or edit code. [Set up multiple workers and review data sharing](docs/remote.md#use-two-workers).

**Alerts and expiry** · Once enabled, Web Push can deliver task IDs and completion status even when the page is closed. Delivery depends on OS permissions and the push service. The default session allows two devices and lasts 24 hours from startup. After a server restart, pair again and re-enable alerts.

## Pair on the same Wi-Fi

For a short local project session, skip Tailscale and use `phone`. For project reassignment, worker dispatch and push alerts, use `remote`.

1. Connect both devices to the **same trusted private Wi-Fi**. The default HTTP connection sends credentials and project data in plaintext. Avoid public networks and port forwarding.
2. On the computer, open the project directory and run `contextdock phone` for read-only access.
3. Within five minutes, scan the terminal QR code with your phone or open the printed link. Keep both private. Each link pairs one browser once.

**To edit from your phone**, stop the command with Ctrl+C, run `contextdock phone --edit` and scan the new code. Send a handoff to an agent, optionally attach a follow-up task, or claim open work. You can finish or release tasks owned by `phone`. All phone sessions use this same label, including across restarts. Only grant editing to someone you trust with those tasks.

- **Session** · Access lasts 30 minutes from startup. Set `--minutes` to 5–240. Refreshing the same tab can reuse the session via `sessionStorage`. Tap **Disconnect** to revoke access or stop the command with Ctrl+C. Restart it for a new code.
- **Connection** · If the QR code points to the wrong adapter, use `contextdock phone --host 192.168.1.15 --port 0` with the computer's actual private IPv4 address (RFC 1918). Port 0 selects a free port. Check that the network allows devices to reach each other. The regular `contextdock board` stays read-only and accessible only on the computer.
- **HTTPS** · Add `--cert cert.pem --key key.pem` to use a certificate trusted by the phone. Its subject alternative names must include the computer's selected IP address.

## Connect a project

![Example handoff between three agents in the local dashboard](docs/dashboard.png)

From the **root of your working project**, choose your clients. Preview the changes, apply them and verify local settings.

```sh
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

| Client | Name for init | MCP configuration | Optional instructions |
| --- | --- | --- | --- |
| Codex | `codex` | `.codex/config.toml` | `AGENTS.md` |
| Claude Code | `claude` | `.mcp.json` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/mcp.json` | `.cursor/rules/contextdock.mdc` |
| VS Code editor-managed MCP | `vscode` | `.vscode/mcp.json` | `.github/copilot-instructions.md` |
| Gemini CLI | `gemini` | `.gemini/settings.json` | `GEMINI.md` |
| OpenCode | `opencode` | `opencode.json` | `AGENTS.md` |

Restart the clients and review project trust prompts. Check `codex mcp list` in a trusted project or `claude mcp list` after approving the project server. `doctor` checks local configuration, instruction versions and database health. A client must still connect and call the tools. ContextDock never reads private chats or copies code across worktrees.

- Omit `--instructions` to leave rule files alone. On upgrade, repeat the preview and initialization commands to update unmodified 0.1 and 0.2 instruction blocks. Review `preserved_instructions` for customized blocks.
- Disabled servers stay disabled. Conflicting definitions, JSON comments, trailing commas and `opencode.jsonc` require manual review. OpenCode uses `mcp.servers` for new configs and keeps existing v1 server maps. Review machine-specific paths before committing.
- For another MCP client, run `contextdock --agent reviewer config` to print the executable and arguments, or use `contextdock --project /path/to/project --agent reviewer serve` over stdio.

## Hand off a change

**Ask Codex** to “Use ContextDock to hand off the pagination change to claude. Include the branch, files, checks and remaining risk. Create a follow-up task for the missing regression test.”

**Ask Claude Code** to “Read the ContextDock brief, check the current branch and claim the test task. Run the test and finish the task with the result.”

You can do this from the terminal too. These commands create real journal entries in the selected project.

```sh
contextdock --agent codex handoff "Cursor pagination is ready. Check page two." --to claude --file api/search.py --file tests/test_search.py --task "Test page two" --request-id pagination-01
contextdock --agent claude brief --max-chars 1200
contextdock task list --status open --to claude
contextdock conflicts api/search.py tests/test_search.py
```

Use the returned **task ID** in place of `1`. Run the actual check before recording its result.

```sh
contextdock show task 1
contextdock --agent claude task claim 1
contextdock task list --owner claude
contextdock --agent claude task finish 1 "Page two has no duplicate IDs."
```

- Resume with `contextdock show task 1` for the original handoff, current task state and file conflicts. Notes have their own IDs. Use `contextdock show note 1` to look one up.
- A handoff and its optional task are saved together. `--to` indicates the intended recipient. Anyone in the project can read the message and claim an open task. For a standalone task, use `contextdock task create "Review pagination" --file api/search.py --to reviewer --request-id review-01`. Reuse an ID only to retry the same request as the same agent.
- A claim fails if another claimed task lists the same normalized path. This check covers declared paths only. It does not lock files. Coordinate before using `task claim 1 --allow-overlap`. The owner can release unfinished work with `task release 1`. Give concurrent sessions distinct agent names.
- Search for the example with `contextdock search "page cursor" --all-words --kind handoff --from codex --to claude --file api/search.py`. Without `--all-words`, the query is a literal substring.

## Follow project activity

```sh
contextdock checkpoint --dry-run
contextdock checkpoint
contextdock watch --interval 5
```

Checkpoints use Git status metadata. The first clean scan sets a baseline. Later changes to the branch, commit or tracked path statuses generate progress notes. Up to 20 paths appear per note. The scan omits untracked files, submodule changes, hidden paths and some sensitive names. It stores no diffs or file contents. Editing a file that stays modified may leave the status unchanged. Review the preview before sharing branch names and paths.

`watch` runs in the foreground until Ctrl+C. In another terminal, run `contextdock board` for a read-only dashboard at the printed loopback address, usually <http://127.0.0.1:8765/>. Use `--port 0` for a free port. The board loads up to 300 notes and 500 tasks. It highlights overlaps among loaded tasks. Closing it leaves the journal available.

## Move notes between machines

```sh
contextdock export switch.contextdock.json --dry-run
contextdock export switch.contextdock.json
```

The preview reports flagged note IDs and reasons. A normal export stops on flagged entries. To deliberately omit them, preview `contextdock export switch.contextdock.json --dry-run --skip-unsafe`, then remove `--dry-run`. Review the plaintext snapshot before transferring it. Choose a new file on a filesystem that supports hard links. Limits are 10 MiB and 10,000 notes.

On the receiving machine, run these commands from the destination project.

```sh
contextdock import switch.contextdock.json --dry-run
contextdock import switch.contextdock.json
```

Imports preserve provenance and skip duplicates. Task events arrive as historical notes. Active tasks, ownership and code stay on the original machine. Repeat the transfer for future updates.

## MCP reference · 14 tools

| Tool | Purpose |
| --- | --- |
| `context_brief` | Read a Markdown summary, default 4,000 characters, range 500–32,000 |
| `context_read` | Read recent activity and tasks, or pass `after` to fetch changes in order |
| `context_get` | Look up a `record_type` (`task` or `note`) by `record_id` with its linked handoff or task and overlapping claims |
| `context_wait` | Wait up to 30 seconds for an update after a revision |
| `context_search` | Search with `query`, optional `kind`, `agent`, `to_agent`, `file` and `match_all` |
| `context_write` | Record a decision, progress update, blocker, handoff or note |
| `context_handoff` | Send `body` with optional `to_agent`, `files`, `task_title` and `request_id` |
| `context_checkpoint` | Preview Git status with `dry_run=true` or record a change |
| `task_create` | Open a task with `title` and optional `files`, `to_agent` and `request_id` |
| `task_list` | Filter by `status`, `owner` or `to_agent` |
| `task_conflicts` | Find claimed tasks sharing paths in `files` |
| `task_claim` | Claim by `task_id`, with `allow_overlap=false` by default |
| `task_release` | Return a task you own to the pool |
| `task_finish` | Close your task with a result summary |

The resource `contextdock://project/brief` returns a JSON snapshot. `context_read` defaults to 20 recent notes. Use `next_after` for incremental reads and continue while `has_more` is true. Start at `after=0` for full history. Search and task lists paginate using `next_before`. Page sizes are 1–50. Notes accept 4,000 characters and up to 20 project-relative file references.

## Storage and trust

- Run `contextdock info` to locate the SQLite journal under `~/.contextdock/`. Git subdirectories and linked worktrees share the main checkout identity. Independent clones normally have separate journals. Without Git, select the same directory for each client.
- For separate storage, set `CONTEXTDOCK_HOME` or use `--home /absolute/path` before the command during setup and later use. Export before moving a checkout. Stop clients before backing up the database.
- Use a trusted local account. Labels do not authenticate participants. Storage and exports are plaintext. Local processes can reach a running dashboard. Keep secrets out of notes and check shared claims before acting. Pattern checks can miss sensitive content. Client reads may reach a model provider.
- To disconnect an MCP client, remove its `contextdock` entry and any marked instruction block. Uninstalling the package leaves the database in place.

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and the optional real Codex check. Project code uses the [Apache License 2.0](LICENSE). Dependencies have their own licenses.
