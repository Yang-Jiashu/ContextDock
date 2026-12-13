# Desktop updates

[中文](updates.zh-CN.md) · [Desktop controls](desktop.md) · [Backups](backup.md)

Startup checks and downloads are off by default. In the desktop window, open **Check setup** and click **Check updates** to compare your version with the latest stable release on GitHub. Choose **View release** to read the notes. Python, Quickstart and unsupported platforms can follow the manual installation instructions on the release page.

## Try the new version alongside your current one

The standalone builds for Windows x64, macOS on Apple silicon and Intel, and Linux / Ubuntu x64 support this workflow.

1. Let active tasks finish, stop the service and back up your [personal space](backup.md) or [vault](vault.md).
2. After checking, choose **Download and launch** and confirm the version. ContextDock rechecks the latest release, verifies the download and opens the new executable from a separate directory. If the release changes, verification fails or the old window starts a service, the new executable stays closed.
3. Check the version in the new window. Both versions share the data directory. Run the service in only one window at a time. Close the old window once satisfied. Create a new shortcut if needed. Existing shortcuts still open the old executable.

If the new program fails to open, you can reopen the previous one. **Switching back does not roll back your data.** The older program may be incompatible with newer data. Restore a pre-upgrade backup into a fresh directory and keep the originals until verified.

## Startup preferences

- **Check GitHub at startup** queries the latest stable release when opening the desktop window and alerts you if an update is available.
- On standalone builds, **Download and verify** also prepares the newer release in the background. Click **Launch verified release** and confirm to revalidate online and start it. Disabling startup checks also turns off future automatic downloads.
- Checking requests public release metadata. Downloads also contact GitHub's release asset service. Requests respect configured HTTPS proxies and certificate authorities. ContextDock sends no personal records, pairing codes or GitHub tokens. The services can still see your connection address. Manual checks remain available.

## Command line

Replace `contextdock` below with your executable path, such as `./contextdock-linux-x86_64`.

```sh
contextdock check-update
contextdock stage-update
```

The first command only queries the version. The second requires a supported standalone build and a newer stable release. It downloads, checks and stages the executable, printing its path, version and SHA-256 without launching it. If using a custom `--home`, put that option before the command.

## Storage and trust

The default cache is `~/.contextdock/updates/`. It holds the startup preference, archives and versioned folders named `<version>-<platform>/`. Use a local directory writable only by you with hard link support. If verification fails, close the app and move the affected version's archive and folder aside before trying again, or use the [official releases](https://github.com/Yang-Jiashu/ContextDock/releases). Keep the version you are using.

The updater validates the stable tag, platform, source, size and SHA-256 digest published by GitHub. It accepts only the four expected regular files, then checks the executable's own SHA-256. It runs no installer scripts. These checks depend on the security of the GitHub repository and HTTPS. Publisher signing and operating system notarization are separate protections. Follow your operating system's security prompts.
