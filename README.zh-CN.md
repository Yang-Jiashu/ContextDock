<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/readme/frost-zh-compact.webp">
    <img width="100%" src="docs/readme/frost-zh.webp" alt="ContextDock · 个人助理 · 你忙的时候，也有人替你留心。">
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong><a href="#下载">下载</a></strong> · <a href="#差一点">短片</a> · <a href="#手机远程管理">手机</a> · <a href="#cli-与-mcp">CLI</a>
</p>

**ContextDock 是运行在你电脑上的个人助理。** 小渡把你授权的邮件、日历和 Agent 对话连起来，记得你为什么改了主意。日程有变，它能替你挪动待办。需要你拍板时，它带着依据来问。

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme/debut-zh-compact.webp">
  <img width="100%" src="docs/readme/debut-zh.webp" alt="小渡在输入时找到相关记忆。18:09 的车能早到 13 分钟，18:39 的车会迟到 17 分钟。">
</picture>

## 差一点

**17:40，离出发还有 29 分钟。** 前两次排练，小林都回了「下次一定」。今晚是朋友阿言的首演。小渡翻出两次邀约，对照周会和车次，只问了一句。

> 要不要把周报先发给大家，问问今晚能不能改成书面同步？

<a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-MemoryGraph.mp4">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/brand/memory-graph.jpg">
    <img width="100%" src="docs/brand/memory-graph.webp" alt="短片《差一点》片段。图谱连起 4 月 25 日、5 月 9 日的婉拒和 5 月 18 日的首演。点击下载全片。">
  </picture>
</a>

<p align="center"><strong><a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-MemoryGraph.mp4">下载全片 · 60 秒</a></strong> · <a href="docs/first-song.md">复跑这一个月</a> · <a href="docs/brand/film-credits.txt">署名</a></p>

第六位同事临时反悔，之前的批准随即失效，周会保留。短片是剧情演绎。配套实验用本地 Qwen3、虚构行程和隔离的邮件与日历服务，加速回放了 30 天。

## 一封邮件里，哪个时间跟我有关？

春季联展发来了通知。你只能选一幅作品，还要在截止前确认。小渡把原话、条件和换算后的本地时间放在一起，备好一份核实用的草稿。

<p align="center"><a href="docs/quiet.md"><img width="438" src="docs/readme/matters-zh.png" alt="本机模拟邮件示例。春季联展的单选条件、截止时间、原文和仅跟进这件事的授权入口。"></a></p>

| 后来发生了什么 | 小渡怎么处理 |
| --- | --- |
| 你答应发一份资料，后来只找回一部分 | 分开记录承诺、部分交付和对方回执。对方致谢后停止催办，保留未核实部分。 |
| 两封同名通知说的是不同申请 | 区分账户、会话和事项编号。你给第一件事的授权只用于第一件事。 |
| 同一次构建失败，邮件通知了几次 | 对照仓库、运行编号和重试结果。恢复后撤回未完成的自动待办，新的失败单独判断。 |

