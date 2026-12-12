# 用 ContextDock 安排一天

[English](personal.md) · [返回首页](../README.zh-CN.md) · [编程项目远程管理](remote.zh-CN.md)

电脑保存你的记录。只在电脑上管理待办和偏好时，不需要手机、Tailscale 或 AI 账号。需要模型回答时再接入 Codex 或 Claude。

<p>
  <img src="personal-phone-zh.png" width="245" alt="今天的任务和对话入口">
  <img src="personal-reminder-zh.png" width="245" alt="核对自动识别的提醒时间">
  <img src="personal-chat-zh.png" width="245" alt="从 Codex 切换到 Claude 接力回答">
</p>

上图用浏览器模拟手机，问答为测试示例。实际通知需要在自己的设备上验证。

## 安装和升级

**快速启动包** · 完整解压 Quickstart 后，按[启动说明](../packaging/quickstart/README.md)选择你的系统。若你想在命令行使用完整功能，可按下表安装。


Windows、macOS 和 Linux 都可以用 Python 3.11 或以上版本运行。升级前先停止服务和客户端，备份原来的数据目录。默认目录是 `~/.contextdock`，Windows 下通常是 `%USERPROFILE%\.contextdock`。请保护好备份，里面可能有私人内容。

| 你使用的安装方式 | 在电脑上操作 |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | 在解压的源码目录执行 `uv tool install .`。从旧版升级用 `uv tool install --force .`。 |
| Python 虚拟环境 | 在已激活的环境里执行 `python -m pip install --upgrade ./contextdock-0.6.0-py3-none-any.whl`。从源码安装则在源码目录用 `python -m pip install --upgrade .`。 |
| 独立程序 | [按系统和处理器选择构建](../packaging/README.md)。升级时保留原路径，或更新已有 MCP 客户端的启动路径。 |

用 `contextdock --version` 确认版本为 0.6.0。Windows PowerShell 找不到命令时，若用 uv 安装，可执行 `uv tool update-shell` 后重开终端。独立程序可按实际路径启动，例如 `& "C:\Tools\ContextDock\contextdock-windows-x86_64.exe" --lang zh personal --open`。

## 先试三句话

在电脑终端运行 `contextdock --lang zh personal`。在 10 分钟内打开终端打印的一次性链接，或启动时加上 `--open` 自动打开浏览器。本机模式默认生成一个链接，会话持续 24 小时。此时服务仅监听电脑本机的 `127.0.0.1`。使用期间保持终端开启，按 Ctrl+C 停止。

| 试着输入 | 你可以做什么 |
| --- | --- |
| 记住我喜欢简短回答 | 核对草稿，把偏好保存为一条记忆。 |
| 明天下午3点提醒我取快递 | 核对日期和时间后保存待办。想收到提醒，还要开启通知。 |
| 今天有什么安排 | 查看今天的概览。 |

这些功能使用本地规则。没有模型时，页面不会生成 AI 回复。时间解析使用浏览器当前的 UTC 偏移，跨时区或切换夏令时时，请额外核对草稿中的日期和时间。本机模式的凭证仅保存在当前标签页，关闭后可能需要重启服务并重新配对。请保留该标签页。在网页右上角打开设置，点「开启通知」，授权后点「发送测试」。

## 让两个模型接力

在电脑上安装并登录所需的 Codex CLI 或 Claude Code，确保终端可运行相应命令。停止原服务后执行下面的命令。只想用 Codex 时删掉 `--worker claude`。

```sh
contextdock --lang zh personal --worker codex --worker claude
```

1. 选 Codex，输入“我只有半小时，帮我列一份准备出门的清单”。勾选想分享的记忆，例如“我喜欢简短回答”。
2. 预览本次会发送的内容，确认无误再发送。模型调用可能计费。执行器只回复文字，不会替你操作其他应用。
3. 收到回复后，在同一段对话换成 Claude，输入“把上面的清单压缩成最重要的三项”。再次预览并确认。不同模型只能看到这次提交给它的内容。

每次输入最多 2,000 字，每条记忆最多 500 字，每次最多选 20 条。发送正文总长上限为 4,000 字，最多带上最近 4 轮能完整放下的已完成问答。太长时请减少记忆或缩短输入。预览有效期 5 分钟。更换执行器或删除已选记忆后，请重新预览。页面可查看最近 20 段会话，每段最近 30 轮。能看到的历史与实际发给模型的内容有所不同，请以预览为准。

## 手机配对和提醒

1. 在电脑和手机上[安装并连接 Tailscale](https://tailscale.com/download)，登录同一个私有网络。在[管理页的 DNS 设置](https://login.tailscale.com/admin/dns)开启 MagicDNS 和 HTTPS 证书。电脑域名会记录在公开证书日志中，避免用私人信息命名设备。
2. 在电脑按 Ctrl+C 停止本机服务，再运行以下命令。只用待办、概览和记忆时可执行 `contextdock --lang zh personal --remote`。保持电脑唤醒、联网和服务运行。

   ```sh
   contextdock --lang zh personal --remote --worker codex --worker claude
   ```

3. 用手机扫码或打开终端中的私网网址。iPhone 需要通知时，请使用 iOS 16.4 或以上版本的 Safari，点「分享」→「添加到主屏幕」，从主屏幕图标打开后再配对。安卓可用 Chrome。
4. 每台手机输入一个不同的 10 位一次性码，保留开头的 0。想在电脑同时使用时，在电脑浏览器打开相同的私网网址，输入另一组码。启动后 10 分钟内完成配对。默认生成 3 个码，服务从启动起有效 24 小时。可用 `--devices`（1 至 5）和 `--hours`（1 至 168）调整。请勿转发链接、配对码或终端截图。
5. 在网页右上角打开设置，点「开启通知」，授予系统权限后点「发送测试」。出门前可关掉手机 Wi-Fi，用移动数据刷新一次页面，确认能够访问。

订阅后可接收待办到期和任务完成提醒。通知不含正文，打开页面才能查看详情。请在到期前订阅。已完成或已删除的待办不会再触发提醒。电脑长时间休眠会错过通知，超过到期时间 5 分钟的提醒不会补发。重要事项请另设系统闹钟。重启服务后需重新配对并订阅。[私有 HTTPS 代理与排障](remote.zh-CN.md#已有私有-https-反向代理)

## 谁能看到记录

- **默认个人空间**与启动命令时所在的编程项目分开。个人记录保存在数据目录下的 `personal/assistant.sqlite3`。数据目录优先采用全局 `--home` 参数，其次是 `CONTEXTDOCK_HOME`，默认是 `~/.contextdock`。换目录会打开另一份数据。
- **所有配对设备**都能查看和编辑这个空间内的个人数据。只配对自己的可信设备。Cookie 在同一主机名的 HTTPS 端口之间共享，避免在该主机名下运行不可信服务。
- **明确选择项目**时，例如在项目目录运行 `contextdock --lang zh --project . personal --worker codex`，确认发给模型的内容及所选记忆副本会写入该项目共享的交接和任务记录。能读取这些记录的 Agent 和用户也能看到副本。不要在共享项目中发送私人资料。
- **共享和备份**。待办和单独保存的记忆不在普通项目笔记导出中。对话发送后，其交接正文可能随项目记录导出。完整备份请在服务停用后复制数据目录。
- **删除一条记忆**不会清除已写入对话、交接或任务历史的副本，也不能撤回已发给模型提供方的内容。预览时请同时检查最近问答中是否已包含这些信息。

想查看当前空间的任务管理页，可在已配对的网址打开 `/board`。原有的 `remote`、`phone`、`board` 和 MCP 接口仍然可用。
