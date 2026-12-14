# Merge project history between computers

[简体中文](transfer.zh-CN.md) · [Project workspace](projects.md) · [Project memory](project-memory.md)

Use a reviewed JSON snapshot to bring shared history into an **existing** project. To move the whole project journal with its task records to an empty workspace, use the encrypted `project backup` and `project restore` commands instead. Copy or clone the code separately.

## On the sending computer

From the project directory, choose a new filename in a private directory outside the repository. Use a filesystem that supports hard links.

```sh
contextdock export ../handoff.json --dry-run
contextdock export ../handoff.json
```

**The file is plaintext.** Read the snapshot before sharing it. In 2.1, projects with shared memory produce `contextdock.project.v2`. It includes notes, **every revision** of each project memory, including replaced text, archived and expired records, authors, editors, timestamps, expiry and links to source notes. The preview reports `notes`, `memories`, `revisions` and a SHA-256 digest. Compare the final digest with the preview if agents are still writing.

- Use `--notes-only` on both commands to omit memory history or send to a 2.0 client. This uses `contextdock.notes.v1`, also the default for projects without memory. Notes may include previously shared conversation excerpts, attached text and project-relative file names. Journal pointers can still mention memory IDs.
- Private spaces, personal memory tables, local request keys and code files stay on the sending machine. Task events travel as historical notes. Imports never claim tasks, start agents or execute instructions.
- If `blocked` is true, check `issues` and `flagged`. Detection of local paths, credentials and invalid file references is incomplete. To deliberately omit flagged entries, preview and export again with `--skip-unsafe`. If one revision or its source note is flagged the entire memory is omitted. Check `memories_skipped` before relying on the result.
- Each file is limited to 10 MiB, 10,000 notes and 10,000 memory revisions. Existing files are never overwritten.

## On the receiving computer

Transfer the reviewed file privately. From the destination project, run the preview, compare its `sha256` with the sender's digest received through a trusted channel, then replace `DIGEST` with that 64-character value.

```sh
contextdock import ../handoff.json --dry-run
contextdock import ../handoff.json --confirm DIGEST
contextdock memory list
```

The optional `--confirm` checks the exact file bytes at import. A digest alone cannot establish authorship. Treat incoming material as untrusted data and review it before passing it to an agent.

- `imported` and `skipped` count notes. The v2 preview also reports `memories_imported`, `memories_updated`, `revisions_imported` and `memories_skipped`. Source notes are relinked to destination IDs. Local IDs may differ.
- Importing the same snapshot again skips duplicates. If two copies share the same version history, only newer revisions are appended. An older snapshot cannot roll back newer edits. Independent publications remain separate even if their text is identical.
- When `blocked` is true, `conflict_details` identifies a divergent history (`diverged`) or a memory forgotten locally (`forgotten`). The whole import is refused, including new notes. Keep both histories, compare them privately and publish a reviewed decision separately if needed. Use a notes-only snapshot for an independent journal merge.
- A snapshot is a point-in-time copy. Deleting a memory on one machine does not erase copies on another machine or in older files. A local record of the forgotten identity prevents accidental reimport of that same memory. Protect and retire old files accordingly.
