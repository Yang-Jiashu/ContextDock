# Move a project to a new computer

[简体中文](project-backup.zh-CN.md)

Use **project backup** when the new computer needs your existing task board, note IDs and complete decision history. The archive represents one point in time. Changes on the two computers will diverge if both stay active.

- To merge reviewed records into an existing project, follow the [plaintext transfer guide](transfer.md). `export --notes-only` writes journal notes. `export --full` also includes all versions of shared memories.
- Move the default private assistant with [personal backup](backup.md). For the assistant opened with `contextdock --project DIR personal`, use the [separate encrypted companion](attached-backup.md) before resuming work.
- **Compatibility**. ContextDock 2.4.0 can restore older project archives. It writes a newer snapshot format to verify the matching private archive. Upgrade the receiving computer first. The original 2.2.0 downloads cannot read that format.
- Copy or clone your working files separately. A Git clone carries no ContextDock journal.

## On the original computer

Install the same updated build of ContextDock on both computers. Stop workers and other writers and check any pending external actions. Run this command from a private local directory outside the repository. Replace the example project path with your checkout.

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
```

Choose a unique passphrase of at least 12 characters at the hidden terminal prompt. Store it in a password manager. **There is no password recovery.** An existing file is never replaced. Write the archive on a local filesystem with hard-link support such as NTFS, APFS or ext4, then transfer the finished file securely. Keep the original journal until you verify the result.

## On the new computer

Start with an existing checkout and a **fresh ContextDock journal**. Run the preview before connecting clients or starting workers.

```sh
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
contextdock --project ./new-checkout info
contextdock --project ./new-checkout memory list
contextdock --project ./new-checkout task list
```

Enter the passphrase for each restore command. The preview authenticates the archive and checks the restore in a rolled-back transaction. Compare `notes`, `tasks`, `memories` and `revisions` with the original report. If the destination already has history, select a fresh project or a separate data home with `--home`. Keep using that home for subsequent commands and clients.

Check a known decision with `contextdock --project ./new-checkout memory history 1`, substituting its ID. The original project label survives for deduplication, even under a new folder name. Update MCP clients to use the new path and restart them.

## What changes hands

- The archive contains **all shared journal text**, including anything previously sent from personal memory, summaries, relative file references, inactive memory revisions, source links, original IDs, import origins and retry keys. Forgetting a memory leaves a deletion marker for retries. Earlier backups can still contain its text.
- Open and completed tasks retain their task versions and journal revisions. Each interrupted claim becomes open, with one new blocker note and one task version increment. The `reopened` count predicts those extra notes. Check the old computer for side effects before claiming again.
- Private memory tables, worker credentials, phone pairings, pending dispatches, live leases and tool configurations stay behind. No work starts automatically.
- The archive uses scrypt and AES-256-GCM with an authenticated project-specific header. A wrong passphrase, damaged archive or incompatible record stops the restore. Only restore trusted files. Plaintext staging uses private temporary files that are removed on normal completion or error. The local project database remains plaintext. Protect both computers and the data directory with disk encryption.

## Automation

A prompt requires an interactive terminal. Otherwise the CLI exits immediately. Use `project backup FILE --passphrase-stdin` or `project restore FILE --passphrase-stdin --dry-run` with a protected pipe providing a single UTF-8 line. The CLI reads it once with no confirmation. Use at least 12 characters and at most 4096 bytes. Keep passphrases out of arguments, logs and repositories. Test a restore before relying on a backup.
