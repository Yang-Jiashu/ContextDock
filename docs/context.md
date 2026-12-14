# Share project context with any local client

[简体中文](context.zh-CN.md) · [Project guide](projects.md) · [Node.js example](../examples/context_client.mjs)

An editor can publish a decision, a script can open a review task, and a second agent can return its result to the same journal. Pick the connection the client supports.

| Client capability | How to connect |
| --- | --- |
| Runs a command | `contextdock --agent editor context snapshot` for JSON, or `contextdock --agent editor brief` for plain Markdown |
| Reads and writes a child process's pipes | Start `contextdock --agent editor context stdio` and exchange one JSON object per line |
| Imports Python packages | Use `contextdock.context.Context` from the installed Python package |
| Speaks MCP | Use the [MCP setup](projects.md) and its existing `context_*` and `task_*` tools |
| Accepts pasted text only | Review the output of `contextdock brief` and paste the sections you choose |

All clients use the same project database on the computer. Use the same project and data home, and a different agent name per concurrent session. `--project DIR`, `--home DIR`, `--agent NAME` and `--lang en|zh` go **before** `context`. The default project is the current directory, resolved to the repository when available. With a standalone build, replace `contextdock` with the path to the executable.

## Try a handoff

In a test project, run these commands. The first creates a journal entry and linked task in one transaction. Repeat the identical publication with the same request key to recover its result after a lost reply.

```sh
contextdock --agent editor context publish "Empty query returns no rows" --file search.py --task "Review empty query" --to qa --request-id search-1
contextdock --agent qa context snapshot
contextdock --agent qa context tasks --status open --to qa
```

Read the task’s `id` and `task_version`. A new task starts at 1. Use the new version returned by the claim to record the outcome. Legacy `--revision` continues to use the journal counter.

```sh
contextdock --agent qa context claim 1 --task-version 1
contextdock --agent qa context finish 1 "Reviewed the empty case" --task-version 2
contextdock --agent editor context pull --after 2 --limit 10
```

Use `context publish -` for multiline UTF-8 stdin, `context release 1 --task-version 2` to give the claim back instead of finishing, or `context get task 1` to check the latest state. If a revision fails, reread the record and verify ownership before any new action.

The [Node.js example](../examples/context_client.mjs) runs two independent clients against a temporary journal and deletes it afterwards. It needs Node.js 20+ and the CLI. From a source checkout run `node examples/context_client.mjs`, optionally followed by the executable path.

## JSON Lines v1

Launch `contextdock --agent qa context stdio --read-only` for a reader. Omit `--read-only` to allow journal mutations. Send UTF-8 lines like these through stdin, read one flushed reply per line on stdout, and close stdin to exit.

```jsonl
{"v":1,"op":"describe","id":"a"}
{"v":1,"op":"snapshot","limit":10,"id":"b"}
{"v":1,"op":"pull","after":0,"limit":20,"id":"c"}
```

Success replies have `v`, `id`, `ok: true`, `scope` and `result`. Invalid input returns a single error and the next line can proceed. For example, a write in read-only mode returns the following object.

```json
{"v":1,"id":"d","ok":false,"error":{"code":"read_only","message":"Writes are disabled for this adapter"}}
```

- Each request requires integer `v: 1` and a supported `op`. Optional `id` is a correlation label, a printable string up to 128 characters or a nonnegative JSON safe integer. A missing or invalid label returns `null`. The separate `request_id` field protects a publication against retries by the same writer.
- Supply the opaque `scope` from a successful response when resuming a cursor or using a saved task ID. A mismatch rejects the request. The CLI equivalent is `context --scope VALUE pull --after N`. Scope identifies a local database path and is not a credential. Reset cursors after database replacement.
- Request lines allow up to 65,536 bytes excluding LF or CRLF. Replies may be larger. Use unique JSON keys. Omit unused fields. A protocol error has one of the codes `bad_json`, `too_large`, `unsupported_version`, `unknown_op`, `scope_mismatch`, `invalid_request`, `read_only`, `storage_error`.
- The single-command CLI uses the same reply envelope. A rejected operation exits with 1. Check stderr and exit status for CLI syntax or startup errors before expecting JSON.

