# 用手机管理电脑上的 Agent

[English](remote.md) · [扫码快速入门](../README.zh-CN.md#手机远程管理) · [选择执行器与自定义 API](providers.zh-CN.md) · [双真机蜂窝网络与锁屏验收](phone-field.zh-CN.md)

电脑负责保存记录和运行 Agent。手机通过私有 HTTPS 连接这一台电脑上的一个项目。外出前，在电脑旁完成配对和通知测试，再关掉手机 Wi-Fi，用移动数据刷新一次页面，确认可以访问。

<p>
  <img src="remote-pair-zh.png" width="245" alt="手机打开配对页面，输入电脑终端显示的 10 位一次性码">
  <img src="remote-dashboard-zh.png" width="245" alt="配对后查看各个 Agent 的任务进度，开启并测试完成提醒">
  <img src="remote-result-zh.png" width="245" alt="点按模拟通知后，查看任务编号、标题和完成摘要">
</p>

上图用浏览器模拟手机，演示配对、查看进度和打开任务结果。示例使用模拟项目与推送数据，未验证真机送达。请在自己的手机上点「测试」确认通知可用。

## 同一地址切换项目

切换项目或重启电脑端服务后，请重新打开页面，确认项目名再操作。新版网页会停止旧标签页的同步。旧通知无法打开新会话中同号的任务或提醒。要查看原结果，请重新进入原工作区。

手机应用请与服务端一起更新。旧版应用删除记忆时若没有提供版本号，新版服务端会拒绝操作。如果电脑端刚刚更正过记忆，请刷新并核对新内容，再决定是否删除。

## 安装和升级

Windows、macOS 和 Linux 都可以用 Python 3.11 及以上版本安装。升级前先用 `contextdock info` 找到现有数据库，停止客户端和服务后备份。选择与原安装方式相同的一项。

| 安装方式 | 电脑端操作 |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | 在解压后的新源码目录中执行 `uv tool install .`。升级用 `uv tool install --force .`。 |
| Python 虚拟环境 | 在已激活的环境里执行 `python -m pip install --upgrade ./contextdock-3.0.0-py3-none-any.whl`。如果下载的是源码，在源码目录用 `python -m pip install --upgrade .`。 |
| 独立程序 | [按电脑系统和处理器选择构建](../packaging/README.md)。保留原可执行文件路径，或更新 MCP 客户端配置中的路径。 |

用 `contextdock --version` 确认运行的是 3.0.0，再进入项目目录执行 `contextdock doctor` 并重启客户端。所有终端都要使用同一份项目和数据目录。

**Windows PowerShell** 中可用 `Get-Command contextdock` 检查路径。uv 安装后找不到命令时，运行 `uv tool update-shell` 后重开终端。若安装的是独立程序，可直接用完整路径，例如在项目目录运行 `& "C:\Tools\ContextDock\contextdock-windows-x86_64.exe" --lang zh remote --edit`，先按实际位置修改路径。

## 从手机流量访问

1. 在电脑和手机上[安装并连接 Tailscale](https://tailscale.com/download)，加入同一个私有网络。在[管理页](https://login.tailscale.com/admin/dns)开启 MagicDNS 和 HTTPS 证书。电脑域名会进入公开证书日志，避免用敏感信息命名设备。
2. 确认电脑有 Tailscale Serve 使用权限。在项目根目录执行 `contextdock --lang zh remote --edit`。去掉 `--edit` 可限制为只读并保留通知。电脑必须保持唤醒，命令和 Tailscale 连接都要保留。
3. 扫描电脑终端里的二维码，或打开显示的 HTTPS 网址。二维码只含网址。iPhone 需先在 Safari 点「分享」→「添加到主屏幕」，从图标启动后再配对，才能接收通知。安卓可直接用 Chrome，也可先安装网页应用。
4. 每台手机输入一个不同的 10 位一次性码，保留开头的 0。点「配对这台设备」。不要分享配对码或终端截图。所有码都在启动后 10 分钟失效。

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `--hours` | 24 | 服务有效时长，从启动起计，1 到 168 小时 |
| `--devices` | 2 | 生成 1 到 5 个一次性码，每次新配对消耗一个 |
| `--https-port` | 8443 | Tailscale Serve 的 HTTPS 端口，与已有服务冲突时可换一个未占用端口 |

Tailscale Serve 只为私网启动前台转发。请勿开启 Funnel 或公网端口转发。浏览器在同一主机名的 HTTPS 端口间共享 Cookie，请勿在这个主机名下运行不可信服务。

所有可编辑手机共用 `phone` 身份，也能完成或释放之前由 `phone` 领取的任务。请只授权可信设备。在手机上点「断开」撤销当前设备，或在电脑终端按 Ctrl+C 结束全部连接。重启服务后需要重新配对并开启通知。

## 让两个执行器分工

在电脑上安装并登录需要的 CLI，确保可执行文件在项目目录外且位于 PATH。启动远程服务时，可同时启动两个执行器并指定名字。若已启动服务，可选择下面的独立终端方式，保留现有配对。

```sh
contextdock --lang zh remote --edit --worker codex=analyst --worker claude=reviewer
```

省略 `=名字` 时，执行器默认名为 `codex` 或 `claude`。只使用一个模型时删掉另一组 `--worker` 参数。关闭服务会停止随它启动的执行器，可能中断进行中的任务。

**独立终端方式** · 保持 `contextdock --lang zh remote --edit` 运行，在同一项目目录另开两个终端，各运行一条命令。每个执行器使用独立的名字。

```sh
contextdock worker codex --name analyst
```

```sh
contextdock worker claude --name reviewer
```

1. 在手机上找到标有「执行器在线」的 `analyst`，点「交接」。正文写“下一页使用游标，空游标表示结束。请考虑重复数据。”，后续任务标题写“列出三条分页验收条件”，然后发送。
2. 在「协作任务」中打开对应待领取任务。已有任务可点「指派」或「改派」选择 `analyst`。指派只设置接收人。点「交给 analyst 执行」，检查预览中的执行程序和发送内容，再点「确认派发」。调用可能计费。
3. 执行器有 2 分钟领取。文件冲突或执行器忙碌可能使请求过期。过期后核实状态再派发。改派会取消排队中的请求。等待结果时可关闭网页，请保持电脑服务运行。
4. 执行器成功后将文字答复写入任务结果。在通知打开的结果窗口或已完成任务上点「交接结果」。草稿会带上任务编号、执行者、标题和结果。核对并删去敏感内容，选 `reviewer` 作为接收方，按需修改复核任务再发送。要运行模型，还需单独确认派发。

<img src="remote-followup-zh.png" width="270" alt="模拟手机交接草稿，把 Codex 的分页检查结果交给 Claude 复核">

草稿只在本机页面中编辑。点「发送交接」后，项目成员可读取正文。这里的截图使用模拟数据。

执行器在临时空目录中调用 CLI。Claude Code 关闭工具和 MCP。Codex 使用只读沙箱，关闭 Shell、浏览器、插件和网页搜索等功能。ContextDock 仅将任务标题、声明的文件路径，以及创建任务时关联的原始交接正文（含 Agent 编写的交接）传给 CLI。它不会附上文件内容或整个项目记录，也不会控制已有 IDE 会话或修改源码。请勿提交密钥或敏感内容。执行器需要支持这些限制选项的 CLI 版本。失败时检查阻塞记录、登录状态和 CLI 版本。

参见[交接与 Codex 网关指南](agent-runtime.zh-CN.md)，可核对 Agent 创建的交接，或配置兼容 Responses API 的服务。

独立启动时，加上 `--once` 会等到首个明确派发的任务，处理一次后退出。`--interval 4` 设置轮询秒数，`--timeout 600` 设置单次模型调用超时秒数。可按 Ctrl+C 停止执行器。

## 完成通知

在「任务完成提醒」点「开启」，授予通知权限，再点「测试」。iPhone 需要 iOS 16.4 或以上版本及主屏幕网页应用。安卓需要支持 Web Push 的浏览器、可用的推送服务和系统通知权限。手机关闭页面后仍可接收通知，实际送达依赖网络、系统设置和浏览器推送服务。

订阅后，项目中任何 Agent 正式完成任务都会触发推送，包括调用 MCP 的 `task_finish` 或命令行的 `contextdock task finish`。普通进展、文字里写“完成”和历史导入不会触发。推送仅含任务编号及完成状态，不含项目名、标题或正文。点通知时需要手机仍能通过私网连接电脑，才能加载结果。

## 连接排障

- **打不开网址**。检查两端 Tailscale 在线，手机可访问电脑的 HTTPS 端口，且电脑未休眠。Windows 默认的 Tailscale CLI 路径为 `C:\Program Files\Tailscale\tailscale.exe`。可运行 `& "C:\Program Files\Tailscale\tailscale.exe" status` 检查。macOS 和 Linux 可运行 `tailscale status`。
- **配对码无效**。检查码是否已用、过期或漏掉开头的 0。若连续输错多次，稍候一分钟再试。没有可用码时，回到电脑重启服务。
- **测试未送达**。检查浏览器与系统的通知权限、专注模式和省电设置。电脑和手机都需要能连接浏览器的推送服务。重启服务后需重新开启通知。

## 已有私有 HTTPS 反向代理

若已有受保护的专用 HTTPS 域名，可自行把根路径转发到同一台电脑的 `http://127.0.0.1:8766`，再运行以下命令，把示例域名改为真实地址。

```sh
contextdock --lang zh remote --origin https://dock.example.com --port 8766 --edit
```

保持代理仅限私网访问，使用设备信任的 TLS 证书。完整保留原始 `Host`（含非默认端口）、`Origin` 和 Cookie。若添加 `X-Forwarded-Proto` 和 `X-Forwarded-Host`，分别设为 `https` 和原始主机名及端口。使用 `--origin` 时省略 `--https-port`。启动时电脑须能从私网直接访问该域名下的 `/health` 并验证 TLS 证书，不能重定向到登录页。用独立主机名承载整个站点，避免与其他服务共享 Cookie 或 Service Worker。该模式由你维护代理，ContextDock 只监听本机回环地址。
