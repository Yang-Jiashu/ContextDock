# ContextDock 1.2 的个人助理如何工作

本文记录 v1.2 的设计。开发版新增个人空间手机只读、加密备份和手动检查更新，v1.4.1 尚不支持这三项功能。操作步骤见[桌面控制窗口](desktop.zh-CN.md)。

## 先拿“周六带家人去看展”试一次

你在电脑上输入出行目标。出门后，在手机上看到待确认的事项，找回几天前关于预算的讨论，把交通安排交给另一个模型复核。助理需要能回答三个问题，“上次决定了什么”“接下来要做什么”“哪一步有结果了”。

我们把 Personal Agent 定义为受个人委托、可以沿用经过授权的上下文、选择工具推进目标并交回可检查结果的软件。这里有两种不同的机制。清单、通知和定时派发由确定的程序规则执行。启用本地工具后，模型根据问题及上一步的计算结果决定是否再用工具、改用另一项工具、直接回答或请你补充信息。两者都受本次授权的范围限制。

<p>
  <img src="goal-today-zh.png" width="245" alt="首页显示下一步">
  <img src="goal-phone-zh.png" width="245" alt="查看目标和分步进展">
  <img src="goal-results-zh.png" width="245" alt="回看两个执行器的答复">
</p>

以上使用测试数据和模拟执行器。模型没有实际去展馆网站查票，也没有替用户订票。

## 从 DocThinker 借鉴的四个操作

[DocThinker 的工作台](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/docs/WORKBENCH_PRODUCT_DESIGN.md)强调长期项目需要能回看出处、修改内容和检查成果。小渡把这些操作放到每天使用的网页版里。

- **继续写。** 「接着做」提供提炼下一步、交接摘要和找遗漏。选了目标，就只提供与该目标步骤有关的近期答复。勾选后可预览引用的文字，超过 600 字会标出截断。追加前再核对一次来源。若另一台设备刚改了目标，原草稿会保留。
- **说得清为什么记住。** 可以把回复改成自己的偏好，确认前可取消「关联原始对话」。保留关联后，在「记忆」里能看到原问题、答复和执行器。以后选择这条记忆，关联本身只用于回看。
- **沿关系选择上下文。** 打开[图谱](graph.zh-CN.md)，从记忆回到当时的答复，或查看后来哪次请求明确附上了它。点「找路径」能在本批记录中往两个方向查找。点「推荐相关记录」最多选入五条，允许修改和删除。浏览、预览与追加到草稿均不调用模型。
- **分清回答和完成。** 目标步骤保留执行器的答复，用户勾选后才计入进度。引用另一项目标的内容不会自动改变当前步骤的关联。

同一浏览器标签页内，草稿按对话分开。换到另一台设备时，能接着查看的是已保存的目标、对话和记忆。DocThinker 文件导入仍需手动选择和核对。

## 公开资料怎样影响了产品设计

以下是设计依据和可验证的取舍，查阅于 2026 年 12 月 12 日。它们不构成市场排名，ContextDock 也不要求安装表中的项目。

| 资料 | 借鉴的设计 | 怎样验证 |
| --- | --- | --- |
| [OpenAI 实践指南](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf) 与 [Anthropic 关于 Agent 和工作流的区分](https://www.anthropic.com/engineering/building-effective-agents) | 模型按观察结果决定下一步，工具边界可以单独测试 | 授权一次本地工具，要求计算预算、推算日期或查找空档。工具最多运行两次，调用同一模型最多三轮。 |
| [OpenAI Agents SDK 人工审批](https://github.com/openai/openai-agents-python/blob/main/docs/human_in_the_loop.md) | 需要授权的行动先中断，用户能确认或退出 | 改变工具权限会重新生成请求预览。换模型、修改上下文或完成目标步骤后，旧预览会失效。 |
| [OpenClaw](https://github.com/openclaw/openclaw) 与[记忆说明](https://github.com/openclaw/openclaw/blob/main/docs/concepts/memory.md) | 在自己的设备上保存状态，连接不同模型 | 可在电脑本地查找个人资料，每次手选要给模型的记忆。调用云端模型时预览中的信息会离开电脑。 |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) | 跨会话检索与长期积累 | 搜索较早的答复并引用到新草稿。采用本地字面匹配，每次最多 30 条。不会擅自把推测保存成偏好。 |
| [nanobot 自动化](https://github.com/HKUDS/nanobot/blob/main/docs/automations.md) | 提醒、定时执行和结果送达是不同的需求 | 保存七天提醒后逐条查看，也可以预约本次会话内的一条模型消息。服务退出后未派发的模型授权失效。 |

## 与既有项目怎么衔接

| 已有项目 | 接入内容 | 用户保留的控制 |
| --- | --- | --- |
| [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker) | 导入 JSON 中的 action_items，支持放在 metadata 内的清单 | 核对字段、删掉不适合的条目。原文档和知识库不会自动同步。 |
| [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS) | 从 goal 和 nodes 提取符合条件的待处理子任务 | 可调整顺序。不会执行节点命令，也不导入运行凭证。 |
| [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker) | 把 recommended_questions 转成可追踪的核实事项 | 问题仍是待核实事项，不能作为人物评价或事实写入个人记忆。 |
| [OpenBridge](https://github.com/Yang-Jiashu/openbridge) | 可以复制聊天里的 Markdown 清单到导入窗口 | 无直接 API 连接，不需要粘贴密钥。手机连接由私有 HTTPS 和一次性配对完成。 |

这里只读取你明确提供的文件内容，使用独立编写的格式转换器。原项目保留各自的许可。详见[导入格式与例子](bridges.zh-CN.md)。

## 对常见需求的边界

- **出门后追进度**。电脑开机、联网、私网服务持续运行。iPhone 远程任务通知用主屏幕网页，Android 可用 Web Push 或测试版的前台轮询。实际送达受网络、系统和推送服务影响。
- **换人或换模型做事**。查看执行器收到的文字和返回的答复，再决定是否交叉复核。只有你勾选步骤才推进完成计数。结果说明属于模型输出，外部事实仍需验证。
- **资料太多**。历史显示上限和模型上下文上限不同。电脑可检索过往记录，模型只收到你确认的内容。不要在共享项目中保存私人材料。
- **更换电脑**。使用[备份与恢复](backup.zh-CN.md)把个人空间移至空目录，开发版可用 `contextdock backup --encrypt ./personal.cdenc` 加密导出文件。省略 `--encrypt` 时仍为明文。换机后重新开启服务、配对、设置通知和创建需要继续执行的预约。
- **控制权限**。本地工具仅可进行纯计算。模型无权操作任意终端、直接发邮件、对外发布或付款。用户在系统应用中确认分享。只配对自己的可信设备。开发版的手机只读模式仍会显示近期提问与回复。暂不提供多租户隔离。

[开始使用](personal.zh-CN.md) · [目标和验收](goals.zh-CN.md) · [本地工具](agent-tools.zh-CN.md) · [预约](planner.zh-CN.md)
