# 出门前检查手机连接

[English](phone-check.md) · [桌面设置](desktop.zh-CN.md) · [设备管理](devices.zh-CN.md)

在 ContextDock 2.0.0 的电脑控制窗口中选 **手机只读** 或 **手机可操作**，启动前点 **连接自检**。按提示处理后再检查一次。找到可用端口后，窗口会在下次启动时使用建议端口。

自检只读取这台电脑的 Tailscale 状态和现有 Serve 配置，不启动监听、不改动网络设置。结果里不含主机名、设备列表或私网网址。程序依次检查 8443、8444、8843 端口的路由冲突。检查时不会预留端口，证书能否签发、手机能否连通仍需启动后验证。

## 在终端检查

```sh
contextdock --lang zh phone-check
```

命令运行成功时，结果中的 `ready` 仍可能为 `false`。请按 `message` 的提示处理后再检查。看到 `ready` 为 `true` 后，启动时填入返回的 `https_port`。例如，建议端口为 8444 时，请保持[电脑端个人助理](personal.zh-CN.md#手机配对和提醒)运行，在另一个终端启动手机只读访问。

```sh
contextdock personal --remote --read-only --https-port 8444
```

## 根据检查结果处理

| `step` | 在电脑上操作 |
| --- | --- |
| `install` | [下载 Tailscale](https://tailscale.com/download)，确保终端可运行 tailscale 命令，再重开 ContextDock。 |
| `login` | 启动并登录 Tailscale，确认电脑和手机已加入同一私网。 |
| `dns` 或 `https` | 请网络管理员在 [DNS 设置](https://login.tailscale.com/admin/dns)核对 MagicDNS 和 HTTPS 证书。证书中的设备域名会进入公开证书日志。 |
| `serve` | 检查 Tailscale 版本和账号的 Serve 权限。 |
| `ports` | 请管理员核对已有 Serve 配置。必要时在终端用 `--https-port` 指定其他允许使用的端口，保留已有路由。 |

**在手机上实测**　启动手机访问，按[配对与通知步骤](personal.zh-CN.md#手机配对和提醒)开启提醒。关掉手机 Wi-Fi，保持 Tailscale 连接，用流量刷新并发送测试通知。电脑要保持唤醒和联网，无需开放公网端口或启用 Funnel。
