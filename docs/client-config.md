# Share an MCP configuration across checkouts

[简体中文](client-config.zh-CN.md) · [Supported clients](projects.md#connect-a-project)

## Portable setup

Install ContextDock on each computer. Check that the client can find the trusted `contextdock` command on its `PATH`. Start the client from the project root. Run these commands there, choosing the clients you use.

```sh
contextdock init codex claude cursor --dry-run
contextdock init codex claude cursor
contextdock doctor
```

New entries launch `contextdock --project . --agent NAME serve`. The dot resolves in the server’s working directory at launch. Use `contextdock --agent reviewer config` to print the corresponding stdio entry without writing any files. Project configurations omit machine-specific paths by default. Terminal diagnostics like `doctor` and `init` include local paths. Check them before sharing logs.

- **Default storage.** Each workstation keeps its own local journal. To bring existing records to a new machine, [move your project data](project-backup.md).
- **Data inside the checkout.** If you use `contextdock --home ./journal init codex` from the project root, the entry passes `--home ./journal`. Use the same home for all commands. Prefer private storage outside the checkout for shared or synchronized folders.
- **Custom data outside the checkout.** When setup sees an external `--home` or `CONTEXTDOCK_HOME`, the portable entry adds `serve --require-home-env`. Set `CONTEXTDOCK_HOME` in the **client process** to your intended absolute data directory on that computer. The server will refuse to start if the variable is missing or relative. Check which directory the client uses, especially if you have multiple journals.

Review the `launch_modes` and `notices` returned by `init`. Restart the client and verify a known project record with `context_get`. The local `doctor` check never executes client commands.

## Clients with a different working directory or PATH

If the client starts in another directory, cannot inherit your environment, or you use a standalone executable named for your platform, explicitly pin this computer’s paths. For a standalone build, substitute its actual executable name for `contextdock` below.

```sh
contextdock init codex --absolute-paths --dry-run
contextdock init codex --absolute-paths
contextdock --agent reviewer config --absolute-paths
```

The resulting entry contains local executable, project and optional data paths. Keep it private. Update pinned paths if the project moves. Matching registrations from previous versions remain intact. To switch modes, back up the settings, remove just the existing `contextdock` server entry and rerun the preview. Review any custom options before restoring them.

## Keep local data out of Git

`init` includes `.gitignore` in its preview. Applying setup appends missing rules for `/.contextdock-id` and `/.contextdock/`. For a custom in-project home, it also protects the journal naming pattern, local registry, SQLite sidecars and personal storage files in that location. Other databases and generated MCP settings remain visible to Git.

Ignore rules cannot untrack committed files or cover arbitrary export filenames. Keep backups and plaintext handoffs outside the repository. Check `git status --short` before committing.
