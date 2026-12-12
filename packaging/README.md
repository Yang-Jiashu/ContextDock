# Standalone CLI

Opening a standalone binary without arguments starts the personal desktop window. Use `--help` for the CLI or `--lang zh desktop` for Chinese controls. Python installations can open the same window with `contextdock desktop` if Tk is available. The [desktop guide](../docs/desktop.md) covers local and phone access.

Build on the OS and architecture that will run the executable. From the repository root in a fresh Python 3.12 environment, run these commands. Replace the filename for your platform.

```sh
python -m pip install . pyinstaller==6.22.3
python packaging/freeze.py
python packaging/smoke.py dist/contextdock-linux-x86_64
```

Reinstall the package after source changes before rebuilding. The smoke check verifies the checksum and dashboard asset, creates a temporary Codex config, reads a Unicode handoff across processes and runs two MCP clients against the bundled server. It also starts the bundled remote server with a temporary loopback HTTPS proxy. Two test clients pair, share a task and sign out. No API key, Tailscale login or external notification is required.

GitHub Actions tests the installed wheel on Linux with Python 3.11–3.13 and runs remote access tests on Windows and macOS with Python 3.12. A manual run or a pushed `v*` tag also builds these downloads under **Artifacts** after the tests pass.

| Runner | File |
| --- | --- |
| Ubuntu 22.04 x64 | `contextdock-linux-x86_64` |
| macOS 15 Apple silicon | `contextdock-macos-arm64` |
| Windows Server 2022 x64 | `contextdock-windows-x86_64.exe` |

Each artifact includes `LICENSES.txt` with the project notice and license, Python license and dependency notices. The standalone executable also prints this file with `--licenses`. Keep the notices when redistributing the binary.

Unzip the artifact and check its SHA-256 digest in the extracted directory. The executable contains its Python runtime. Git must be available on PATH for linked Git worktrees to share a journal.

- Linux — `sha256sum -c contextdock-linux-x86_64.sha256`
- macOS — `shasum -a 256 -c contextdock-macos-arm64.sha256`
- Windows PowerShell — compare `(Get-FileHash .\\contextdock-windows-x86_64.exe -Algorithm SHA256).Hash` with the first field of `Get-Content .\\contextdock-windows-x86_64.exe.sha256`.

Artifacts may lose Unix executable permissions. On Linux or macOS run `chmod +x <filename>`. Move the verified binary to a permanent location before running `init` because MCP clients store the absolute path. Run `demo` to check the installation.

These builds have no publisher signature or notarization. A digest distributed beside a binary detects corruption but cannot authenticate its author. Use a trusted workflow run or build from source. This workflow does not publish releases.

## Personal launcher

Build the launcher from a clean checkout with Python 3.11 or later. These commands produce a ZIP containing the wheel, launch scripts, user guide and license files. The first run downloads dependencies after confirmation. The launcher does not need a global ContextDock installation.

```sh
python -m pip wheel --no-deps . --wheel-dir dist
python packaging/build_quickstart.py
```

See the [Windows, macOS and Linux instructions](quickstart/README.md). Extract the entire launcher ZIP and keep the wheel in the same folder as the scripts.
