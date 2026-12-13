# Keep a decision across sessions and agents

[中文](memory.zh-CN.md) · [Dori](personal.md) · [Import from DocThinker](docthinker.md) · [Project commands](project-memory.md) · [Graph](graph.md)

Run `contextdock personal --open` and open Memory. Saving, finding and correcting records works without a model. For replies, [connect a worker](personal.md).

![Dori’s local memory library with example data](brand/memory-v2.webp)

## Try a decision across sessions

1. **Save a decision.** Add “Show a sample schedule first. Ask for calendar access when someone adds their first event.” You can also save an edited conclusion from a reply and keep the original conversation as evidence.
2. **Restart the application.** Use the same data directory and space. Start a new chat and type “When should we ask for calendar access?” With **Suggest memories as I type** enabled, open related records to inspect matches and sources.
3. **Choose who receives it.** Attach the decision and review the outgoing message. In a [relay](relay.md), make a separate selection for both recipients. The second agent also receives the first reply.
4. **Correct the decision.** Change it to “Ask when the user chooses Sync calendar.” You can inspect past versions. Restoring one creates a new revision. A competing edit requires a fresh review. Graph links are pinned to the revisions reviewed when linking.

## Where records live

| Scope | What you can do | Who has access |
| --- | --- | --- |
| Personal space | Keep notes, preferences, decisions, experiences and findings with optional expiry | The local user and full-access paired devices. Read-only phones can still see permitted conversations |
| Project memory | Maintain shared decisions through CLI, MCP, Python or Context v1 | Clients with access to that project’s local data, including its revision history |
| DocThinker | Import selected long-horizon insights, evidence-backed inferences or research records. Connect a read-only project backend in the other direction | Imports go to the personal space. The reverse adapter returns active shared records from one project |

When running `contextdock --project . personal --open`, you can insert project suggestions into a draft. **Sent messages and copies of attached memories are recorded in that project’s journal.** A text copy in a draft cannot track source edits. Keep private details out of shared projects.

## What persists

- Records without expiry remain on this computer across chats, model changes and restarts. Local ranking uses matching terms, overlapping Chinese character pairs, categories and confirmed one-hop links. Suggestions include up to five personal memories, two past exchanges and three project records. Saving facts is explicit.
- A paired phone starts with suggestions off. Enabling them sends draft text to the paired computer for matching during this session. Matching makes no model calls. Review the outgoing text, including any recent conversation that fits, before sending.
- An edit, expiry, archive or deletion removes an old revision from current recall. Tracked dependencies prevent automatic reuse of affected answers. Independent copies, previous deliveries, provider history and old backups can retain earlier text.
- Recheck and import DocThinker updates manually. Deleting a source does not erase the copy. Use [backup and restore](backup.md) to move a personal space and a [vault](vault.md) for sensitive data. Ordinary local and project storage is unencrypted by default.
