# Move your personal assistant to another computer

[简体中文](backup.zh-CN.md) · [Desktop](desktop.md) · [Personal assistant](personal.md)

ContextDock **v3.3.1** can move ordinary and encrypted personal spaces on Windows, macOS and Linux. Version 1.4.1 only handled plaintext backups. ContextDock does not upload these files. Keep them private and only restore files you trust.

**Before upgrading to 3.3.1**, stop all older clients and save a separate backup with your current version. Keep it for rollback. Personal backups include memory revisions, links and imported references. If you have saved [watches](attention.md), use v3.3.1 on both computers to keep the watch settings and links. Project journals and DocThinker source databases need their own backups. Never open an upgraded space with a 1.x client. It cannot enforce the new retirement rules.
Use a separate [encrypted project backup](project-backup.md) for shared notes, tasks and project memory. If you used `contextdock --project DIR personal`, also make a [private backup for that project](attached-backup.md).

**Source connections stay on the original device.** [Proactive reviews](stream-mind.md) keep paths, cached evidence, feedback, model suggestions and plans on that computer. Reconnect sources on the destination. Explicitly saved memories and to-dos move like other personal records.

Personal backups in 3.3 include [commitments](secretary.md), owner-recorded checkpoints, preference history and withdrawals, reviews and ordinary reminders. [Local delegation](autonomy.md) grants, temporary work blocks and their audit records stay on the host. Check the next review time after restoring, reconnect sources, pair phones and authorize any new blocks.

## Choose the space you want to move

| Source | Create the file | Restore on the new computer |
| --- | --- | --- |
| [Encrypted space](vault.md) | `contextdock backup --vault ./personal.cdvault` | `contextdock restore --vault ./personal.cdvault` |
| Ordinary space, encrypted export | `contextdock backup --encrypt ./personal.cdenc` | `contextdock restore --encrypt ./personal.cdenc` |
| Older plaintext file | Keep the existing file private | `contextdock restore ./personal.contextdock` |

In the desktop window, select the space first. Under **Check setup** choose **Back up vault** or **Encrypted backup**. Use the CLI to restore the file.

- **Encrypted space** uses its original passphrase. A locked vault can be copied without entering it. Verify the copy with a test restore into a fresh directory. Start with **Encrypted space** selected or run `contextdock personal --vault`. See [vault migration and limits](vault.md).
- **Ordinary space** stores its working database in plaintext. The `--encrypt` option protects your export with a separate backup passphrase. The instructions below cover this option. A plain `contextdock backup` without either flag produces a readable SQLite file.

**Changing from ordinary to encrypted storage?** Stop the original service and run `contextdock personal --create-vault --import-existing` once on the computer that holds your records. This copies the data into a fresh vault and leaves the original plaintext file in place. Thereafter the two spaces are independent. Use `--vault` to move the encrypted one. If both spaces exist, the desktop preselects the vault and `contextdock personal` without flags opens the ordinary space.

## On the original computer

1. Let important tasks finish. For a final move, stop the service so that no later changes are left behind. A backup can also capture a consistent snapshot while the service is running.
2. Open a terminal in a private local folder outside shared repositories and cloud sync. Choose a new filename.

   ```sh
   contextdock backup --encrypt ./personal.cdenc
   ```

3. At the prompt, enter and confirm a unique passphrase of at least 12 characters. Save it separately in a password manager. **A lost passphrase cannot be recovered.** Keep it out of commands and shell history.
4. Check the returned file path and record counts. Transfer the single file securely. Keep the original data until you verify the restore.

The default data folder is `~/.contextdock`. If you already use `CONTEXTDOCK_HOME`, the commands respect it. An explicit `--home` before the command takes priority. The standalone commands on this page exclude project databases. Only the separate `--attached` mode accepts `--project` for personal backup and restore.

## On the new computer

Install the same version of ContextDock. Restore **before starting the assistant**. In the folder containing your backup, run the first command, enter the original passphrase, then start the assistant after a successful restore. Leave **Encrypted space** unchecked to open the restored ordinary space.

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

## What `--encrypt` protects

- The exported file uses AES-256-GCM with a fresh salt and nonce per backup. The key is derived locally with scrypt (N = 131072, r = 8, p = 1). Allow about 128 MiB for key derivation. The snapshot must be smaller than 64 GiB.
- The live database, temporary working copies on the computer and older plaintext exports remain unencrypted by ContextDock. Use full-disk encryption and keep your data directory private. The filename, file size and record counts in the terminal remain visible.
- Both commands need local space for temporary files and support for hard links at the destination. If a USB drive lacks this feature, create the backup on the internal drive first, then copy it.

## After restoring

Check memories, goals, to-dos, conversation history and completed answers. Incomplete tasks lose their assignments to running workers. Unfinished chat turns appear as expired. They require a new confirmation to run. The old computer can still finish work it already started. Check its results before sending anything twice.

Model installations and logins, worker credentials, scheduled AI approvals, paired devices and notification subscriptions do not transfer. Reconnect your models, pair each device again, enable notifications and send a test. Review any schedules you want to create again.
