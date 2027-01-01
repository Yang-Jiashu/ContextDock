# Shared context for coding projects

[中文说明](projects.zh-CN.md) · [Home](../README.md) · [Remote access and workers](remote.md)

Connect your coding tools to one local project journal. Leave the next agent a short record of the decisions, changed files, checks and unfinished work. A project handoff alone does not dispatch a model.

[Try the demo](#try-a-handoff) · [Connect clients](#connect-a-project) · [Hand off work](#hand-off-a-change) · [Git and dashboard](#follow-project-activity) · [Same Wi-Fi](#pair-on-the-same-wi-fi) · [Transfer notes](#move-notes-between-machines) · [24 MCP tools](#24-mcp-tools) · [Storage and trust](#storage-and-trust)

## Try a handoff

After installing ContextDock, run this command from any directory.

```sh
contextdock demo --board
```

Two local MCP clients run a scripted exchange in a temporary project. The client labeled `codex` opens a task for an empty-input regression test. The client labeled `claude` reads the handoff, claims the task and records a sample result. The terminal shows `done` and prints a local address. Open it to inspect the read-only dashboard. Press Ctrl+C to stop the demo and remove its temporary data.

The demo uses real MCP processes without calling a model, editing your project or running the example test. To try the workflow without installing anything, open the [browser simulation](index.html) from the extracted source directory.

## Connect a project

![Example handoff between three agents in the local dashboard](dashboard.png)

From the **root of your working project**, choose your clients. Preview the changes, apply them and verify local settings.

```sh
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

New configurations launch `contextdock` on the client’s PATH and expect the project root as the working directory. Update pinned paths after moving a legacy setup or one created with `--absolute-paths`. See [portable configuration](client-config.md) for custom data folders and local ignore rules.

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

Check the actual task ID and `task_version`. A new task starts at 1 and reaches 2 on its first claim. Use the returned version to finish or release it. Pre-upgrade tasks start at 1 on migration. Legacy `--revision` still refers to the journal entry for that task.

```sh
contextdock show task 1
contextdock --agent claude task claim 1 --task-version 1
contextdock task list --owner claude
contextdock --agent claude task finish 1 "Page two has no duplicate IDs." --task-version 2
```

- Resume with `contextdock show task 1` for the original handoff, current task state and file conflicts. Notes have their own IDs. Use `contextdock show note 1` to look one up.
- A handoff and its optional task are saved together. `--to` indicates the intended recipient. Anyone in the project can read the message and claim an open task. For a standalone task, use `contextdock task create "Review pagination" --file api/search.py --to reviewer --request-id review-01`. Reuse an ID only to retry the same request as the same agent. If the task has been reassigned, repeat the original creation request to get the current assignment without undoing it.
- A claim fails if another claimed task lists the same normalized path. This check covers declared paths only. It does not lock files. Coordinate before using `task claim 1 --allow-overlap`. The owner can release unfinished work with `contextdock --agent claude task release 1 --task-version 2`.
- Give concurrent sessions distinct names. Keep the revision from each successful claim. When the same name claims the same task again, finishing or releasing it requires that new revision. Treat a rejected update as a conflict. Review the task before taking further action.
- If a worker disappears mid-run, another worker heartbeat or restart can recover an expired automatic claim. The task reopens and the chat shows an expired turn. Check for side effects before dispatching again. Recovery leaves manual claims in place and never repeats the request on its own.
- Search for the example with `contextdock search "page cursor" --all-words --kind handoff --from codex --to claude --file api/search.py`. Without `--all-words`, the query is a literal substring.

## Follow project activity

```sh
contextdock checkpoint --dry-run
contextdock checkpoint
contextdock watch --interval 5
```

Checkpoints use Git status metadata. The first clean scan sets a baseline. Later changes to the branch, commit or tracked path statuses generate progress notes. Up to 20 paths appear per note. The scan omits untracked files, submodule changes, hidden paths and some sensitive names. It stores no diffs or file contents. Editing a file that stays modified may leave the status unchanged. Review the preview before sharing branch names and paths.

`watch` runs in the foreground until Ctrl+C. In another terminal, run `contextdock board` for a read-only dashboard at the printed loopback address, usually <http://127.0.0.1:8765/>. Use `--port 0` for a free port. The board loads up to 300 notes and 500 tasks. It highlights overlaps among loaded tasks. Closing it leaves the journal available.

## Pair on the same Wi-Fi

For a short local project session, skip Tailscale and use `phone`. For task reassignment, worker dispatch and push alerts, use [`remote`](remote.md).

1. Connect both devices to the **same trusted private Wi-Fi**. The default HTTP connection sends credentials and project data in plaintext. Avoid public networks and port forwarding.
2. On the computer, open the project directory and run `contextdock phone` for read-only access.
3. Within five minutes, scan the terminal QR code with your phone or open the printed link. Keep both private. Each link pairs one browser once.

**To edit from your phone**, stop the command with Ctrl+C, run `contextdock phone --edit` and scan the new code. Send a handoff to an agent, optionally attach a follow-up task, or claim open work. You can finish or release tasks owned by `phone`. All phone sessions use this same label, including across restarts. Only grant editing to someone you trust with those tasks.

- **Session** · Access lasts 30 minutes from startup. Set `--minutes` to 5–240. Refreshing the same tab can reuse the session via `sessionStorage`. Tap **Disconnect** to revoke access or stop the command with Ctrl+C. Restart it for a new code.
- **Connection** · If the QR code points to the wrong adapter, use `contextdock phone --host 192.168.1.15 --port 0` with the computer's actual private IPv4 address (RFC 1918). Port 0 selects a free port. Check that the network allows devices to reach each other. The regular `contextdock board` stays read-only and accessible only on the computer.
- **HTTPS** · Add `--cert cert.pem --key key.pem` to use a certificate trusted by the phone. Its subject alternative names must include the computer's selected IP address.

## Move notes between machines

For a full move including task state and IDs, use an [encrypted project backup](project-backup.md). To merge existing records, follow the [JSON transfer guide](transfer.md). Choose the plaintext scope explicitly. `--notes-only` writes just the journal. `--full` also includes all shared memory revisions, even replaced, archived and expired records.

```sh
contextdock export ../switch.contextdock.json --notes-only --dry-run
contextdock export ../switch.contextdock.json --notes-only
```

Review the flagged IDs and reasons before running the second command. A normal export stops if it finds flagged entries. To deliberately omit them, add `--skip-unsafe` to both lines. Choose a new file in a private directory outside the repository on a filesystem supporting hard links. Read the plaintext snapshot before transferring it.

On the receiving machine, run these commands from the destination project.

```sh
contextdock import ../switch.contextdock.json --dry-run
contextdock import ../switch.contextdock.json --confirm SHA256
```

Replace `SHA256` with the reviewed `sha256` from the previous step. Imports retain provenance and skip duplicates. Task events arrive as historical notes without transferring execution rights.

## 24 MCP tools

| Tool | Purpose |
| --- | --- |
| `context_brief` | Read a Markdown summary, default 4,000 characters, range 500–32,000 |
| `context_read` | Read recent activity and tasks, or pass `after` to fetch changes in order |
| `context_get` | Look up a `record_type` (`task` or `note`) by `record_id` with its linked handoff or task and overlapping claims |
| `context_wait` | Wait up to 30 seconds for an update after a revision |
| `context_find` | Search active project memories and notes together. Check `source` before using an ID |
| `context_search` | Search with `query`, optional `kind`, `agent`, `to_agent`, `file` and `match_all` |
| `context_write` | Record a decision, progress update, blocker, handoff or note |
| `context_handoff` | Send `body` with optional `to_agent`, `files`, `task_title` and `request_id` |
| `context_checkpoint` | Preview Git status with `dry_run=true` or record a change |
| `memory_publish` | Publish reviewed project memory |
| `memory_recall` | Filter by `min_score` and inspect `matched_terms` and aliases |
| `memory_list` | Page through records and their status |
| `memory_get` | Look up the current revision by ID |
| `memory_history` | Read revision history including retired text |
| `memory_correct` | Correct the current revision |
| `memory_archive` | Archive a revision to remove it from recall |
| `memory_restore` | Reactivate or restore a revision as a new version |
| `memory_forget` | Delete a project memory and its revisions |
| `task_create` | Open a task with `title` and optional `files`, `to_agent` and `request_id` |
| `task_list` | Filter by `status`, `owner` or `to_agent` |
| `task_conflicts` | Find claimed tasks sharing paths in `files` |
| `task_claim` | Claim by `task_id` with optional `expected_task_version` and `allow_overlap=false` by default. Save the returned `task_version` |
| `task_release` | Return your task with the claim revision as `expected_task_version` |
| `task_finish` | Close your task with a result summary and the claim revision as `expected_task_version` |

The resource `contextdock://project/brief` returns a JSON snapshot. `context_read` defaults to 20 recent notes. Use `next_after` for incremental reads and continue while `has_more` is true. Start at `after=0` for full history. Search and task lists paginate using `next_before`. Page sizes are 1–50. Notes accept 4,000 characters and up to 20 project-relative file references.

MCP stays bound to its startup project. Project binding, file transfer, backups and maintenance are local CLI operations so a model cannot select local file paths, change workspaces or handle passphrases via the server. See [what a dispatched worker receives](agent-runtime.md).

Run `contextdock conflicts` for all overlaps between claimed tasks or pass candidate paths. Project JSON commands keep their default output for existing clients. Use `contextdock --local-time --envelope task list` to get `ok` and `result` or `error`, with local timestamps alongside UTC. Machine protocols continue to use UTC.

## Move, rename or copy a project

From v2.1.0, a marker and a local registration identify each project.

1. Stop clients and back up the ContextDock data directory. **Run `contextdock info` once at the old location using the new build** and note the database path. This registers a legacy journal in place. For a legacy project already moved, [preview recovery](project-recovery.md).
2. After a rename or move on the same filesystem and computer, run `contextdock info` with the same data home. The database path should match. Check `contextdock memory list`, update absolute `--project` paths in MCP client configurations, restart clients and run `contextdock doctor`.
3. Keep the random marker, normally `.git/contextdock-id` in shared Git metadata or `.contextdock-id` in a plain directory. Keep it out of version control. Back up `project-bindings.db` with the journals in the data home.

If a copied or cross-volume project reports “Copied project marker”, choose **one** command below. Use actual project roots. The original directory may already have moved. Linking gives both directories read and write access to **one journal**.

```sh
contextdock --project ./copy project link --from ./original
contextdock --project ./copy project separate
```

`link` requires a matching original location and marker in this data home. `separate` gives a copy independent storage. Neither replaces an existing binding. Independent Git clones omit the marker. A marker alone cannot transfer data to a new computer. Use an [encrypted project backup](project-backup.md).

To disconnect a copy, stop clients using it and run `contextdock --project ./copy project unlink --from ./original --dry-run`. Review the result and omit `--dry-run`. The original must still be present. This removes only the copy’s registration. Its marker and the shared database remain. Choose `project separate` for a new empty journal or `project link --from ./original` to reconnect.

## Storage and trust

- Run `contextdock info` to locate the SQLite journal under `~/.contextdock/`. Git subdirectories and linked worktrees normally share the main checkout identity. A standalone directory moved inside a checkout keeps its own `.contextdock-id` boundary. Check `info` before writing. Its Git checkpoint will refuse to capture changes from the enclosing repository. Independent clones normally have separate journals. Without Git, select the same directory for each client.
- For separate storage, set `CONTEXTDOCK_HOME` or use `--home /absolute/path` before the command during setup and later use. Stop clients and back up the data directory before a move. Personal and project backups are separate.
- Use a trusted local account. Labels do not authenticate participants. The project journal and JSON exports are plaintext. Local processes can reach a running dashboard. Keep secrets out of notes and check shared claims before acting. Pattern checks can miss sensitive content. Client reads may reach a model provider.
- To disconnect an MCP client, remove its `contextdock` entry and any marked instruction block. Uninstalling the package leaves the database in place.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for tests and the optional real Codex check. See the [noncommercial license](../LICENSE) for commercial licensing terms. Dependencies have their own licenses.
