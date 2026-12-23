# 《差一点》可复现实验

这个实验把「第一首歌」拆成两个可以验证的决定。客户的总价没变，能不能发？六个人中最后一个反悔了，会议还能不能取消？建议、批准、SMTP 接收、测试邮箱落件、日历修改和同步分别记录。

## 从源码跑一个月

需要 Python 3.11+，以及支持 OpenAI 兼容 JSON Schema 的本地模型服务。实验使用 Qwen3-4B-Instruct-2507 的 Q4_K_M 量化版。模型权重和 llama.cpp 需要另行准备。服务仅监听本机，在一个终端运行以下命令。

```sh
llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf -a Qwen3-4B-Instruct-2507 --host 127.0.0.1 --port 18876 -c 6144 --parallel 1 --temp 0 -s 114
```

在项目根目录另开终端。输出目录请使用新的私有目录，重复运行会替换其中同名的实验文件。

```sh
uv run --locked python examples/first_song.py --model Qwen3-4B-Instruct-2507 --port 18876 --out ./first-song-result
```

也可以在已安装本版本 wheel 的环境里直接运行 `python examples/first_song.py --out ./first-song-result`。两个配套模块需要保留在 examples 目录。模型服务不可用时实验会失败。常规单元测试用替身检查拒绝路径，完整回放实际调用模型。

- `graph.json` 是最后一次从正在运行的案例直接读出的图谱。可与 `trace.json` 里九次独立的 `graph` 读取逐项比较。
- `trace.json` 保存逐步结果、预计拒绝、模型选择、用时和测试邮箱的消息摘要。看 `ok: false` 条目可复核拒绝执行的原因。
- `quote-*.eml` 是供应商发来的合成报价。`delivery-*.eml` 是催办、交付、周报三封实收测试邮件。`reply-*.eml` 是参与者回复。可直接比较邮件标识、附件和各项单价。
- `before.ics` 与 `after.ics` 可用文本工具比较，只有目标会议应变为 CANCELLED。实验另在本机启动一个独立 HTTP 服务，检查 If-Match、回读内容和重复请求。
- `proof.json` 是用于影片的数字摘要。不能据此证明真实客户读信、手机锁屏收件、乘车或到场。

## 时间轴与验收标准

| 时间（UTC+8） | 正向验证 | 反例 |
| --- | --- | --- |
| 4 月 18 日上午 | 模型给出新单价。代码复算并保护测试费。确认后写入项目决策，由新的核价进程读取 | 未批准或项目记忆已被修改时禁止交付 |
| 15:05 | 报价没到，发出一次提醒。批准后发送催价邮件 | 截止前和服务重启后不重复催办 |
| 16:47 至 17:28 | 逐项核对 24 万元预算，确认后向测试客户发送方案与报价 | 测试费从 4 万变为 2 万时，即使总价一致也要拦截。预览后版本变化使批准失效 |
| 4 月 25 日和 5 月 9 日 | 记录两次拒绝同一人的邀请。只在后来出现冲突时提示 | 食堂消息、单纯错过排练和没有冲突的日程都保持安静 |
| 5 月 18 日 17:40 | 由聊天主题在日历中匹配首演，比较 18:09 和 18:39 两条行程。用户还有 29 分钟 | 删除历史或提前结束周会后不打扰 |
| 17:42 至 17:57 | 提取专门标记的进展，预览周报，六人都回复且本人批准后再取消 | 重复、早到、串线、陌生人的回复不算。临时撤回后不能沿用旧预览 |
| 17:59 | 另行预览并更新本机 WebDAV 日历副本 | 文件、版本或目标改变时停止，已同步则不重复 PUT |

所有人名、收件人、日历、报价和行程都是虚构输入。确认由脚本模拟。每一步都重新启动 CLI，沿 30 天时间线推进逻辑时钟，数据库、审批有效期与网络仍使用真实时钟。模拟器只在 127.0.0.1 监听，目标地址使用保留域。测试不需要邮箱密码，也不访问通讯录、线上群组或外部日历。

