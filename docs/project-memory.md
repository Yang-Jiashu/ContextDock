# Let the next agent pick up a decision

[简体中文](project-memory.zh-CN.md) · [Client protocol](context.md) · [Personal Agent](personal-agent.md)

An engineer confirms the payment provider's retry limit. A test agent starting next week can recall that decision even after hundreds of other handoffs. Run these commands in the same test project with the same ContextDock home.

```sh
contextdock --agent backend memory publish "Payment retries stop after three attempts" --kind decision --request-id payments-01
contextdock --agent qa brief
contextdock --agent qa memory recall "Payment retries"
```

Look at `result.memories`. Each match carries the current text, revision, author, editor and timestamps. Local ranking adds a reason and a relevance score. Verify the decision against the source before acting. By default `brief` reads the latest 20 journal entries and highlights up to three recent decisions from active project memory and decision notes. A burst of automated updates can push a decision off the first page without displacing it from the highlights. The summary hides automatic memory pointers and task updates already represented by a task. An explicit `--limit N` restricts memory excerpts to active revisions referenced in those N entries. The underlying journal and raw MCP JSON snapshot retain references without copying memory text.

## Find a decision and its blockers together

The payment team has shared its retry policy, but QA needs a certificate renewal. Log the blocker and look up the topic.

```sh
contextdock --agent qa write "Payment retries blocked by an expired certificate" --kind blocker
contextdock --agent backend find "payment retries"
```

`items` ranks the text of notes and active project memories together. Identify each match by both `source` and `id`. For `note`, inspect `contextdock show note ID`. For `memory`, use `contextdock memory get ID`. The same ID can occur in both sets. Notes written separately remain available after you archive a memory.

Local task transitions with no written summary appear only after matching content, at most once per task. Use `search` to inspect the full transition history. Both `find` and `memory recall` recognize `C++`, `C#` and `F#` as separate terms. With an older index these queries fall back to a scan until the index is rebuilt.

The default limit is 10. Adjust it with `--limit` from 1 to 20. `--min-score` and matching terms work as in `memory recall`. Scores can differ because the two commands rank different sets of records. Use `search` for literal substring, file and author filters. Read-only clients can also call `context_find` in MCP or `find` in Context v1.

## Why a result matched

```sh
contextdock --agent qa memory recall "payment retry" --min-score 2
```

The default threshold is 1.5. Scores are relative to the active corpus and can change as the project grows. Pass any finite, nonnegative number. Recall keeps scores equal to or above the threshold before applying the result limit. Use `--min-score 0` to inspect weak matches or deliberately search for a single character.

Read `matched_terms` for normalized words or overlapping Chinese character pairs found in the current text. For example, `retry` can match `retries`. The local alias list is deliberately small and `alias_matches` records each substitution. `match_type` distinguishes a phrase, terms, an alias or a single-character literal. General requests such as “next steps” can return recent decisions with `match_type: recent` and no matching terms. Even a request for “my preferences” searches only material published to this project. Check the bilingual examples and negative cases with `python -m pytest -q tests/test_recall_quality.py`.

## Keep the handoff current

Use the returned `id` and memory `revision` in place of the sample numbers. If another agent has changed the record, inspect the new revision first. Journal event numbers and memory revisions are separate.

```sh
contextdock --agent backend memory correct 1 "Payment retries stop after two attempts" --revision 1
contextdock --agent qa memory get 1
contextdock --agent qa memory history 1
contextdock --agent backend memory archive 1 --revision 2
contextdock --agent backend memory restore 1 --revision 3 --from-revision 2
```

- Publish 1–1,000 characters with kind `note`, `decision`, `preference`, `experience` or `finding`. Pass `-` to read text from stdin. Add `--source-note 7` to reference an existing project journal entry. Reuse a request ID only for an identical publication retry by the same agent.
- Memory lasts until changed or removed by default. To set an expiry, add `--until 2030-07-01T00:00:00Z`. Restore keeps the current expiry, even for an older revision. For expired records, provide a future timestamp or `--until never`.
- Recall searches active versions. List and get hide archived or expired text. History exposes past text to all project readers, including read-only clients. Use `--before` with `next_before` to continue list or history. Limit each page to 1–20 results.
- With explicit approval, `memory forget ID --revision N` deletes all versions from project memory. Journal pointers, retry key hashes, independent notes, backups and previously shared copies can remain.

## Connect a different client

MCP and [Context v1](context.md) expose `memory_publish`, `memory_recall`, `memory_get`, `memory_history`, `memory_list`, `memory_correct`, `memory_archive`, `memory_restore` and `memory_forget`. Try these lines through `contextdock --agent reviewer context stdio --read-only`.

```jsonl
{"v":1,"op":"find","query":"payment retries"}
{"v":1,"op":"memory_recall","query":"Payment retries","limit":3,"min_score":1.5}
{"v":1,"op":"memory_get","memory_id":1}
```

**Share only reviewed project information.** All writable clients in that local project can change or delete shared memories. Agent names identify authors by convention. Use trusted clients, review writes and keep credentials and private conversations out. The project API has no access to private memories or private DocThinker imports. The Personal Agent can suggest shared project matches when explicitly opened on that project. The default private workspace remains separate. Git pushes and personal backups do not transfer the project database.

## Use live project memory in DocThinker

With ContextDock and a trusted DocThinker installation exposing `docthinker.memory_core` in the same Python environment, try this in the project above.

```python
import asyncio
from contextdock.docthinker_backend import project_memory_core

core = project_memory_core(".")
bundle = asyncio.run(core.recall(session_id="qa", query="Payment retries"))
for match in bundle.long_horizon_matches:
    print(match["id"], match["version"], match["summary"])
```

The factory creates DocThinker's own `AgentMemoryCore` with only the project long-horizon layer enabled and writes disabled. To keep your own core, pass `ProjectMemoryBackend(".")` from the same module as the `long_horizon` argument of `AgentMemoryBackends`. Pass `home` to use a custom data directory. Include `project` in the retrieval scopes.

Each recall looks up current project versions. All sessions using that instance share the same project. Results are limited to 20 with an unrated confidence of 0.5 and a separate relevance score. This backend never saves raw turns or edits memories. Review and publish changes explicitly through ContextDock. DocThinker is an optional dependency. Review retrieved text before forwarding it to any model.
