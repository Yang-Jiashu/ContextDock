# Manage your computer's agents from a phone

[中文说明](remote.zh-CN.md) · [Quick start](../README.md#use-your-phone) · [Harnesses and API settings](providers.md) · [Two-phone field test](phone-field.md)

The computer stores the journal and runs the agents. Your phone connects to one project over private HTTPS. Before leaving home, pair your phone, test notifications, turn off Wi-Fi on the phone and refresh the page over cellular data.

## When you switch projects

After switching projects or restarting the computer service at the same address, open a fresh page and check the project name before confirming a task. Updated browsers stop syncing the old tab. An earlier notification cannot open a task or reminder in the new session, even if its number matches. Reopen the original workspace to review the result.

Upgrade the phone companion alongside the server. Older apps that omit the memory version cannot delete a record on the updated server. If the computer changed a memory after you opened it, refresh and review the new text before deciding whether to delete it.

## Install or upgrade

Use Python 3.11+ on Windows, macOS or Linux. Before upgrading, locate the database with `contextdock info`, stop running clients and services, then back it up. Use the same installation method as before.

| Method | On the computer |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | Run `uv tool install .` in the extracted source directory. Use `uv tool install --force .` for upgrades. |
| Virtual environment | Activate it and run `python -m pip install --upgrade ./contextdock-2.4.0-py3-none-any.whl`, or run `python -m pip install --upgrade .` from source. |
| Standalone | [Choose a build for your OS and CPU](../packaging/README.md). Keep the original executable path or update your MCP configurations. |

Check `contextdock --version` for 2.4.0, run `contextdock doctor` in your project and restart your clients. Use the same project and data directory in every terminal.

In **Windows PowerShell**, check the installed path with `Get-Command contextdock`. After a uv install, run `uv tool update-shell` and reopen PowerShell if needed. If using a standalone build, you can invoke it by absolute path from the project directory, for example `& "C:\Tools\ContextDock\contextdock-windows-x86_64.exe" remote --edit`. Substitute your actual path.

## Connect over cellular data

1. [Install Tailscale](https://tailscale.com/download) on both devices and connect to the same tailnet. Enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). The computer's DNS name appears in public certificate logs. Avoid sensitive device names.
2. Check that the computer can use Tailscale Serve. In the project root, run `contextdock remote --edit`. Omit `--edit` for read-only access and notifications. Keep the computer awake, the command running and Tailscale connected.
3. Scan the QR code or open the displayed HTTPS URL. The QR code contains only the URL. For iPhone notifications, use **Share → Add to Home Screen** in Safari and open the icon before pairing. On Android use Chrome or install the web app first.
4. Enter a different 10-digit code on each phone, keeping any leading zeros. Tap **Pair this device**. Protect terminal screenshots and codes. All unused codes expire ten minutes after startup.

| Option | Default | Purpose |
| --- | --- | --- |
| `--hours` | 24 | Session lifetime from startup, 1–168 hours |
| `--devices` | 2 | Generate 1–5 codes, one per new pairing |
| `--https-port` | 8443 | Tailscale Serve HTTPS port. Choose another unused port if needed. |

Tailscale Serve starts a foreground route private to the tailnet. Keep Funnel and public port forwarding off. Cookies are shared across HTTPS ports on the same hostname. Do not run an untrusted service on any other port of that hostname.

All phones with edit access share the `phone` identity and can finish or release tasks previously claimed by `phone`. Only pair trusted devices. Tap **Disconnect** to revoke this phone or press Ctrl+C in the terminal to stop all connections. Pair again and re-enable alerts after a server restart.

## Use two workers

Install and sign in to the CLIs you want to use on the computer. Put their executables on PATH outside the project. Start the remote service and name two workers in one command. If the service is already running, the separate terminal option below lets you keep the current pairing.

```sh
contextdock remote --edit --worker codex=analyst --worker claude=reviewer
```

Omit `=name` to use the default worker names `codex` and `claude`. To use one model, remove the other `--worker` pair. Stopping the remote service stops workers launched with it and may interrupt ongoing tasks.

**Separate terminals** · Keep `contextdock remote --edit` running. Open two more terminals in the same project, run one command per terminal and use distinct worker names.

```sh
contextdock worker codex --name analyst
```

```sh
contextdock worker claude --name reviewer
```

1. On the phone, find `analyst` with the **Worker active** badge. Tap **Handoff**. Enter “An empty cursor ends pagination. Consider duplicate rows.” and use “List three pagination acceptance criteria” for the follow-up task title. Send the handoff.
2. Find the open task under **Tasks**. For existing tasks, use **Assign** or **Reassign** to choose `analyst`. This only sets the recipient. Tap **Run with analyst**, review which CLI will run and what it will send to the model, then tap **Confirm dispatch**. Model charges may apply.
3. Workers have two minutes to claim a dispatch. File conflicts or a busy worker may delay pickup. After expiry, review the status before dispatching again. Reassignment cancels a queued run. You can close the page while waiting. Keep the computer service running.
4. On success the text appears in the task result. Tap **Hand off result** on a completed task or in the result opened from a notification. Review the draft, which includes the task ID, owner, title and result. Remove sensitive content, choose `reviewer`, edit the follow-up task and send. Dispatch requires a separate confirmation.

The CLI runs in an empty temporary directory. Claude Code runs with tools and MCP disabled. Codex uses a read-only sandbox with shell, browser, plugins and web search disabled. ContextDock sends the task title, declared file paths and the original handoff text linked to the task, including agent-authored handoffs. It never attaches file contents or full project history, controls an open IDE or edits code. Leave out secrets. If a run fails, check blocker notes, CLI login and support for the required restrictions in your CLI version.

See the [handoff and Codex gateway guide](agent-runtime.md) for an agent-to-agent example and optional Responses provider settings.

For a separately launched worker, use `--once` to wait for the first explicit dispatch, process it and exit. `--interval 4` sets the polling interval in seconds and `--timeout 600` sets the per-call timeout in seconds. Stop a worker with Ctrl+C.

## Completion alerts

Under **Task completion alerts**, tap **Enable**, grant permission and tap **Test**. iPhone requires iOS 16.4+ and a Home Screen web app. Android requires a Web Push browser, a reachable push provider and system notification permissions. Alerts can arrive while the page is closed. Delivery depends on network access, OS settings and browser push services.

After subscription, any newly completed task in this project triggers an alert, including completions through MCP `task_finish` or CLI `contextdock task finish`. Progress notes and imported history never trigger alerts. Push messages include the task number and completion status. Project names, task titles and results stay out of the notification. Opening it to load the result requires a working private connection to the computer.

## Troubleshooting

- **Cannot connect**. Confirm that Tailscale is connected on both devices, that the phone can reach the HTTPS port and that the computer is awake. For a default Windows install, run `& "C:\Program Files\Tailscale\tailscale.exe" status` in PowerShell. On macOS or Linux use `tailscale status`.
- **Invalid code**. Check expiry, reuse and leading zeros. After repeated failures, wait one minute. Restart the command on the computer if all codes are spent.
- **No test notification**. Check browser and OS permissions, focus modes and power saving. Both devices need access to the browser's push service. Re-enable alerts after a restart.

## Existing private HTTPS proxy

If you already operate a protected HTTPS reverse proxy, forward a dedicated hostname's root to `http://127.0.0.1:8766` on the same machine and substitute your domain below.

```sh
contextdock remote --origin https://dock.example.com --port 8766 --edit
```

Keep the proxy private. Use a certificate trusted by the phone. Preserve the original `Host` including any non-default port, `Origin` and cookies. If setting `X-Forwarded-Proto` and `X-Forwarded-Host`, use `https` and the original host with its port. Omit `--https-port` with `--origin`. At startup the computer must reach `/health` directly over private HTTPS, validate the certificate and receive a response without a sign-in redirect. Dedicate the hostname to this app so cookies and the service worker stay separate from other sites. ContextDock listens on loopback and leaves proxy management to you.
