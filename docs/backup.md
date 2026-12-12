# Move your personal assistant to another computer

[简体中文](backup.zh-CN.md) · [Desktop](desktop.md) · [Personal assistant](personal.md)

These local commands work with your private space on Windows, macOS and Linux. They never upload the file. **The backup is unencrypted** and can include personal notes, conversations, selected memories and task results. Use a private folder outside shared repositories and cloud sync. Transfer the file securely. Restore only a file you created and trust. Format and integrity checks cannot verify who made it.

## On the original computer

1. Let important tasks finish. For a final move, stop the service so that no later changes are left behind. A backup can also capture a consistent snapshot while the service is running.
2. Open a terminal in a private local folder. Choose a new filename.

   ```sh
   contextdock backup ./personal.contextdock
   ```

3. Check the returned file path and record counts. Copy this one file to the new computer. Keep the original data until you verify the restore.

The default data folder is `~/.contextdock`. If you already use `CONTEXTDOCK_HOME`, the commands respect it. An explicit `--home` before the command takes priority. Shared project databases are excluded and `--project` is refused.

## On the new computer

Install the same version of ContextDock. Restore **before starting the assistant**. In the folder containing your backup, run these two commands.

```sh
contextdock restore ./personal.contextdock
contextdock desktop
```

If you already started the assistant, choose a fresh local folder instead. Use the same folder every time you start this separate space.

```sh
contextdock --home ./my-new-space restore ./personal.contextdock
contextdock --home ./my-new-space desktop
```

Restore refuses to overwrite or merge an existing personal database. Both commands need a local destination with space for temporary files and support for hard links. If a USB drive lacks this feature, create the backup on the internal drive first, then copy it.

## After restoring

Check memories, goals, to-dos, conversation history and completed answers. Incomplete tasks lose their assignments to running workers. Unfinished chat turns appear as expired. They require a new confirmation to run. The old computer can still finish work it already started. Check its results before sending anything twice.

Model installations and logins, worker credentials, scheduled AI approvals, paired devices and notification subscriptions do not transfer. Reconnect your models, pair each device again, enable notifications and send a test. Review any schedules you want to create again.
