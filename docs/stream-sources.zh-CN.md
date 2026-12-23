# 让小渡持续核对你指定的资料

[English](stream-sources.md) · [个人助理](personal-agent.zh-CN.md) · [单次关注](attention.zh-CN.md)

例如，你可以把会议记录目录、手机通知项目的 Git 历史和一份验收决策导出文件接到同一个个人空间。小渡会定期复查这些位置。你可从建议回看引文和版本，自行决定是否继续跟进。

## 先接一个目录

在运行 Agent 的电脑上选一个专用目录，把允许处理的笔记放进去。新文件也会进入后续检查。**授权范围包含该目录今后新增和替换的受支持文件。** 个人空间会在本机明文缓存所选内容，请避开密码、支付信息、第三方私密信息或不允许自动处理的文件。程序会检查常见凭证格式，不能保证识别全部敏感信息。

```sh
contextdock stream connect docs ./meeting-notes
contextdock stream connect docs ./meeting-notes --confirm PREVIEW_DIGEST
contextdock stream sources
contextdock stream sync
contextdock stream list
```

1. 第一次只显示来源路径、数量、最多两条样本和摘要值。请自行查看授权范围内的全部文件。用预览里的 `digest` 替换 `PREVIEW_DIGEST`。确认前资料若发生变化，请重新预览。
2. `sync` 立即更新一次。使用 `contextdock stream run --interval 30` 可在前台每 30 秒检查一次并推进已批准的计划。个人助理服务运行时也有后台检查。电脑休眠或所有服务退出后会停止检查。
3. 用 `contextdock stream show KEY` 查看建议引用的依据，`KEY` 取自 `list`。没有建议时列表可以为空。默认在本机按规则分析。启用模型复核前，请核实指定的本机模型服务怎样处理数据。
4. 运行 `contextdock stream disconnect 1` 撤销该来源的持续读取授权并清除其缓存，将 `1` 换成 `sources` 显示的编号。单独保存的记忆、已生成的文件和原始资料由你分别管理。

数据源适用于独立的本机个人空间。项目和加密空间不支持此连接。访问手机端前请核对授权，开启手机访问会影响所有具有编辑权限的配对会话。

## 同步时自动关联

接入邮件和日历后，用 `contextdock stream graph` 查看当前关联。比如，主题为「回复：春季展会验收」的邮件可以在会议前就连到「春季展会验收」日程。打开个人图谱，点选任一端可查看标题、来源类型和时间。手机查看这些来源需要编辑权限，并在电脑开启 `stream configure --mobile on`。

每次同步都会在同一次数据库事务里更新关系。程序统一大小写、全半角和空白，普通邮件解析时还会去掉常见的回复与转发前缀。每条记录只连接不同类型来源中时间最近的上一条同主题记录。空主题、短标签、可能被截断的标题和常见日历套话会被过滤。日期相同、发件人相同、措辞相似都不足以连边。相同主题可能属于不同事件，也可能漏掉改写。匹配结果不代表因果、意图或授权。

这里的边只保留缓存引用、版本和观察时间，不纳入个人日志。来源读取失败、主动断开或记录变动后，失去依据的关联会随同步移除。[案例图谱](first-song.md)另行保留决策当时的证据摘要，可独立清除。两种图谱都不会自行执行任务或发送提醒。

## 可以接入哪些资料

[Gmail 和 Google 日历](google.md)可用安装版的 `contextdock collect` 主动授权采集。个人助理从你明确指定的本地位置读取。小渡不会搜索账户或浏览器配置，也不会自动登录邮箱、日历和 GitHub。可让原应用或你信任的同步工具将导出内容写回同一位置，也可使用下方的独立只读脚本。

