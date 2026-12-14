# Merge project history between computers

[简体中文](transfer.zh-CN.md) · [Project workspace](projects.md) · [Project memory](project-memory.md)

Use a reviewed JSON snapshot to bring shared history into an **existing** project. To move the whole project journal with its task records to an empty workspace, use an [encrypted project backup](project-backup.md). Copy or clone the code separately.

## On the sending computer

**Choose what to share before writing any plaintext.** A bare `contextdock export FILE` exits with an error and creates no file. Update older scripts to include an explicit scope. Start with `--dry-run` for counts, flags and a SHA-256 digest. It does not print bodies or write a file.

| What to share | Option | Contents |
| --- | --- | --- |
| Journal notes | `--notes-only` | v1 notes for any client, including 2.0 |
| Notes and shared memory | `--full` | v2 with every memory revision, or v1 if no memory exists |

**Full exports include retired text, archived and expired decisions**, authors, editors, timestamps, expiry and links to source notes. A notes-only export can still contain copied conversations, file names, shared decisions and references to memory IDs. Review both kinds of snapshot before sending.

From the project directory, choose a new filename in a private directory outside the repository. Use a filesystem that supports hard links. For a notes-only handoff, replace `--full` with `--notes-only` on both lines.

```sh
contextdock export ../handoff.json --full --dry-run
contextdock export ../handoff.json --full
```

Review the preview before running the second command. If an agent could still be writing, compare the preview digest with the final file. The credential checker screens project and personal writes, JSON imports and exports, including earlier versions. It recognizes common patterns such as JWTs, Slack tokens, AWS access key IDs and password assignments. It cannot recognize every secret. Old records stay on disk until removed. If you find an exposed credential, revoke or rotate it and check previously shared copies.

- Private spaces, personal memory tables, local request keys and code files stay on the sending machine. Task events travel as historical notes. Imports never claim tasks, start agents or execute instructions.
- If `blocked` is true, check `issues` and `flagged`. Detection of local paths, credentials and invalid file references is incomplete. To deliberately omit flagged entries, add `--skip-unsafe` to both commands, keeping the same scope. If one revision or its source note is flagged the entire memory is omitted. Check `memories_skipped` before relying on the result.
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
