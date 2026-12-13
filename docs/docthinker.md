# Bring DocThinker memories into your Personal Agent

[简体中文](docthinker.zh-CN.md) · [Personal Agent](personal.md) · [Shared project memory](project-memory.md) · [Encrypted space](vault.md)

Suppose your research assistant learned that release reports should cite primary sources. Preview that preference, save it to your private memory library and select it when asking another agent to review a report. The import itself sends no message and creates no shared project record.

Use a private terminal on the computer running ContextDock. Previews display **the actual memory text**. Use trusted local files, stop DocThinker writers and keep exports, terminal logs and temporary storage private. If you have an encrypted space, add `--vault` to **both** commands. Import prompts for the passphrase. Ordinary spaces store memories in plaintext.

## Read a long-horizon database

Use the Python edition of ContextDock with a separately installed, trusted [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker) available to the same interpreter. Its [PolyForm Shield license](https://github.com/Yang-Jiashu/Doc-thinker/blob/main/LICENSE) applies separately. ContextDock ships no DocThinker runtime. Standalone builds can read the research exports below.

Find the database specified by `LONG_HORIZON_DB_PATH`, or `long_horizon_memory.db` under `RAG_WORKDIR` (default `./rag_storage_api`). Substitute your path and query.

```sh
contextdock docthinker preview ./rag_storage_api/long_horizon_memory.db --scope user --query "primary sources"
contextdock docthinker import ./rag_storage_api/long_horizon_memory.db --scope user --query "primary sources" --confirm PREVIEW_DIGEST
```

Check every item in the preview. Replace `PREVIEW_DIGEST` with its `digest`. To keep just one entry, add `--id SOURCE_ID`, preview again and use the new digest with the same options. You can repeat `--id`.

| What to read | Options |
| --- | --- |
| User preferences and other user records | `--scope user` |
| The source database's project-wide memories | `--scope project` |
| Memories in one conversation | `--scope session --session chat-1` |
| Inferences supported by active evidence | Add `--cognitions` to any of the above |

Each call runs DocThinker's `SQLiteLongHorizonBackend` on a temporary local snapshot of the database and WAL, up to 128 MiB combined. Schema updates and recall counters stay in that copy. The temporary directory is removed on normal exit. Use encrypted temporary storage when needed. `--query` uses DocThinker retrieval, which may include graph matches. Cognition previews show evidence IDs. Saved findings retain the inference label and conditions. The bridge imports the selected summaries or inferences, leaving the graph, original documents and conversations in DocThinker.

## Read a research memory export

Use a schema 2 JSON page from DocThinker's `ResearchStore.export_memories`. For example, with your existing research store in Python, replace the session ID and save the page in a private folder.

```python
import json
from pathlib import Path

page = store.export_memories("#00001", limit=100)
with Path("memories.json").open("x", encoding="utf-8") as file:
    json.dump(page, file, ensure_ascii=False)
```

```sh
contextdock docthinker preview memories.json --scope research --session "#00001"
contextdock docthinker import memories.json --scope research --session "#00001" --confirm PREVIEW_DIGEST
```

Only current, confirmed, active preferences, decisions and findings for that session qualify. Expiry dates carry over. `--query` matches text in the page. A file can contain up to 100 records and 2 MiB. For another page pass `cursor=page["next_cursor"]` to the export when the cursor is present and use a new file.

## Check the result and handle changes

- Open `contextdock personal --open` (add `--vault` for the encrypted space). Check the saved entry in **Memory**. Choose what to attach and read the full outgoing message before sending.
- Each preview covers up to 20 results by default. When `more` is true use `--limit 100`, `--offset 20` for the next default batch or the next export page. ID selection applies within that batch. Oversize entries above 500 characters and suspected credentials are refused. Review manually for private information even when the checks pass.
- The digest binds the reviewed entries, scope, session, source and destination paths and target space. Use the same `--home PATH` before `docthinker` on every command if you override the data directory. Omit `--project`. A changed selection requires a new preview.
- ContextDock tracks the source ID, scope and version. The same scope, session and ID identify a record across exports. Keep unrelated datasets with overlapping IDs in separate homes. Repeating an import is safe. Confirming a newer source revision can update the same entry. A conflicting version, locally changed text, inactive entry or forgotten ID blocks the entire batch.
- **This is a one-way copy.** No background sync runs. If you remove a source memory or withdraw evidence later, review and remove the private copy and any derived findings in ContextDock. Deleting a copy cannot retract sent messages or existing backups.

## Reproduce the handoff

Install both projects in one Python environment and run `python examples/check_memory_integration.py` from the ContextDock source root. The script creates disposable fixtures and uses the actual DocThinker SQLite backend, ContextDock CLI and AgentMemoryCore. It checks the source stays unchanged, a private preference stays out of previews until selected, and a corrected decision reaches the next session. The test worker only previews a message. No model calls are made. See [project recall in DocThinker](project-memory.md).
