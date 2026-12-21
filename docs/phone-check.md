# Check the phone connection before leaving home

[简体中文](phone-check.zh-CN.md) · [Desktop setup](desktop.md) · [Manage paired devices](devices.md)

In ContextDock 2.4.0, select **View on phone** or **Full access** on the computer. Before starting the service, choose **Check connection**. Follow the suggested action and repeat the check. When a port is available, the desktop window uses it for the next startup.

The check reads Tailscale status and existing Serve routes on this computer. It opens no listener, changes no network settings and returns no hostnames, device lists or private URLs. It checks for route conflicts on ports 8443, 8444 and 8843 in that order. It cannot reserve a port, test your phone or prove that a certificate will be issued.

## From the terminal

```sh
contextdock --lang en phone-check
```

Check the JSON field `ready`. The command can complete successfully with `ready: false`. Follow `message` and check again. When ready, use the returned `https_port` at startup. For example, if the result is 8444, keep your [local personal session](personal.md#pair-a-phone-and-enable-alerts) running and start a read-only phone session from another terminal.

```sh
contextdock personal --remote --read-only --https-port 8444
```

## If the check needs attention

| Step | What to do |
| --- | --- |
| `install` | [Download Tailscale](https://tailscale.com/download) and make its CLI available on the computer. Reopen ContextDock. |
| `login` | Start Tailscale and sign in. Join the same private network on both devices. |
| `dns` or `https` | Ask the network administrator to check MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). A certificate puts the device DNS name in public certificate logs. |
| `serve` | Check that Tailscale is current and your account can use Serve. |
| `ports` | Review existing Serve routes with the network administrator. Use a different permitted port via `--https-port` if needed. Keep other routes intact. |

**Test on the phone.** Start phone access, [pair and enable alerts](personal.md#pair-a-phone-and-enable-alerts), then switch off Wi-Fi while keeping Tailscale connected. Refresh over cellular and send a test notification. Keep the computer awake and online. No public port forwarding or Funnel is needed.