| `kind` | 选择的位置与读取范围 |
| --- | --- |
| `personal` | 省略路径，读取当前个人空间中的有效记忆、未完成目标、近期已答复请求里的用户原文。 |
| `docs` | 单个文件或目录第一层的 TXT、MD、CSV、SRT、VTT、PDF。适合会议纪要和转写文本。PDF 须有可选文字，最多 10 页、12,000 字。 |
| `mail` | 单封 EML、平铺 EML 目录或 Maildir 的 `cur` 和 `new`。只取主题、时间和纯文本正文，邮件标识用于去重。附件、纯 HTML 邮件不支持。正文里的签名和引用仍可能包含私人信息。 |
| `calendar` | 一个 ICS 日历，取事件标识、开始时间、摘要和描述。支持 UTC、系统有时区数据的命名 TZID、全天日期。全天日期按 UTC 零点记录。跳过取消的事件。请提前将重复事件展开成独立 UID，时间须指定时区。 |
| `git` | 受信任的本地工作目录，须有实体 `.git` 目录和 Git 命令。读取 HEAD 最近 200 次提交的编号、提交时间和标题。无需网络，忽略工作区文件和补丁。 |
| `github` | 单个仓库的 JSON 或 JSONL 导出。支持 `gh issue list`、`gh pr list` 的 `id,number,title,body,state,updatedAt` 字段。 |
| `chat`、`agent` | JSON 或 JSONL 对话记录。可标注 `role` 为 `user` 或 `assistant`。跳过 `system` 和 `tool`。 |
| `history` | JSON 或 JSONL 导出的访问记录，需有 `url`、`at`，可带 `title`。仅保留 HTTP(S) 主机名和标题，地址路径、查询和片段不写入正文。标题也可能泄露搜索内容。 |
| `jsonl` | 自定义时间序列，见下文。使用同一个 `topic` 能将不同资料归入同一主题。 |
| `docthinker` | [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker) 的 schema 2 研究记忆 JSON 页，每页至多 100 条。按会话、记忆 ID 关联同一决定的不同版本。仅处理已确认且当前有效的记忆，归档、过期、撤回后移出。每个连接只跟踪选定页面，请勿用另一页覆盖。 |
| `workplace` | [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker) 的 `WorkplaceInsightHarness.analyze_information` 完整 JSON。只保留符合可见性要求、低敏且由工作事项直接引用的原话。人物画像和隐藏推断不作为事实。 |
| `horizon` | [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS) 的 0.1 版 `lhos status --json` 或 `lhos graph --json`。筛选应复核的上游任务，跳过已验证、被阻塞或正在执行的任务。不会读取产物或重新执行任务。 |

## 可选的邮箱、订阅日历和 GitHub 采集脚本

源码中附带[独立的电脑端脚本](../examples/sync_stream.py)。仅当你手动运行时，它才通过 TLS 读取明确指定的服务。网页和模型请求无法启动它。脚本没有发送、修改、删除或上传远程资料的命令。请在安装了对应版本 ContextDock 的 Python 环境中，从可信的源码根目录运行。输出到仓库和共享目录以外的专用私人文件夹。

使用密码管理器等可信工具配置环境变量。**命令参数只填变量名**，请勿在命令行、聊天、仓库或工单里粘贴密码、令牌或私密订阅网址。只运行你需要的命令，把示例主机、账户、仓库和路径换成实际值。在连接前自行检查本地输出。

```sh
python examples/sync_stream.py imap --host imap.example.org --account reader@example.org --password-env CD_MAIL_PASS --out ~/private/inbox.jsonl
python examples/sync_stream.py ical --host calendar.example.org --feed-env CD_FEED_URL --out ~/private/events.jsonl
python examples/sync_stream.py github --repo owner/repo --out ~/private/issues.jsonl
```

- 邮箱需支持 IMAP 和应用专用密码。脚本通过 993 端口的 TLS 连接，以只读方式打开文件夹，并用 `BODY.PEEK[]` 保持邮件未读状态。可用 `--folder Updates` 替换默认的 INBOX，文件夹名称仅支持简单 ASCII 字符。脚本需要下载整封邮件和附件，但只导出选中的文字。单封上限 2 MiB，整批上限 8 MiB。遇到没有纯文本正文的邮件会停止本轮更新。
- 日历环境变量须包含完整的私密 HTTPS 订阅网址，主机名应与参数完全一致，只支持 443 端口。不接受重定向、内嵌用户信息和压缩响应。上面的 ICS 限制同样适用。
- GitHub 仅从 `api.github.com` 读取最近更新的 Issue 和 PR。公开仓库可匿名读取。访问非公开仓库时可加 `--token-env CD_GH_READ` 指定只读且限于该仓库的令牌。不会自动读取已有的 GitHub 令牌或 CLI 登录状态。
- 邮箱和 GitHub 默认取最近 25 项。使用 `--limit N` 可选 1 至 100 项。较早的记录会随窗口前移而退出快照。每个 HTTPS 响应和最终快照均不能超过 2 MiB。