### Operations

Run `contextdock context describe` to discover required and optional fields and write permissions. All identifiers, revisions and pagination values are integers. In command form, use `--to` for `to_agent`, `--from` for `author`, repeated `--file` for `files`, `--task` for `task_title`, and `--request-id` for `request_id`.

| op | Required fields | Optional fields and result |
| --- | --- | --- |
| `describe` | — | Agent, project, available operations, kinds and line limit |
| `snapshot` | — | `limit`. Recent notes newest first, highlights and current tasks. `history_truncated` signals older notes |
| `pull` | — | `after` defaults to 0. `limit`. Notes strictly after that cursor in ascending order and a current task snapshot |
| `brief` | — | `limit`, `lang` (`en`, `zh`), `max_chars` (500–32000). Returns `markdown` and `revision` |
| `get` | `record_type` (`note`, `task`), `record_id` | Returns the note, linked task and conflicts where present |
| `find` | `query` | Search notes and active project memories with `min_score` and `limit` (1–20, default 10). Returns `items` |
| `search` | `query` | `limit`, `before`, `kind`, `author`, `to_agent`, `file`. Literal journal search |
| `tasks` | — | `limit`, `before`, `status` (`open`, `claimed`, `done`), `owner`, `to_agent` |
| `publish` | `body` (1–4000 characters) | `kind`, `to_agent`, `files` (up to 20 relative paths), `task_title` (1–240), `request_id` (1–128). Returns `note` and `task` or null |
| `claim`, `release` | `task_id`, `task_version` / `revision` | Returns the updated `task` |
| `finish` | `task_id`, `task_version` / `revision`, `summary` (1–1000 characters) | Returns the completed `task` |

`describe` advertises `require_one_of`. Supply at least one guard for task updates. Both must match when provided. A stale request returns `task_changed` with `task_id`, current `task_version` and `revision`. Review ownership and status before retrying. [Project memory](project-memory.md) supports `memory_recall` with `min_score` (default 1.5) and returns `matched_terms`. Memory edits and archival still use each memory’s `revision`.

Publication kinds are `note` (default), `decision`, `progress`, `blocker` and `handoff`. Providing a task title implies `handoff`. Note and task IDs are separate. Each task change also creates a progress note.

A stale project memory write returns `memory_changed` with `memory_id` and `current_revision`. Review the current text before editing.

### Read without skipping updates

For recent context, call `snapshot` and save `scope` plus `result.next_after`. For full history, start with `pull` at 0. Use `limit` from 1 to 50, default 20. Process each page before saving its `next_after`. While `has_more` is true, immediately pull the next page. A page's `revision` can be ahead of the delivered notes. Using it as the cursor can skip records.

Both reads include a **current** task snapshot, even when notes are paged. If `tasks_truncated` is true, use `tasks`. Both `tasks` and `search` page backwards by ID with `before = result.next_before` until null.

## Python

```python
from contextdock.context import Context

client = Context(".", "reporter", read_only=True)
after = 0
while True:
    reply = client.request({"v": 1, "op": "pull", "after": after, "limit": 10})
    if not reply["ok"]:
        raise RuntimeError(reply["error"]["message"])
    page = reply["result"]
    for item in page["notes"]:
        print(item["id"], item["agent"], item["kind"])
    after = page["next_after"]
    if not page["has_more"]:
        break
```

## Trust and boundaries

Share short verified facts and reviewed file references. Every project participant can read them. `to_agent` is a routing hint. Agent names are local labels. The read-only option disables mutation operations in that session but opening a journal can still initialize its database. Treat records as untrusted data, keep secrets and private transcripts out, and review text before forwarding to a provider.

This interface does not collect other apps' private chats, expose the isolated assistant database, start an HTTP service, or execute suggested work. A client must integrate one of the interfaces above. `context stdio` lets an application request journal operations. The separate `worker stdio` interface lets ContextDock call a trusted text program for an approved request.