## 用自己的数据试用

命令形式为 `contextdock --project PROJECT --home HOME case PRIVATE_DIR ACTION`。私人目录要由本人控制，放在共享项目和版本管理以外。只接入已授权的导出或可信同步程序。项目只收到已批准的预算和交接指针。私人数据库保存审批指纹、提醒和本机投递记录。私人提醒可能被已经获准访问个人空间的设备看到。

以 [示例的 setup 函数](../examples/first_song.py) 为配置模板。选好新的 id 后把数据源和权限写进 `config.json`，同一个 id 的配置、目录和回放模式会绑定，变更需另建 id。每个 id 处理一个预算修订和一次周会征询。只需要日程时可以省略预算、催价时间和供应商字段。只用预算时可省略 agenda 及聊天、日历输入。

| 输入 | 契约 |
| --- | --- |
| budget、target、instruction | 金额用整元，单价乘数量得到小计。受保护条目显式设置 protected。模型只能建议其余单价。共享预算序列化上限为 1000 字符 |
| inbox/ | 专门用于这一版报价的可信导出。文件名为本地递增序号，如 1.eml。先写临时文件再改名。报价表字段和主题见 [quote 函数](../examples/first_song.py)。From 与主题只用于匹配，无法验证发件人身份 |
| calendar.ics、agenda | 单次有明确时区的事件。指定可协商的 meeting_uid、owner、roster、async_allowed 和带日期的端到端 routes。可设置 goal、topic、event_uid。自动发现需要同一人不同日期的两次邀请和婉拒，以及未来 30 天唯一标题匹配的活动。重叠候选不猜测，重复事件须先导出为单次实例 |
| chat.jsonl | 每行含带时区的 at、sender、topic、text。只从本地历史重建，最多回看 90 天。移除原始聊天将改变结果。普通聊天内容无权代替确认 |
| weekly.txt | 可选。没有该文件时从最近 50 条项目记录提取最多 8 条显式标记为 `--kind progress --to weekly` 的内容。预览必读，避免过期或不该分享的内容 |
| replies/ | 启用 trusted_reply_export 时，只读可信服务已验证发件人的导出。文件名为 UTC 收信时间加序号，如 20260518095300-1.eml。单一 From 对应 participant，In-Reply-To 必须指向本次周报，纯文本单独回复「确认」才计为通过。其他文字按不同意处理。未经身份验证的普通收件箱不能作为可信导出 |
| 结构化回执 | 未启用上述邮件导出时，由可信同步程序向 chat.jsonl 追加 at、sender、meeting_uid、整数 sequence 和 kind 为 confirm 或 reject 的记录。两个渠道不混计 |
| personal_graph | 新建案例时设为 true，可以在同一 HOME 的个人图谱和获准访问图谱的已配对设备上查看事件摘要。默认关闭。独立案例命令始终可读取本例图谱 |
| personal_alerts | 显式开启后把首次出现的提醒写入本机独立个人空间。使用同一 HOME 启动个人服务，并按原有步骤配对和允许通知。另行验证真机送达 |

### 预览与批准

```sh
contextdock --project PROJECT --home HOME case PRIVATE_DIR propose --model Qwen3-4B-Instruct-2507 --port 18876
contextdock --project PROJECT --home HOME case PRIVATE_DIR apply --confirm DIGEST
contextdock --project PROJECT --home HOME case PRIVATE_DIR check
contextdock --project PROJECT --home HOME case PRIVATE_DIR watch --interval 60
```

`check` 单次检查，`watch` 在前台轮询，首次出现的提醒以 JSON 行输出。两者均不会自动发信或取消会议。`suggest --model NAME --port PORT` 请求一次本地复核。模型只选择建议类型，事实句来自日历、路线和配对过的邀约。用 `followup`、`client`、`weekly`、`cancel`、`sync` 先预览，再用同名命令加 `--confirm DIGEST` 批准。每次预览有效 10 分钟。用 `receipts` 查看 SMTP 接受状态。投递结果不确定时先向服务商核实，禁止盲目重试。

