# ContextDock

**Switch coding agents and keep your progress.**

Write a handoff in Codex, pick it up in Claude Code, and see the result in Cursor. ContextDock gives local agents a shared project journal and a task list. It works through MCP or a terminal, without an account, hosted database or model key.

[中文说明](README.zh-CN.md) · [Interactive example](docs/index.html) · [Standalone builds](packaging/README.md) · [Apache 2.0](LICENSE)

![Example handoff between three coding agents in the local ContextDock dashboard](docs/dashboard.png)

## Try a handoff

For a browser-only walkthrough, download the source and open **docs/index.html**. Its sample workflow runs entirely in the tab and calls no AI service.

To run two actual MCP clients, use Python 3.11+ and [uv](https://docs.astral.sh/uv/). In the extracted source directory, run the following commands.

```sh
uv tool install .
contextdock demo
```

The demo uses a temporary project. One client writes a note about a parser change. Another claims the test task and sends back a result. Add `--board` to see the records in your browser. The names in this demo represent simulated agents connected to real MCP processes.

**Other installation options** include `python -m pip install .` inside a virtual environment and a [self-contained executable](packaging/README.md). Keep the executable or Python environment in a stable location because client configurations use absolute paths.

## Connect your tools

Run these commands **from the project you work on**. Replace the client names with the ones you use.

```sh
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

The first command previews changes. The second merges project-level server settings and adds short handoff instructions. Omit `--instructions` to keep your existing agent rules untouched. Review the files before committing as they contain machine-specific paths.

| Client | Name for init | MCP configuration | Optional instructions |
| --- | --- | --- | --- |
| Codex | codex | .codex/config.toml | AGENTS.md |
| Claude Code | claude | .mcp.json | CLAUDE.md |
| Cursor | cursor | .cursor/mcp.json | .cursor/rules/contextdock.mdc |
| VS Code editor-managed MCP | vscode | .vscode/mcp.json | .github/copilot-instructions.md |
| Gemini CLI | gemini | .gemini/settings.json | GEMINI.md |
| OpenCode | opencode | opencode.json | AGENTS.md |

Restart your client and review any trust prompts. Check `codex mcp list` in a trusted project or `claude mcp list` after approving the project server. The doctor checks local settings and database health. Actual connections depend on the client and its permissions.

**Other MCP clients** can use `contextdock --agent reviewer config` to print a JSON snippet without writing files. Copy the executable and arguments into your client's stdio configuration. If it accepts a direct command, use `contextdock --project /path/to/project --agent reviewer serve`. The process communicates over standard input and output.

JSON files with comments, trailing commas, or conflicting definitions require manual editing. For OpenCode, new files use the v2 configuration, existing v1 server maps retain their shape. The initializer leaves opencode.jsonc untouched.

## What to ask the agents

> **In Codex** — Use ContextDock to leave a handoff for claude. Include the branch, files changed, checks you ran, and what remains. Create one task for the missing regression test.

> **In Claude Code** — Read your brief, verify the current checkout, and claim the open test task. When done, finish it with the test result and leave a note for Codex.

Agents must use the tools to share work. Project instructions can prompt these actions. ContextDock does not read private chat history, capture hidden reasoning, synchronize code or run a model.

## From any terminal

```sh
contextdock --agent codex write "Use cursor pagination. Check page two." --kind handoff --to claude --file api/search.py
contextdock --agent claude brief --max-chars 1200
contextdock search "pagination"
contextdock task create "Test the second page"
contextdock task list --status open
contextdock board
```

The board is read-only and optional. Open the printed loopback address, usually <http://127.0.0.1:8765/>. Use `--port 0` for a free port. Filter by agent, search for a file or copy a summary for tools without MCP. The display loads up to 300 recent notes and 500 tasks. The journal remains available when the board is closed.

For the next commands, substitute the ID returned by task creation.

```sh
contextdock --agent claude task claim 1
contextdock --agent claude task finish 1 "Page two has no duplicate IDs."
```

Task claims are atomic. If work stops, the owner can use `task release 1`. Claims coordinate people and agents without locking files. Give concurrent instances distinct names if they need separate ownership.

## Move notes between machines

```sh
contextdock export switch.contextdock.json
# Review this plaintext file and transfer it to the other computer.
contextdock import switch.contextdock.json --dry-run
contextdock import switch.contextdock.json
```

This is a manual snapshot of the journal. Task events are included as notes. Import does not create live tasks, assign owners or execute anything. Original sources are marked. Re-importing the same records skips duplicates. Use a new destination on a local filesystem supporting hard links. Limits are 10 MiB and 10,000 notes.

## MCP reference

| Tool | Purpose |
| --- | --- |
| `context_brief` | Read a short handoff with priority for messages to you and open work. Default 4,000 characters, configurable from 500 to 32,000 |
| `context_read` | Get a recent snapshot. Pass `after` to fetch new entries in order |
| `context_wait` | Wait up to 30 seconds for an update after a revision |
| `context_search` | Find Unicode substrings in notes, file paths, types or agent names |
| `context_write` | Append a note, decision, progress update, blocker or handoff. Reuse a unique `request_id` for retries |
| `task_create`, `task_list` | Open tasks or list them by status |
| `task_claim`, `task_release`, `task_finish` | Take ownership, release work or close a task with evidence |

Read `contextdock://project/brief` for a JSON snapshot. The first read returns the latest 20 notes by default. Use `next_after` as your cursor, including while `has_more` is true. Set `after=0` to replay from the beginning. Search and task lists paginate using `next_before`. Page sizes are 1–50. Each note accepts 4,000 characters and up to 20 project-relative file references. ContextDock does not open the files.

## Storage and trust

- The SQLite journal lives under `~/.contextdock/`. Run `contextdock info` to locate it. Git subdirectories and linked worktrees share a journal based on the main checkout path. Independent clones normally have separate journals. Without Git, select the same directory on each client.
- Use `--home /absolute/path` before the command to isolate a subproject. Use the same setting during init and later CLI or board use. Moving the project can change its identity. Export your notes before a move.
- Use this tool with a trusted local user account. Storage and exports are plaintext. Agent labels identify participants by convention. Addressed notes are visible to the entire project. Local processes can reach a running board.
- Verify shared content before acting on it. Keep secrets and private information out of notes. Limited pattern checks cannot catch all sensitive material. Any content your client reads may reach its model provider.
- To disconnect, remove the contextdock server entry from each selected configuration and the marked block from any instruction files. Stop clients before backing up the journal. Uninstalling the application leaves the data in place.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and the optional real Codex check. All project code is provided under the [Apache License 2.0](LICENSE). Dependencies have their own licenses.