选择与导出内容对应的类型。例如用 `contextdock stream connect mail ~/private/inbox.jsonl` 预览，复核后加上 `--confirm PREVIEW_DIGEST` 确认。日历用 `calendar`，GitHub 用 `github`。采集器 JSONL 的第一行包含格式、来源类型、来源指纹、条数和校验值，后续行是本地证据。请妥善保管此文件，不要手动修改。

脚本默认只执行一次。若希望持续更新，可在单独的终端为采集命令加上 `--interval 600`，运行期间每十分钟更新一次文件。另行运行 ContextDock 服务来分析变化。读取或校验失败时，终端显示简短错误并保留旧文件。**本地文件可读取不代表数据仍是最新的。** 请先检查采集器运行状态，再判断是否确实没有新动态。若成功获取的结果为空，则会清空之前的条目。停止时按 Ctrl+C，撤销数据源授权，不再需要的导出文件请另行删除。

## 生成自定义记录

将以下每行一个对象的内容保存为 UTF-8 的 `phone.jsonl`，日期改成实际发生时间。用 `contextdock stream connect jsonl ./phone.jsonl` 预览，再按上面的步骤确认。

```jsonl
{"key":"demo","at":"2026-11-06T09:30:00+08:00","topic":"手机演示","title":"本周目标","text":"我计划周五录一段手机演示。"}
{"key":"test","at":"2026-11-07T15:00:00+08:00","topic":"手机演示","title":"验收记录","text":"浏览器模拟已通过，真机蜂窝网络尚未核验。"}
```

- 也可使用扩展名为 `.json` 的对象数组。`at` 也可写作 `timestamp`，使用含时区的 ISO 时间或 Unix 秒。`text` 也可写作 `content`。正文最多 1,800 字，标题最多保留 160 字，主题最多保留 100 字。省略主题时通常使用标题。
- 使用不含隐私的稳定 `key` 或 `id`，最多 128 字。改正同一记录时保留该值。省略后按时间和内容生成标识，此时修改正文会替换该条记录。重复标识会导致整次读取失败。
- GitHub 导出示例为 `gh issue list --state all --limit 100 --json id,number,title,body,state,updatedAt`。请先将输出保存到临时文件，确认命令成功和范围正确后再替换授权文件。

## 更新和排错

每次成功读取都按当前快照替换原有证据。删除文件中的一条记录会撤下那条证据。用 JSON 数组 `[]` 可明确表示清空列表。空白 JSONL 或损坏的文件会使来源标为异常，修复前停用其缓存证据。检查 `contextdock stream sources` 和原文件，再运行 `contextdock stream sync`。请勿把含有私人路径和样本的终端截图发到公开渠道。

一个外部来源最多 256 个文件、每文件 2 MiB、合计 8 MiB、1,000 条记录。目录只读取非隐藏文件。请使用普通文件，避开符号链接、硬链接。较长文档、邮件、GitHub 正文会按每段 1,800 字分段，单份正文上限为 120,000 字。普通文本使用 UTF-8。没有原始时间戳的文档、工作分析和任务快照采用文件修改时间，请避免反复重写内容不变的导出文件。

## 用三个真实项目验证

在 ContextDock 源码根目录运行下面的可选检查，替换为三个受信任项目的实际路径。命令会下载 Python 依赖。脚本导入三个项目的代码，在临时目录中使用虚构的任务和决定，检查同一张复核卡片能否同时引用新版研究决定、工作图谱原话和失效的上游任务，再核对归档决定后引文是否撤下、上游任务通过验证后提醒是否消失。测试不调用大模型，不要求个人账户或手机。

```sh
uv run --no-project --with-editable . --with aiohttp --with 'networkx>=3' --with pyyaml python -B examples/check_stream_bridges.py --docthinker ../Doc-thinker --workplace ../WorkplaceThinker --horizon ../LongHorizonOS
```
