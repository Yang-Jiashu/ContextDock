# Recover a project moved before the 2.1 upgrade

[简体中文](project-recovery.zh-CN.md)

Use this procedure **on the original machine**, with the original ContextDock data home, if you moved or renamed a project while still using 2.0.0. That version located the journal by hashing the old absolute path. The new directory alone cannot tell ContextDock which journal to use.

- **Project still at its original path** — run `contextdock --project OLD info` in 2.1 before moving it. Check for a marker warning. Keep the hidden marker with the directory.
- **Copy of an already registered project** — use `project link --from OLD` with the copied marker to share the original journal. Use `project separate` to start independently.
- **Different machine** — recover locally first if needed, then use `project backup` and `project restore` with an encrypted archive. A marker alone carries no project records.

## Recover in place

1. Stop ContextDock servers, agents, MCP clients and workers using either location, including linked worktrees. Save a private offline copy of the data home. The default is `~/.contextdock`. If you changed it, use the same `--home PATH` before `project` on every command.
2. Preview the change. Substitute the real new and old absolute paths. For Git worktrees use the original main checkout root for `--from`. On Windows keep the original drive letter and path. The old directory must be gone.

   ```sh
   contextdock --project "/work/shop" project recover --from "/work/shop-old"
   ```

3. Check the database path and counts of notes, tasks, memories and revisions. The preview shows no content and creates no marker, registry or project journal. If `replaced_empty_binding` is true, the new path is already registered to an empty journal. Confirming changes the local binding and leaves the empty file intact.
4. Replace `DIGEST` with the exact digest from the preview, then verify the restored records.

   ```sh
   contextdock --project "/work/shop" project recover --from "/work/shop-old" --confirm DIGEST
   contextdock --project "/work/shop" info
   contextdock --project "/work/shop" memory list
   ```

5. Update absolute paths in client settings and restart your agents. The original journal stays in place, including its task history and memory revisions. Use 2.1 or newer for all clients.

If the source changed, review a fresh preview. If the destination contains data, **keep both journals**. Recover to a separate, unused local project directory, back up both projects, then use reviewed export/import to bring selected records together. Project backups preserve task history and reopen claimed tasks so agents can claim them on the new machine. Recovery refuses a claimed source, a private space, unexpected schema or active workers. Never delete a registry, marker or SQLite sidecar to bypass a refusal.
