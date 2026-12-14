# Sharing a local project between agents

[简体中文](concurrency.zh-CN.md) · [Project guide](projects.md) · [Move a project](project-backup.md)

Keep the ContextDock data directory on a local disk. Multiple clients on the same computer can use the same project and data directory. Give concurrent sessions different agent names.

## What to expect

- The first registration or schema upgrade needs write access. On a registered, current project, reads such as `task list` and `brief` use query-only transactions. They see committed records even while another client edits a task.
- A new local project uses SQLite write-ahead logging (WAL). An existing journal switches on its next write once SQLite can change modes. Readers keep their snapshots while writers commit. SQLite still admits one writer at a time.
- A competing writer waits up to five seconds for a busy lock. If the journal stays busy, let the other operation finish, check the latest task or note, then retry. Reuse the same request ID for the same creation request. If the task version has changed, check the current owner before acting.
- Idle workers check the queue in a read transaction. A short lock during reindexing can delay heartbeats or result storage. The worker retries rolled-back database operations within a time limit and never reruns a model call on a lock retry. A lost lease still stops the session. Check for prior side effects before dispatching again.
- Personal databases, encrypted vaults and the local project registry keep their existing journaling modes.

## Storage and backups

WAL needs working local file locks and shared memory. Use the same setting across clients. If a local filesystem requires rollback journaling, set `CONTEXTDOCK_JOURNAL_MODE=delete` before the next write with other clients closed. This is also the default for UNC paths. Setting it to `wal` requests WAL again. A mapped drive may look like a local path, so keep data off network shares and file-sync services.

Use [encrypted project backups](project-backup.md) for transfers. SQLite may hold committed changes in `-wal`. Copying the main database alone can lose those changes. Never remove `-wal` or `-shm` by hand. Stop clients before [recovering a moved project](project-recovery.md).

## Maintain a project journal

- `contextdock maintain` checks SQLite integrity and foreign keys and reports logical size and free bytes. It does not compact the journal.
- `contextdock maintain --reindex` rebuilds the term index from current project memory. Projects reaching 128 memories build it automatically. Run it once when upgrading an older project already above this size. Writes from older clients can invalidate the index and trigger a full scan. Term postings narrow candidates. The ranker still checks validity, actual text and aliases. Single-character lookups, preference and progress prompts and combined `find` searches may scan all candidates.
- Back up, stop other clients and allow at least twice the database size in free space before `contextdock maintain --vacuum`. This reclaims unused pages. It retains history and does not guarantee secure erasure. Never manually delete SQLite sidecar files.
