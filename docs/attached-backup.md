# Move a project's private assistant

[简体中文](attached-backup.zh-CN.md) · [Project migration](project-backup.md) · [Standalone personal spaces](backup.md)

If you started the assistant with `contextdock --project DIR personal`, your saved memories, to-dos, goals and [watches](attention.md) belong to that project's assistant. To move them, create **two separate encrypted files** from the same project. Only the private file contains the assistant's private tables. Anything you previously sent into a shared task or handoff remains in the shared journal.

Use v3.0.0 on both computers when moving watches. Check that `contextdock backup --help` lists `--attached`. The original 2.2.0 downloads lack this option. Older shared archives still restore on updated builds. To migrate the private records as well, make both files again with an updated build.

## On the original computer

Finish or pause work and stop all writers, including agents, before making either file. From a private folder outside the checkout, replace `./old-checkout` with the project path. If you use a custom data directory, include the same `--home DIR` before each command on that computer.

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
contextdock --project ./old-checkout backup --attached ./private.cdenc
```

Choose independent passphrases of at least 12 characters at the hidden prompts. Save them in a password manager. They cannot be recovered. Keep the private file and its passphrase to yourself. Transfer both files securely and keep the originals until you verify the migration. Move the project files separately.

## On the new computer

Choose a fresh journal for the new checkout. Restore the shared file first. Leave all writers stopped until you have checked both restores.

```sh
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
contextdock --project ./new-checkout restore --attached ./private.cdenc --dry-run
contextdock --project ./new-checkout restore --attached ./private.cdenc
contextdock --project ./new-checkout personal --open
```

Compare `memories`, `todos`, `goals` and `turns` with the original private backup report. The preview checks the restore on a disposable copy and prints counts and file information. It omits the record text. Check a familiar memory and a goal in the assistant. Reconnect agents and pair devices separately.

## What to check if the restore stops

- **Missing or different project.** The two files must refer to the same original journal and the same shared records. A matching folder name alone is insufficient. If work changed between backups, stop writers and create a fresh pair.
- **Existing private records or changes after the project restore.** A private restore never merges or replaces existing data. Use a fresh checkout or a fresh `--home DIR` for both restores. Automatic reopening of interrupted tasks by the project restore is supported. Workers, queued dispatches, tool approvals and device credentials do not migrate.
- **Wrong file or passphrase.** Use the private file with `--attached`. A standalone personal backup, vault or project archive cannot substitute for it. Each file is authenticated with AES-256-GCM using a key derived with scrypt.

`--attached` always encrypts the backup. The live project database and temporary working files remain readable by the local user. Use full-disk encryption. For automation, add `--passphrase-stdin` to each backup or restore command and supply a single UTF-8 line from a protected pipe. Keep passphrases out of arguments, logs and shell history.