**3.5 新增** · [开启 Gmail 正文模式](docs/google.md) · [接入 GitHub Actions](docs/operations.md#跟进-github-actions-失败) · [查看边界与复跑步骤](docs/quiet.md)。图中是虚构的展览通知。所有功能都需要你主动选择来源，自动跟进还需单独授权。

## 你关心的是外公今晚能不能接孩子

夜班前，你问过两次代接资格。托管机构的登记表写着「已通过」，邮件却写着「未通过」。小渡把两份原文和你上次的问题放在一起。同一家机构的美术班招生审核留在后台。

| 你做过什么 | 小渡下次怎么做 |
| --- | --- |
| 在不同日期对两次例行缺报点「少看此类」 | 收起同类提示，新的证据冲突仍会单独判断 |
| 允许跟进一个主题 30 天 | 维护一条无日期的私人待办，资料撤回时收回未完成项 |
| 同一主题最近三个有完成记录的日期，都在下午勾选任务 | 下次你授权排期时优先试下午，仍遵守日历和明确指令 |

电脑端 **今天 → 秘书 → 主动发现**，默认关闭。[看实际界面和用法](docs/quiet.md) · [复跑长期对照实验](docs/quiet-evaluation.md)

## 换个 Agent，接着上次的事聊

从 Codex 的答复里记下「赶 18:09 的车」，问 Claude 时附上这条记忆。打开[图谱](docs/graph.zh-CN.md)，沿实线能找到原答复，沿虚线能看出哪次请求带上了它。

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme/graph-zh-compact.png">
  <img width="100%" src="docs/readme/graph-zh.png" alt="上下文图谱里的首演目标、车次、Codex 答复和 Claude 复核。18:09 这条记忆连接了两次问答。">
</picture>

<sub>「今天」和图谱截自 v3.3.0 网页版，使用同一组示例记录和脚本回复。浏览图谱无需调用模型。</sub>

## 授权一次，把这 45 分钟留出来

「明天留 45 分钟核对合同。」晨会延长一小时，小渡读到更新后，把原来那条私人待办挪到 11 点。当天实在排不下，再请你决定。

<a href="docs/autonomy.md"><img width="100%" src="docs/readme/schedule-zh.svg" alt="排期示意。晨会延长至 11:00，核对合同从 10:00 移至 11:00，仍然只有一条待办。"></a>

[排期授权](docs/autonomy.md)只管一项私人待办，最长 31 天，可随时撤回。自动调整需要个人服务运行、轮询开启、日历快照及时更新。排期不会改外部日历、发信、签约或付款。

<details>
<summary><strong>小渡怎么判断哪件事值得打扰你？</strong></summary>

- **找出隐含的关系。** 学校邮件要求代接人登记，家里说外公今晚去接孩子，名字却没填。小渡把[两条原文](docs/semantics.md)放在一起，略过附近球场的预订。你可以驳回错误关联。
- **记住改变的理由。** 从「比较年约报价」改成「先看解约条款」后，[下次复核](docs/secretary.md)沿用新目标，保留不自动签约和付款的限制。
- **只提最值得确认的一项。** 在电脑上打开「今天 → 秘书」，或运行 `contextdock secretary focus`。没有合适的事项时留空。

[12 组隔离场景](docs/secretary-field.md)使用合成数据与本地 Qwen3，合计通过 [264 项检查](docs/secretary-results.json)。[跨年回放](examples/secretary_year.py)使用模拟时钟。

</details>

## 下载

**独立包已包含 Python。** 运行前请核对 [v3.5.0 发布页][release]、[SHA-256][sha] 和[签名状态](docs/signing.zh-CN.md)。Windows 和 macOS 包未做发行商签名。

<p align="center">
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-windows-x86_64.zip"><img width="48%" src="docs/readme/get-win.svg" alt="Windows x64"></a>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64.tar.gz"><img width="48%" src="docs/readme/get-linux.svg" alt="Linux / Ubuntu x64"></a><br>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64.tar.gz"><img width="48%" src="docs/readme/get-arm.svg" alt="macOS · Apple silicon"></a>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64.tar.gz"><img width="48%" src="docs/readme/get-intel.svg" alt="macOS · Intel"></a>
</p>

**桌面图标**　Windows 自带雪花图标。Mac 可下载 [M 系列应用][app-arm] 或 [Intel 应用][app-intel]，解压后将 ContextDock.app 拖到「应用程序」。[Linux 桌面包][menu] 解压后运行 `sh install-desktop.sh`，仅为当前用户添加菜单入口。

解压后打开[桌面窗口](docs/desktop.zh-CN.md)，选择「只在本机 → 启动并打开助理」。输入 **明天下午 3 点提醒我取快递**，核对时间并保存。试这一步无需模型账号。

<details>
<summary>启动命令、接入模型与换机</summary>

| 电脑 | 解压后启动 |
| --- | --- |
| [Windows x64][win] | 双击 `contextdock-windows-x86_64.exe` |
| [Mac · M 系列][arm] | `./contextdock-macos-arm64` |
| [Mac · Intel][intel] | `./contextdock-macos-x86_64` |
| [Linux / Ubuntu x64][linux] | `./contextdock-linux-x86_64` |

- **接入模型**　在电脑上选择[连接 Agent](docs/providers.zh-CN.md)，可用 Codex、Claude Code、DeepSeek、Ollama 或自定义 API。外部服务会收到你发给它的内容，也可能收费。
- **连接记录**　先预览，再授权[个人数据源](docs/stream-sources.zh-CN.md)或 [Gmail 与 Google 日历](docs/google.md)。识别不同措辞的[本地模型复核](docs/semantics.md)需单独开启。
- **升级换机**　等任务结束，停止服务和执行器。分别备份[个人空间](docs/backup.zh-CN.md)、[项目记录](docs/project-backup.zh-CN.md)和[项目附属个人数据](docs/attached-backup.zh-CN.md)。[更新](docs/updates.zh-CN.md)后重新配对手机，开启提醒并重连自定义 API。
- **隐私**　个人空间和项目默认分开。普通空间、默认个人备份和来源缓存都是明文。请妥善保管，了解[加密库的适用范围](docs/vault.zh-CN.md)。

</details>

## 手机远程管理

出门后可以用手机流量访问。电脑保持唤醒并运行服务。两端加入同一 [Tailscale](https://tailscale.com/download) 私网，启用 MagicDNS、HTTPS 和 Tailscale Serve。在电脑选择只读或可操作权限，通过[连接检查](docs/phone-check.zh-CN.md)后扫码配对。

**iPhone** 用 iOS 16.4+ 的 Safari 添加到主屏幕，从图标启动后再配对。**安卓**用 Chrome 打开。任务完成提醒使用网页推送。[蜂窝网络及锁屏送达](docs/phone-field.zh-CN.md)仍待双真机验证。若系统仍显示旧图标，请移除主屏幕快捷方式，重新添加、配对并开启通知。

<details>
<summary>原生测试包、通知与撤销访问</summary>

- [Android 8+ 测试 APK][android] 每次构建使用不同测试签名，先断开配对并卸载旧测试版。
- iOS 17+ 可用 Xcode [从源码构建](mobile/ios/README.md)。[未签名 IPA][ios] 需自行配置描述文件并签名。[模拟器包][sim] 仅供 Mac 上的 Xcode Simulator 使用。
- 可操作权限覆盖整个空间。用电脑端[撤销访问](docs/devices.zh-CN.md)。服务重启或会话过期后，重新配对并开启[任务提醒](docs/remote.zh-CN.md)。

</details>

## CLI 与 MCP

已有 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)，在解压的[源码][source]目录中运行。也可下载[中文启动包][starter]或 [wheel][wheel]。

```sh
uv tool install .
contextdock --lang zh personal --open
```

在另一个终端运行 `contextdock demo --board`。它在临时项目里演示两个 MCP 客户端的交接，无需模型密钥。按 Ctrl+C 退出。

[24 个 MCP 工具](docs/projects.zh-CN.md) · [CLI 与 JSON 接口](docs/context.zh-CN.md) · [长期记忆](docs/memory.zh-CN.md) · [DocThinker](docs/docthinker.zh-CN.md) · [双人接力](docs/relay.zh-CN.md)

---

[使用指南](docs/personal.zh-CN.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [品牌素材](docs/brand/README.md)

**[授权](LICENSE)**　源码公开，仅非商业用途可免费自部署。企业内部业务、收费服务、转售及商业集成均须事先[取得书面授权](https://github.com/Yang-Jiashu/ContextDock/issues/new?template=licensing.yml)，费用或分成另议。此前按 [Apache-2.0](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/LICENSE) 发布的版本保留原许可。

[release]: https://github.com/Yang-Jiashu/ContextDock/releases/tag/v3.5.0
[win]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-windows-x86_64.zip
[arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64.tar.gz
[intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64.tar.gz
[linux]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64.tar.gz
[starter]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-Starter.zip
[sha]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/SHA256SUMS
[source]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0.zip
[android]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-android-test.apk
[ios]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-ios-unsigned.ipa
[sim]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-ios-simulator.zip
[wheel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/contextdock-3.5.0-py3-none-any.whl
[app-arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64-app.zip
[app-intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64-app.zip
[menu]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64-desktop.tar.gz
