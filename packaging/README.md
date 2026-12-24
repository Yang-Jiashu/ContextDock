# Standalone desktop and CLI

[Stable releases](https://github.com/Yang-Jiashu/ContextDock/releases/latest) · [Verify a download](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/signing.md) · [Desktop updates](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/updates.md)

Opening a standalone binary without arguments starts the personal desktop window. Use `--help` for the CLI or `--lang zh desktop` for Chinese controls. Python installations can open the same window with `contextdock desktop` if Tk is available. The [desktop guide](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/desktop.md) covers local and phone access.

For a local chat, start the service and choose **Connect an agent** in the browser. For a phone session, choose your assistants in the desktop window before starting. **Set API** configures a model for this session. See [API connections and named profiles](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/providers.md) and [DeepSeek Harness setup](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/deepseek-harness.md). Keep keys on the computer.

## Desktop icons

Windows embeds the Frost icon directly in the EXE. For Finder, use the matching `-app.zip`, extract it and copy **ContextDock.app** to Applications. Use the original `.tar.gz` for terminal commands and update staging. A local ad hoc signature on a Mac application does not identify a publisher. Check the release notes before opening it.

The optional Linux `-desktop.tar.gz` contains the same verified executable, the Frost icon and `install-desktop.sh`. Verify the archive against the official checksums first. Then extract it and run `sh install-desktop.sh` as your desktop user. The launcher appears in the application menu. Repeat after an upgrade. To uninstall, remove `contextdock/contextdock`, `contextdock/LICENSES.txt`, `applications/org.contextdock.ContextDock.desktop` and `icons/hicolor/512x512/apps/org.contextdock.ContextDock.png` under `$XDG_DATA_HOME` (default `~/.local/share`). Personal records live separately.

## Get a build from GitHub Actions

Open **Actions → Test and package ContextDock**, select the run for your commit and look under **Artifacts**. A push to `main` or a manual run builds native executables. Releases reuse the green run on the tagged commit.

Each platform publishes its artifact after its own tests and packaging checks pass. Check that the entire run passed before redistributing a download. Artifacts expire according to repository settings. GitHub sign-in may be required to download them.

| Platform | [GitHub runner](https://github.com/actions/runner-images#available-images) | File |
| --- | --- | --- |
| Linux x64 | `ubuntu-22.04` | `contextdock-linux-x86_64` |
| Windows x64 | `windows-2022` | `contextdock-windows-x86_64.exe` |
| macOS Apple silicon | `macos-15` on the first attempt, `macos-26` on rerun | `contextdock-macos-arm64` |
| macOS Intel | `macos-15-intel` | `contextdock-macos-x86_64` |

Each artifact includes `LICENSES.txt` with the project notice and license, Python license and dependency notices. The standalone executable also prints this file with `--licenses`. Keep the notices when redistributing the binary.

Unzip the artifact and check its SHA-256 digest in the extracted directory. The executable contains its Python runtime. Git must be available on PATH for linked Git worktrees to share a journal.

- Linux — `sha256sum -c contextdock-linux-x86_64.sha256`
- macOS — `shasum -a 256 -c contextdock-macos-arm64.sha256` or `shasum -a 256 -c contextdock-macos-x86_64.sha256`
- Windows PowerShell — compare `(Get-FileHash .\contextdock-windows-x86_64.exe -Algorithm SHA256).Hash` with the first field of `Get-Content .\contextdock-windows-x86_64.exe.sha256`.

Artifacts may lose Unix executable permissions. On Linux or macOS run `chmod +x <filename>`. Place the verified executable in a permanent location and run it from the project root. With a platform-specific filename use `/path/to/contextdock-linux-x86_64 init codex --absolute-paths`, substituting your actual executable. For a portable configuration, make `contextdock` available on the MCP client's PATH and start the client in the project root. Keep machine-specific settings private. Run `demo` to check the installation.

## Verify the publisher and build source

Use the [verification guide](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/signing.md) to check the **extracted executable** before opening it. For official builds the CI workflow checks all four SHA-256 digests and requests GitHub build provenance. Verify the executable against the expected commit using `gh attestation verify`. When GitHub cannot issue a proof, the run summary says **No verified provenance**. A matching checksum alone only establishes consistency with the supplied digest.

Windows Authenticode and Apple Developer ID signing with notarization require [publisher credentials](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/signing.md#maintainers). Builds with no credentials for a platform have no publisher signature for that platform. Check the signing step and the operating system's assessment for the specific download. Only redistribute tested files from a trusted source.

For future stable releases, standalone desktop users can opt into [update checks and verified downloads](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/docs/updates.md). Opening the new version requires confirmation.

## Build and check an executable

Use the target OS and CPU and a clean Python 3.13 environment with Tk. On macOS, use the [python.org installer](https://www.python.org/downloads/macos/) with its own Tcl/Tk frameworks. The build check rejects a Python linked to Apple's system Tcl/Tk. From the repository root, replace the Linux filename below with the file for your platform.

```sh
python -m pip install . pyinstaller==6.22.3
python packaging/freeze.py
python packaging/check_launcher.py --binary dist/contextdock-linux-x86_64
python packaging/smoke.py dist/contextdock-linux-x86_64
```

Reinstall the package after source changes before rebuilding. The Tk check loads Tcl on the build computer and inspects the PyInstaller archive for the desktop modules, Tk extension, startup hook and Tcl/Tk data. It requires no display. It cannot verify how the window renders. To check that manually, run the executable with no arguments on a computer with a desktop session.

The smoke check verifies the checksum and bundled web assets, creates a temporary Codex configuration, exchanges Unicode handoffs between processes and runs two MCP clients. It tests local persistence after a restart and pairs two test clients through a temporary loopback HTTPS proxy. These checks use temporary data and require no live AI account, Tailscale login or external notifications.

## What CI checks

- Each CI run tests the installed wheel on Ubuntu 24.04 with Python 3.11, 3.12 and 3.13.
- All four native runners also install the wheel on Python 3.13 and run the desktop controller, CLI, local API, goals, backup and restore, vault, import, search, scheduling, worker, pairing, notification, update and signing tests. Permission checks use the platform's capabilities. Some tests skip when symbolic links or optional tools are unavailable.
- The Quickstart check runs each host's launcher in a temporary home, cancels before installation and tests menu routing with a simulated command runner. It also runs the bundled watch demo against the installed wheel using a scripted local reply. The Linux runner uploads the shared Quickstart ZIP.

## Personal launcher

Build the launcher from a clean checkout in a Python 3.11+ virtual environment. These commands install the wheel for verification and produce a ZIP containing the wheel, launch scripts, watch demo, user guide and license files. The first run downloads dependencies after confirmation. The launcher does not need a global ContextDock installation.

```sh
python -m pip wheel --no-deps . --wheel-dir dist
python -m pip install dist/contextdock-3.5.0-py3-none-any.whl
python packaging/build_quickstart.py
python packaging/check_launcher.py
```

See the [Windows, macOS and Linux instructions](quickstart/README.md). Extract the entire launcher ZIP and keep the wheel in the same folder as the scripts.
