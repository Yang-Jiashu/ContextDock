<p align="center">
  <strong><a href="README.md">English</a></strong> · <a href="#下载">下载 v2.2.0</a> · <a href="docs/graph.zh-CN.md">图谱</a> · <a href="#手机远程管理">手机配对</a> · <a href="docs/projects.zh-CN.md">MCP</a>
</p>

<h1 align="center"><img src="src/contextdock/icon-192.png" width="36" alt=""> ContextDock</h1>
<p align="center"><strong>换个 Agent，接着做。重要的决定，下一次对话也找得到。</strong></p>

开发把支付重试上限改成了两次，测试却还在按旧规则写用例。用 **ContextDock** 把决定、验证结果和待办放进同一个项目。换工具、开新会话，下一位 Agent 也能查到最新版本和修改依据。

小渡把个人长期记忆留在你的电脑上。你可以让不同的 Agent 通过 MCP、CLI 或 JSON Lines 接手同一个项目。配置好私网后，电脑保持在线，你能在手机上核对交接内容、派发任务、接收完成提醒。

[下载 v2.2.0][release] · [手机配对](docs/phone-check.zh-CN.md) · [长期记忆](docs/memory.zh-CN.md) · [连接 DocThinker](docs/docthinker.zh-CN.md) · [24 个 MCP 工具](docs/projects.zh-CN.md#24-个-mcp-工具)

[![小渡的记忆工作区，使用示例数据](docs/brand/memory-v2.zh-CN.webp)](docs/memory.zh-CN.md)

## 试一次从开发到测试的交接

[安装后](#下载)，在一个空的测试目录执行下面四行。`backend` 和 `qa` 是两个本地身份。示例会实际写入项目记录，无需模型密钥。独立版请把 `contextdock` 换成解压后的可执行文件路径。

```sh
contextdock --agent backend memory publish "支付失败最多重试两次。" --kind decision
contextdock --agent backend handoff "支付失败时已验证第一次重试，请检查第二次重试失败后是否停止。" --task "验证支付重试上限" --to qa
contextdock --agent qa find "支付失败"
contextdock --agent qa --lang zh brief
```

`find` 会同时找到规则（`source=memory`）和交接原文（`source=note`）。`brief` 把交给 QA 的任务和最新决定放在前面，合并自动进度记录。想查旧版本时，用 `contextdock memory history 1`，把 `1` 换成实际记忆编号。

### 让 Codex 起草，换 DeepSeek 复核

在同一个对话里选 Codex，让它根据刚才的重试规则起草测试用例。再切到 DeepSeek，问它“连续失败三次，会漏掉哪条断言？”在预览里核对接收方、模型和附带的历史，再确认发送。要一次安排好两步，也可以用[双人接力](#双人接力一人起草一人复核)。

**当前主分支的新功能**，v2.2.0 下载包尚未包含。在本仓库根目录运行 `uv run contextdock --lang zh personal --open`，点 **连接 Agent**。可以同时启动多个助手，切换时保留草稿。

[![电脑端实拍。选择 DeepSeek API，核对模型 ID 和服务地址，输入密钥后可以测试连接](docs/showcase/providers-zh.png)](docs/providers.zh-CN.md)

- **已经装了执行器**，选 Codex、Claude Code 或 [DeepSeek Harness](docs/deepseek-harness.zh-CN.md)。也能接入本机 Ollama 和受信任的 stdio 外部程序。
- **只有 API 密钥**，选 DeepSeek API 或自定义 API，填写服务地址、模型 ID 和密钥。支持 Chat Completions、Responses 和 Messages。测试连接只查询模型列表，不发送对话。
- **经常切换服务**，用 [CLI 命名配置](docs/providers.zh-CN.md)复用设置。界面输入的密钥仅本次使用。配对手机可以从已启动的助手中选择，不能查看密钥或修改网关。

内置助手处理已授权的文字任务，模型服务可能计费。要让编辑器里的 Agent 操作项目，请通过 [MCP](docs/projects.zh-CN.md) 共享任务和记忆。[交接与网关指南](docs/agent-runtime.zh-CN.md)

### 从 v2.1 升级

先[备份个人空间](docs/backup.zh-CN.md)和[项目日志](docs/project-backup.zh-CN.md)。暂停旧执行器，替换程序后重启客户端并刷新手机页面。原有的固定路径配置会保留。

| 如果你在用 | v2.2.0 的变化 |
| --- | --- |
| [明文交接脚本](docs/transfer.zh-CN.md) | 先用 `export FILE --dry-run` 核对数量。写文件须加 `--notes-only` 或 `--full`。后者含归档、过期和已更正的旧正文，请先审阅再分享。 |
| [自动备份](docs/project-backup.zh-CN.md#在自动化中使用) | 无终端时，用 `--passphrase-stdin` 从受保护的管道读取口令。 |
| [编辑器和 MCP 客户端](docs/client-config.zh-CN.md) | 新配置从项目根目录启动，默认通过 PATH 查找 `contextdock`。独立版可用 `init codex --absolute-paths` 固定程序路径。 |
| [大型项目](docs/concurrency.zh-CN.md) | 本机读写采用 WAL。旧项目已有大量记忆时，运行 `contextdock maintain --reindex` 建立索引。 |

[查看全部变化](CHANGELOG.md) · [召回、纠错和归档](docs/project-memory.zh-CN.md) · [提醒和时区](docs/reminder-input.zh-CN.md)

### 换电脑后，接着上次的决定做

可以把项目笔记、任务和每一版决策加密带走。先在旧电脑安装新版，暂停写入，在仓库外运行第一行。把备份和项目文件分别带到新电脑，再运行后两行。将示例路径换成实际项目目录。

```sh
contextdock --project ./old-checkout project backup ./work.cdenc
contextdock --project ./new-checkout project restore ./work.cdenc --dry-run
contextdock --project ./new-checkout project restore ./work.cdenc
```

**如果你在项目内使用个人助理**，其中的私人记忆和待办需要单独加密迁移。两台电脑都用[更新后的源码](docs/attached-backup.zh-CN.md)，趁写入仍暂停，在旧电脑上运行 `contextdock --project ./old-checkout backup --attached ./private.cdenc`。新电脑先恢复共享项目，再恢复私人文件，最后启动客户端。已发布的 2.2.0 下载包还没有此选项。

恢复只接受空项目日志。已领取的任务会重新开放，请先核对旧电脑上的执行结果。两台电脑后续各自工作。[换机指南](docs/project-backup.zh-CN.md) · [旧项目改名后找回记录](docs/project-recovery.zh-CN.md) · [单独备份个人空间](docs/backup.zh-CN.md)

- **多个 Agent 协作**时，用 `--task-version` 传回领取结果中的任务版本。其他任务的变化不会使它跳号。
- **查看召回依据**时，用 `contextdock memory recall "付款失败" --min-score 1.5`。结果会列出命中词和别名。`brief` 优先显示近期仍有效的决策正文。

### 在电脑和手机上接着做

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/showcase/moonrise-mobile-zh.png">
  <source media="(max-width: 600px)" srcset="docs/showcase/dock-mobile-zh.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/showcase/moonrise-zh.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/showcase/dock-zh.png">
  <img width="100%" src="docs/showcase/dock-zh.gif" alt="网页工作区中，小渡跟随选择跳到目标 Agent，原草稿和任务进展保持可见。">
</picture>

<sub>网页实录，示例数据。<a href="docs/showcase/dock-zh.png">晨光</a> · <a href="docs/showcase/moonrise-zh.png">月夜</a> · <a href="docs/showcase/dock-mobile-zh.png">手机晨光</a> · <a href="docs/showcase/moonrise-mobile-zh.png">手机月夜</a> · <a href="docs/brand/README.md">小渡 Dori</a> · <a href="docs/showcase/continuity-zh.png">接着做</a> · <a href="docs/showcase/source-zh.png">记忆来源</a></sub>

### 双人接力，一人起草，一人复核

连接两个 Agent，进入「今天 → 任务动态 → 双人接力」。先看清第二个 Agent 会收到什么，再勾选授权。第一份答复出来后，还有 10 秒可以取消复核。

<picture>
  <source media="(max-width: 600px)" srcset="docs/showcase/relay-mobile-zh.png">
  <img width="100%" src="docs/showcase/relay-zh.png" alt="双人接力预览，核对两位助手和发送范围">
</picture>

[查看两份答复](docs/showcase/relay-done-zh.png) · [接力示例和权限范围](docs/relay.zh-CN.md) · [电脑启动窗口](docs/desktop-window-zh.png)

### 打开「今天」，先看哪件事需要你

- **有任务中断**。点顶部提示，打开未完成的请求，可以把原问题放回草稿。已有草稿会保留。选好接手的 Agent，重新预览后再决定是否发送。
- **有任务在跑**。按「进行中」筛选，查看排队或运行时间。点「已回复」看结果，打开原对话就能继续。
- **想换个 Agent**。点按或滑过输入框下方的 Agent 名称，小渡会跟着移动。草稿和已选记忆都会留下。尚未连接时点「连接 Agent」查看电脑上的操作步骤。
- **想把自己的工具也接进来**。CLI、JSON Lines、Python 和 MCP 客户端可以读写同一个项目的交接记录。个人空间和项目记录默认分开保存。

### 第一次试用，跑一遍搜索回归测试

下载独立程序后，在终端用程序路径加上 `--lang zh demo --regression` 即可试用。已检出源码并安装 [uv](https://docs.astral.sh/uv/) 时，也可在仓库根目录运行下面的命令。首次安装依赖需要联网。

```sh
uv run --locked contextdock --lang zh demo --regression
```

`editor` 发现空关键词会返回全部 3 条笔记，给 `qa` 留下问题和验收条件。`qa` 从自己的队列领取，检查空关键词、正常命中和无匹配三种情况。最后 `editor` 从原交接记录读回 **2/3 → 3/3 通过** 的结果。两个脚本客户端通过真实 MCP 服务交接，测试运行在临时项目中，无需模型账号。示例中的两版搜索函数均已写好。

- [手机只读界面](docs/showcase/view-phone-zh.png) · [电脑派发，手机只看近期对话和完成通知](docs/desktop.zh-CN.md)。断开手机，电脑继续运行。
- [加密空间](docs/vault.zh-CN.md) · 让个人记录在磁盘上保持加密，或为普通空间单独做[加密备份](docs/backup.zh-CN.md)。独立版可开启[自动检查、下载和校验](docs/updates.zh-CN.md)，确认后再启动新版。

## 让自己的工具接入

在装有 ContextDock 的终端中，进入同一个项目目录。下面两条命令模拟不同工具交接，无需模型账号。

```sh
contextdock --agent editor context publish "空关键词应返回零条结果" --task "复核搜索" --to qa --request-id search-1
contextdock --agent qa context snapshot
```

| 想做的事 | 接入方式 |
| --- | --- |
| 让任意语言的程序读写共享记录 | [CLI、JSON Lines、Python 接口](docs/context.zh-CN.md) · [Node.js 双客户端示例](examples/context_client.mjs) |
| 让编辑器和 Agent 读写项目记录 | [MCP 接入](docs/projects.zh-CN.md) · 其他兼容客户端可用 `contextdock config` |
| 在对话里切换不同的模型或程序 | [外部执行器](docs/stdio.zh-CN.md) · [离线摘录](examples/stdio_agent.py) · [本机聊天服务](examples/local_chat_agent.py) |
| 目标应用只有文本输入框 | 用 `contextdock --lang zh brief` 生成交接摘要，核对后粘贴 |

[选择执行器或接入自定义 API](docs/providers.zh-CN.md)。其他工具可按协议接入。外部程序由电脑端显式注册，以本机用户权限运行，只使用自己信任的程序。个人空间默认与项目分开，其他应用的私聊需要主动分享。

## 下载

选一个与你电脑匹配的独立包。解压到固定目录，运行里面的程序，**无需另装 Python**。

| 下载独立包 | 在解压目录启动 |
| --- | --- |
| [Windows x64][win] | 双击 `contextdock-windows-x86_64.exe` |
| [Mac · M 系列][arm] | `./contextdock-macos-arm64` |
| [Mac · Intel][intel] | `./contextdock-macos-x86_64` |
| [Linux / Ubuntu x64][linux] | `./contextdock-linux-x86_64` |

签名和公证状态见[版本说明][release]。运行前请核对[发布来源][release]和 [SHA-256][sha]。已有 Python 3.11+ 也可选用[中文图文启动包][starter]，首次启动需联网下载依赖。

**不用模型也能试。** 打开[桌面窗口](docs/desktop.zh-CN.md)，保留「只在本机」，先不选模型。点「启动并打开助理」，在浏览器输入「明天下午 3 点提醒我取快递」。核对时间并保存，再打开「待办」查看。

想让模型回答，可以在电脑上安装并登录 Codex CLI、Claude Code，或准备一个 [Ollama 本地模型](docs/ollama.zh-CN.md)。停止当前服务，在桌面窗口点「选择模型」，勾选想用的模型，重新启动。云端调用可能产生费用。

## 让两个助手一起检查清单

周末要去湖边拍日出，Codex 列了相机、镜头和电池。把结果交给 Claude 复核，它提醒你再带张存储卡和一块镜头布。两份回答都留在同一步里，检查过再打勾。

<p align="center">
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/showcase/review-zh.png">
  <img src="docs/showcase/goals-zh.gif" width="100%" alt="目标演示。新建三步拍摄计划，让 Codex 列器材清单，确认交给 Claude 复核，在电脑勾选后手机进度更新为 1/3。">
</picture>
</p>

<sub>封面和动图使用真实网页界面、示例数据和模拟回复。<a href="docs/showcase/review-zh.png">查看复核结果静态图</a></sub>

- **从现有资料开始。** [导入清单](docs/bridges.zh-CN.md)支持 Markdown、日历和部分项目导出文件。也可以[从 PDF 和图片提取文字，或用语音起草](docs/capture.zh-CN.md)。
- **挑一步交给模型。** 在[目标](docs/goals.zh-CN.md)里点「交给助理」，预览后立即发送或[预约发送](docs/planner.zh-CN.md)。可单次授权模型[计算金额、推算日期、查找空档](docs/agent-tools.zh-CN.md)。
- **过几天接着做。** 搜索旧对话、目标和记忆，引用需要的片段。进度保存在电脑上，换机前可以[备份并恢复](docs/backup.zh-CN.md)。

## 这条记忆从哪来，后来给过谁？

你记下了“骑行拍照时只带一机一镜”。打开[上下文图谱](docs/graph.zh-CN.md)，点这条记忆。**沿实线回看 Codex 的原答复，沿虚线看发给 Claude 的那次请求。** 记录能证明当时附上了这条偏好，是否采纳还要看回答。

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/showcase/graph-dark-zh-mobile.png">
  <source media="(max-width: 600px)" srcset="docs/showcase/graph-zh-mobile.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/showcase/graph-dark-zh.png">
  <img src="docs/showcase/graph-zh.png" width="100%" alt="上下文图谱示例。拍日出目标关联三个步骤，已完成的器材清单连到两轮问答，高亮路径可选入上下文。">
</picture>

在电脑或配对手机的网页版点顶部**图谱**，选一个起点，点**找路径**，再选终点。想接着问时，可以逐条选择，也可以让小渡推荐相关记录。预览并编辑引用，再追加到草稿。**浏览和整理时不会调用模型。** 升级前没有记录的记忆使用关系会留空。

## 手机远程管理

**手机用流量，电脑在家运行。** 两台设备需要接入同一个 [Tailscale 私网](https://tailscale.com/download)，开启 MagicDNS 和 HTTPS，允许电脑使用 Tailscale Serve。电脑要保持唤醒、联网，保留控制窗口。

1. 电脑选「手机只读」看进度，或选「手机可操作」派发任务。点[连接自检](docs/phone-check.zh-CN.md)，按提示启动。扫码打开私有网址。**iPhone** 用 iOS 16.4+ 的 Safari 添加到主屏幕，从图标启动后再配对。**安卓**推荐 Chrome。
2. 电脑点「显示配对码」。十分钟内给每台设备输入不同的十位码。「手机可操作」会授予整个空间的读写权限。可在电脑[撤销单台设备或生成新码](docs/devices.zh-CN.md)。
3. 在网页设置里开启通知，关闭手机 Wi-Fi，用流量刷新页面并测试锁屏提醒。默认会话 24 小时，服务重启或过期后需重新配对并开启通知。

[配对指南](docs/desktop.zh-CN.md) · [项目任务和完成推送](docs/remote.zh-CN.md) · [Android 测试版](mobile/android/README.md) · [iPhone 客户端源码](mobile/ios/README.md)

## 让多个 Agent 接手同一个项目

Codex 改完分页，Claude Code 补回归测试，Cursor 检查移动端。每个客户端通过 MCP 读写同一份项目记录。在看板点[关系图](docs/showcase/project-graph-zh.png)，就能从一个任务查到谁发起了交接、谁在处理，以及哪些任务提到了同一路径。

[![Atlas 项目看板显示三名 Agent、交接记录和团队任务状态](docs/dashboard-zh.png)](docs/projects.zh-CN.md)

**无需模型就能试交接。** `contextdock demo` 在终端演示两个 MCP 客户端如何交接任务。`demo --board` 再打开可查阅的项目面板，`demo --regression` 则单独演示搜索回归测试。 演示使用临时项目，无需模型密钥。使用独立程序时，把 `contextdock` 换成程序路径。按 Ctrl+C 退出面板。

<details>
<summary><strong>从源码安装，接入自己的项目</strong></summary>

安装 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)，在解压后的[源码][source]目录运行 `uv tool install .`。然后进入要接入的项目根目录，按需选择客户端。先预览改动，核对后再执行后两行。

```sh
contextdock init codex claude cursor --instructions --dry-run
contextdock init codex claude cursor --instructions
contextdock doctor
```

重启客户端，确认项目可信后启用 MCP。也支持 VS Code、Gemini CLI 和 OpenCode。[查看六种客户端配置与 24 个 MCP 工具](docs/projects.zh-CN.md#接入实际项目)。

</details>

**个人空间默认与代码项目分开。** 项目成员可以看到写入项目记录的内容。ContextDock 不会读取其他客户端的私人聊天。指派任务不会自动调用模型。远程执行器提供文字答复，不能接管 IDE。普通空间与默认命令行备份为明文。启用加密空间后，原有的明文文件仍会保留。请勿把密钥交给模型。

[个人助理指南](docs/personal.zh-CN.md) · [设计依据与已有项目接入](docs/personal-agent.zh-CN.md) · [更新记录](CHANGELOG.md) · [参与开发](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

[release]: https://github.com/Yang-Jiashu/ContextDock/releases/tag/v2.2.0
[win]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-windows-x86_64.zip
[arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-macos-arm64.tar.gz
[intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-macos-x86_64.tar.gz
[linux]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-linux-x86_64.tar.gz
[starter]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0-Starter.zip
[sha]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/SHA256SUMS
[source]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v2.2.0/ContextDock-2.2.0.zip