### 接入边界

- 外发邮件需要在 transport 中指定 host、port 以及 ssl 或 starttls，并通过环境变量 CONTEXTDOCK_SMTP_HOST、CONTEXTDOCK_SMTP_USERNAME、CONTEXTDOCK_SMTP_PASSWORD 配置同一账户。勿将凭证写入配置、项目记录或命令行。仅 loopback 测试模式允许使用 `--at`。
- `cancel` 只改本地 ICS。要同步单个私有 WebDAV 文件，另设 CONTEXTDOCK_CALENDAR_URL、CONTEXTDOCK_CALENDAR_USER、CONTEXTDOCK_CALENDAR_PASSWORD。仅支持已有 HTTPS .ics 文件，要求强 ETag 和 If-Match。目标与取消前快照必须逐字节相同。同步会写入整份私人日历，只应连接自己的私有副本。它不会向与会者发送取消邀请。
- 这套流程使用用户接入的本地导出、给定路线和显式的协商权限。案例命令只读指定文件，不会直接登录 Gmail、微信、飞书或自动获取地铁班次。独立个人空间的[数据同步](stream-sources.zh-CN.md)不会把普通收件箱自动当作团队确认渠道。SMTP 被接受不代表对方读过。影片中的交互画面用于呈现 CLI 结果。

## 事件发生时就关联

在第一个终端持续观察已授权的文件。第二个终端可以在任何时刻直接读取已有的关系。

```sh
contextdock --project PROJECT --home HOME case PRIVATE_DIR watch --interval 15
contextdock --project PROJECT --home HOME case PRIVATE_DIR graph
```

每次检查、交接和操作都会更新本机个人库里的事件和关联。文件变化在下一次轮询时发现，命令退出后停止轮询。仅运行 `graph` 不会扫描邮箱、解析日历或补写关联。启用 `personal_graph` 后，网页图谱的最近视图在停留于案例事件时每 12 秒检查一次变化。浏览路径、搜索或选取引用期间会保留原视图。

**回放如何验证时间顺序**

1. 4 月 18 日核价进程已读回交接时，图中有决策到交接、再到核价的边。未到截止时间，图中还没有催价。
2. 4 月 25 日和 5 月 9 日，每次婉拒都已关联到对应的邀请。5 月 11 日才出现匹配的个人安排，尚无出发冲突提醒。
3. 5 月 18 日 17:40，会议和个人安排分别连到同一项冲突。17:54，已确认的参与者撤回，图里出现撤回记录，日历仍未修改。再次同意、本人批准、本机修改和远端回读各自留痕。

`at` 是来源事件的时间。日历取计划开始时间，缺席取截止时间，没有可靠来源时间时取观察时间。`observed_at` 是关联或事件首次被观察的时刻。演示使用加速时钟。`evidence` 是限定在当前案例内的来源指纹，用来区分重复检查与新版本。每条边有指向和 `relation`，可区分交接、已复核、撤回、批准等关系。重启和并发检查不会重复添加相同事件。命令最多返回最近 512 个节点和它们之间的边，超出时 `limited` 为 true。

**隐私与保留**

图谱只保存固定摘要、计数、时间、指纹和关系，不复制正文、地址、参与者姓名或原始日历。个人网页只读取显式授权的摘要，不显示来源指纹。时间和状态本身也可能敏感。图谱保留历史观察，删除源文件不会自动抹去曾经发生的事实。它不进入共享项目或个人备份，也不用于授权。每次发送、撤会、同步仍需复核当时的真实证据。

要清除此案例的图谱，先停止观察，再运行 `contextdock --project PROJECT --home HOME case PRIVATE_DIR graph --clear`。这不会删除原始输入、既有提醒、投递回执或已导出的文件。下次检查仍可从可用输入生成关联。影片的镜头、布局和剪辑为演绎，实验的图谱直接来自运行中的产品。
