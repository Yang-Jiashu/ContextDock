# ContextDock 行为、源码与发行检查清单

核对日期 2026-12-14 · 基线 [v2.0.0](https://github.com/Yang-Jiashu/ContextDock/tree/v2.0.0)（`a0eff11`）· 工作区基于 `4bd6901`

保留原始 26 个编号。勾选表示 v2.1.0 已覆盖相应验收范围。端口、安装体积、耗时和召回分数来自原 Windows 样本，不能当作所有机器的固定值。

| 主线 | 先解决的用户问题 | 验收信号 |
| --- | --- | --- |
| 身份与迁移 | 目录改名后找不到记忆，换电脑容易漏掉项目决策 | 同盘移动保留身份。跨机导入可核对正文和全部版本 |
| 跨存储一致性 | 日志、任务、摘要和记忆看到的状态不同 | 最新有效决策可见，过期内容不再推荐，过时写入有可操作的提示 |
| 常驻与通知 | 关闭终端后手机失联，任务完成却没有提醒 | 登录后可用，断线可恢复，能分辨服务离线、订阅失效和通知被拒 |

**换电脑先区分三种数据。** `project backup` 加密保存项目日志、任务和项目记忆历史。v2.2.0 的 `export` 须显式选择明文范围，`--notes-only` 只导出日志，`--full` 也包括项目记忆的全部历史正文。两者都不带走任务执行权。个人空间单独用 `backup --encrypt` 或 `backup --vault`。源码另行迁移。核对新电脑上的数据后再处理旧副本。

## v2.2.0 复核结果

下表只覆盖收到的缺陷报告。原始测试程序及其完整用例未随报告附上，回归用例使用独立临时目录和合成数据。下表记录 v2.2.0 的变化。下方保留原 26 项检查在 v2.1.0 发布时的状态，便于对照。

| 范围 | 当前行为与边界 | 复查入口 |
| --- | --- | --- |
| 交接与网关 | 只带当前任务关联的交接，非手机作者的正文需要设备预览确认。Codex 可显式选择流式 Responses 网关，仍隔离用户配置 | [执行器说明](docs/agent-runtime.zh-CN.md) · [回归](tests/test_worker.py) |
| P1-1、2 | 本地项目启用 WAL，常规读取不抢写锁。SQLite 保持单写者，长事务超时后仍需要重试 | [并发说明](docs/concurrency.zh-CN.md) · [并发测试](tests/test_journal_concurrency.py) |
| P1-3，P2-6、7 | 新配置使用相对项目路径。维护本地忽略规则，保留旧配置。固定路径须显式选择 | [配置](docs/client-config.zh-CN.md) · [测试](tests/test_setup_clients.py) |
| P1-4、5、8 | 同一检测入口用于共享和个人写入。命令行明文导出要求明确范围。历史已有内容不自动清除，规则匹配仍可能漏报 | [凭证回归](tests/test_credentials.py) · [导出](docs/transfer.zh-CN.md) |
| P1-6、7 | 非交互时显式从管道读口令。解绑须同时核对原目录与副本，可预演和重新连接 | [命令测试](tests/test_cli_safety.py) |
| P1-9，P2-11、12 | 手动添加可先识别时间再保存。带时区偏移的 API 输入转为 UTC。CLI 可额外显示本地时间 | [提醒说明](docs/reminder-input.zh-CN.md) · [浏览器回归](examples/check_personal.py) |
| P2-1 至 5 | CLI 屏蔽底层系统路径错误，常用项目命令提供可选统一 JSON，版本冲突带当前值，长度错误带实际长度，文件冲突给出 CLI 选项 | [接口测试](tests/test_cli_discovery.py) |
| P2-8 | 新增只读 `context_find`。项目绑定、导入、导出和备份保留在 CLI，避免给模型文件系统和口令权限 | [工具清单](docs/projects.zh-CN.md#24-个-mcp-工具) |
| P2-9、10 | 项目记忆可建立词项索引，`maintain` 支持检查、重建与压缩。全域 `find` 仍扫描候选 | [检索对照](tests/test_project_search.py) |
| 产品 1 至 3 | 摘要补足最近三条可见决策，压缩系统事件。`find` 同时查项目笔记和有效记忆 | [摘要与搜索测试](tests/test_discovery.py) |

## v2.1.0 历史检查清单

## 第一堆　无需改核心代码就能先做的发行与运维工作

以下验收针对现有部署。原生托盘、通知和安装器仍需要产品或打包工程，不能靠一个设置全部解决。

### 身份与迁移

- [ ] **01　Windows 找不到已安装应用。** uv、pip 和独立 exe 通常不创建 Windows 卸载项。先统一安装位置，提供开始菜单快捷方式、卸载命令和数据保留说明。需要「已安装的应用」入口时提供安装器并验证可卸载、重装不丢数据。
- [ ] **05　升级后的启动入口不明确。** [现有更新流程](docs/updates.zh-CN.md)支持检查、下载校验和确认后并排启动。验证 `check-update`、`stage-update`、切换快捷方式及回退。v2.0.0 缺 Windows 发布者签名和 Apple 开发者公证。按[签名说明](docs/signing.zh-CN.md)配置发布凭据后，再独立验证签名。GitHub 构建证明和平台签名应分别检查。

### 跨存储一致性

- [ ] **06　故障难复盘。** `doctor` 和 `phone-check` 能诊断当前状态，项目日志也可查。先配置受限、轮转的服务错误日志，只记录时间、版本、退出状态和脱敏错误。验证端口占用、存储不可写和配对失败可定位。禁止记录消息、密钥、配对码和一次性链接。应用内持久诊断包需另行开发。

### 常驻与通知

- [ ] **02　进程停止后网页失联。** 样本中关闭 `personal` 后 8777 端口消失。先用操作系统登录任务或用户级服务托管，验证重启、退出、睡眠恢复、重复启动和加密空间交互解锁。应用未提供内建托盘或 Windows 服务，不要把解锁口令写进启动脚本。
- [ ] **03　通知依赖运行环境。** 区分本机页面提醒、浏览器 Web Push 和原生系统通知。[配对手机](docs/remote.zh-CN.md)支持符合条件的后台推送，服务重启后须重新开启订阅。验证关标签页、退出浏览器、手机锁屏、系统禁权、服务重启五种情形。独立 Windows Toast 和持久订阅仍需开发。
- [ ] **04　外网配对步骤多。** 默认路线需 Tailscale 私网、MagicDNS、HTTPS 和 Serve 权限。网页也可使用 `personal --remote --origin` 接已有的可信私有 HTTPS 代理。用 [phone-check](docs/phone-check.zh-CN.md) 定位故障，再关手机 Wi-Fi 试访问与通知。局域网项目配对不能代替异地接入，不要直接把服务端口暴露到公网。

## 第二堆　需要修改源码、文档或自动化测试

### 身份与迁移

- [x] **07　P0 · 稳定项目身份。** [项目标记](docs/projects.zh-CN.md#移动重命名和复制项目)和本机登记表支持同盘移动。副本显式选择共用或独立。普通 Git 克隆默认独立。旧版已移动项目可[预览找回](docs/project-recovery.zh-CN.md)。换机用[加密备份](docs/project-backup.zh-CN.md)。
- [x] **08　P0 · 项目记忆导出和导入。** [v2 快照](docs/transfer.zh-CN.md)包含笔记与所有共享记忆版本。导入重映射来源，支持摘要确认、重复跳过、分叉拒绝和原子回滚。`--notes-only` 生成 v1。两个格式都不转移任务执行权。
- [x] **22　移动目录的回归测试。** [test_project_identity.py](tests/test_project_identity.py) 覆盖旧库登记、同盘改名、3 条记忆、历史和任务保留、复制后关联或独立、原路径复用、不同数据目录、Git clone、标记异常、并发首次打开和预览不留空库。
- [x] **23　跨机往返测试。** [加密恢复](tests/test_project_backup.py)和[明文合并](tests/test_transfer_memory.py)覆盖历史、来源、归档和过期、重复、失败回滚及凭据隔离。CI 将 [Linux 合成项目](examples/check_cross_platform.py)交给 Windows、macOS 两种架构和另一台 Linux 还原。另可从 [2.0.0 wheel 演练迁移](examples/check_project_migration.py)。

### 跨存储一致性

- [x] **09　P0 · 任务版本语义。** 新建或升级后的任务各从 `task_version=1` 起算。CLI 传 `--task-version`，MCP 传 `expected_task_version`。原有 `revision` 保留为该任务在全局日志中的编号。冲突同时返回两个最新值，先核对归属再重试。[任务版本测试](tests/test_task_versions.py)
- [x] **10　P1 · 摘要优先显示有效决策。** [brief.py](src/contextdock/brief.py) 和 [project_memory.py](src/contextdock/project_memory.py) 在 Markdown 中优先展示读取窗口内最近一条仍有效的决策正文，合并重复变更，保留真实进度与交接。原始日志、MCP JSON 快照只给引用。超出 `--limit` 的决策通过 `memory recall` 取回。
- [x] **11　P1 · 召回阈值与解释。** 默认最低分为 1.5，`--min-score 0` 可以检查弱匹配。CLI、MCP 和 Context v1 统一返回 `matched_terms`、`match_type` 和 `alias_matches`。词法匹配和内置别名的适用范围见[项目记忆指南](docs/project-memory.zh-CN.md)。
- [ ] **12　P1 · 长决策输入。** 项目记忆上限 1,000 字符，错误缺实际长度。先返回实际值、上限和精简建议，再评估长 ADR 正文与摘要分离。覆盖 999、1,000、1,001 字符及中英文混排，禁止静默截断。
- [ ] **13　P1 · 凭证识别口径。** 普通笔记与导出走 [store._SECRET](src/contextdock/store.py)，项目记忆还经过 [personal._checked](src/contextdock/personal.py)。后者已覆盖部分中文密码、AKIA/ASIA 和 Slack 令牌。前者会漏，裸 JWT 仍有缺口。统一检测函数，用合成样本覆盖保存、导入、导出预览和误报。只报告类别与记录编号。
- [ ] **14　P1 · 文件冲突检查。** `conflicts` 当前要求传入待检查路径。明确帮助中的这一点，另提供全量已领取任务重叠检查，测试无重叠、多个任务共用路径、大小写和路径归一化。
- [x] **15　P1 · 归档参数可发现性。** 原有 `memory archive --help` 和[项目命令指南](docs/project-memory.zh-CN.md)已写明版本。v2.1.0 在父级帮助和中英文 README 补上先查询再执行 `memory archive 1 --revision 1` 的例子。
- [x] **16　P1 · 工具和演示文档。** [server.py](src/contextdock/server.py) 有 23 个 MCP 工具，包括 9 个项目记忆工具。中英文 README 和[工具表](docs/projects.zh-CN.md)已对齐，区分终端交接 `demo`、可视面板 `demo --board` 和搜索回归 `demo --regression`。
- [ ] **17　P1 · 时间显示。** 存储和机器协议继续使用 UTC，给 CLI 人读输出增加本地或指定时区显示。验收跨日、夏令时、有效期及 JSON 时间戳不变。
- [x] **24　摘要优先级测试。** [test_brief_memory.py](tests/test_brief_memory.py) 检查 1 条决策连续更正 5 次后突出 v6，兼顾中英文、500 字符预算、原始 JSON、旧版事件、人工同名进度、跨项目来源、归档/删除/过期。
- [x] **25　召回质量基准。** [离线语料](tests/test_recall_quality.py)固定中英文改写、单字噪声和无关反例，检查命中词、空结果和阈值边界。[接口测试](tests/test_v21_interfaces.py)覆盖 CLI、MCP 和 JSON Lines。

### 常驻与通知所依赖的性能和工程基础

- [ ] **18　P2 · CLI 冷启动。** 原 Windows 样本 `--version` 248 ms、`info` 329 ms、120 条记忆的召回 346 ms，检索本身约 20 ms。用 `-X importtime` 和独立进程重复测中位数及 P95，再按命令延迟加载。分别报告 wheel 和独立可执行程序，先建立基线再定门限。
- [ ] **19　P2 · SQLite 混合读写。** `connect(timeout=10)` 已设置约 10,000 ms 的忙等待。未显式启用 WAL 或 `synchronous=NORMAL`。对比默认模式和 WAL 下的并发读写、退出恢复、备份一致性及延迟。单独评估加密空间和同步盘，避免全局改写持久性策略。
- [ ] **20　P2 · 模块边界。** 包根目录混放 Python、脚本、样式和图片。先拆出项目身份职责，再分离存储迁移、任务、桌面控制与静态资源。每步验证 wheel、打包程序、网页资源及离线启动。
- [ ] **21　P2 · 安装体积。** 原环境测得依赖约 63 MB、2,291 个文件。逐项核实传递依赖和平台条件，分别测最小 CLI 与完整桌面版。可选组件缺失时给出安装方法，保留加密、PDF、图像和 Windows 功能的测试。
- [ ] **26　平台测试和启动门禁。** [桌面 CI](.github/workflows/ci.yml) 已覆盖存储、项目身份、摘要、任务版本、记忆合并和加密迁移。CLI 启动性能门禁仍待建立。

## 五项实施顺序

| 顺序 | 对应编号 | 完成情况 |
| --- | --- | --- |
| 1 | 07 / 22 | 已覆盖同盘移动、旧版找回与加密跨机恢复 |
| 2 | 10 / 24 | 已验证有效决策正文、读取窗口和长度限制 |
| 3 | 09 | 已分离任务版本和日志游标，过期写入会返回当前值 |
| 4 | 08 / 23 | 已验证 v2 历史往返、冲突回滚和 v1 兼容性 |
| 5 | 11 / 25 | 已验证默认阈值、命中词和多接口一致性 |

## v2.1.0 验证和使用

在已安装开发依赖的源码根目录运行。涉及测试数据的命令请使用临时项目。

```sh
python -m pytest -q tests/test_project_identity.py tests/test_brief_memory.py
python -m pytest -q tests/test_store.py tests/test_project_memory.py tests/test_transfer.py
python -m pytest -q tests/test_task_versions.py tests/test_v21_interfaces.py tests/test_recall_quality.py
python -m pytest -q tests/test_transfer_memory.py tests/test_project_backup.py
```

**移动前先在原位置运行新版的 `contextdock info`。** 同盘移动后，再次核对 `database` 并运行 `contextdock memory list`。如果复制了带标记的目录，需按[迁移指南](docs/projects.zh-CN.md#移动重命名和复制项目)选择 `project link --from` 或 `project separate`。普通 Git clone 不携带标记。重命名后，旧笔记导出的来源名称会保留，避免回导时重复入库。改名不能匿名化旧记录。
