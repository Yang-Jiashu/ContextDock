# Move your personal assistant to another computer

[简体中文](backup.zh-CN.md) · [Desktop](desktop.md) · [Personal assistant](personal.md)

**Version note**  Encryption requires the development build. Version 1.4.1 only supports plaintext backups and restores. You can also create an encrypted file in **Check setup → Encrypted backup** on the desktop. Restore it with the CLI.

Windows, macOS and Linux can create a local snapshot of your personal notes, conversations, memories and task results. ContextDock never uploads the file. **Use `--encrypt` for private data.** Without it, the backup is a readable SQLite file. ContextDock reserves the `.cdenc` extension for encrypted backups. Keep both kinds of backups private and restore only your own trusted files.

## On the original computer

1. Let important tasks finish. For a final move, stop the service so that no later changes are left behind. A backup can also capture a consistent snapshot while the service is running.
2. Open a terminal in a private local folder outside shared repositories and cloud sync. Choose a new filename.

   ```sh
   contextdock backup --encrypt ./personal.cdenc
   ```

3. At the prompt, enter and confirm a unique passphrase of at least 12 characters. Save it separately in a password manager. **A lost passphrase cannot be recovered.** Keep it out of commands and shell history.
4. Check the returned file path and record counts. Transfer the single file securely. Keep the original data until you verify the restore.

The default data folder is `~/.contextdock`. If you already use `CONTEXTDOCK_HOME`, the commands respect it. An explicit `--home` before the command takes priority. Shared project databases are excluded and `--project` is refused.

## On the new computer

Install the same version of ContextDock. Restore **before starting the assistant**. In the folder containing your backup, run the first command, enter the original passphrase, then start the assistant after a successful restore.

```sh
contextdock restore --encrypt ./personal.cdenc
contextdock desktop
```

If you already started the assistant, choose a fresh local folder instead. Use the same folder every time you start this separate space.

```sh
contextdock --home ./my-new-space restore --encrypt ./personal.cdenc
contextdock --home ./my-new-space desktop
```

For **older, unencrypted backups**, omit `--encrypt` and use the original filename, for example `contextdock restore ./personal.contextdock`. A wrong passphrase or a modified encrypted file stops the restore before installing a database. Restore refuses to overwrite or merge an existing personal database.

## What encryption protects

- The exported file uses AES-256-GCM with a fresh salt and nonce per backup. The key is derived locally with scrypt (N = 131072, r = 8, p = 1). Allow about 128 MiB for key derivation. The snapshot must be smaller than 64 GiB.
- The live database, temporary working copies on the computer and older plaintext exports remain unencrypted by ContextDock. Use full-disk encryption and keep your data directory private. The filename, file size and record counts in the terminal remain visible.
- Both commands need local space for temporary files and support for hard links at the destination. If a USB drive lacks this feature, create the backup on the internal drive first, then copy it.

## After restoring

Check memories, goals, to-dos, conversation history and completed answers. Incomplete tasks lose their assignments to running workers. Unfinished chat turns appear as expired. They require a new confirmation to run. The old computer can still finish work it already started. Check its results before sending anything twice.

Model installations and logins, worker credentials, scheduled AI approvals, paired devices and notification subscriptions do not transfer. Reconnect your models, pair each device again, enable notifications and send a test. Review any schedules you want to create again.
