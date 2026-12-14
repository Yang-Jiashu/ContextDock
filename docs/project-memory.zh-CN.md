# 让下一个 Agent 接着用项目决策

[English](project-memory.md) · [客户端协议](context.zh-CN.md) · [个人助手](personal-agent.zh-CN.md)

后端同事确认了支付服务的重试上限。下周测试 Agent 加入时，即使中间多了几百条交接记录，也能直接查到当前决定。在同一台电脑的同一测试项目中运行下面的命令，两个 Agent 使用同一个 ContextDock 数据目录。

```sh
contextdock --agent backend memory publish "支付重试最多三次" --kind decision --request-id payments-01
contextdock --agent qa brief
contextdock --agent qa memory recall "支付重试"
```

查看 `result.memories`。每条结果包含当前正文、版本、创建者、编辑者和时间，以及本地计算的匹配原因和相关度。执行前请核对来源。默认 `brief` 读取最近 20 条记录，在「交接重点」里突出最多三条最新决策，兼顾项目记忆和决策笔记。即使最近 20 条都是自动更新，仍能找到更早的决定。自动生成的记忆引用和已展示任务的重复进度不会再挤占近期记录。显式传入 `--limit N` 时，只展示最近 N 条记录所引用的有效项目记忆正文。原始日志和 MCP 的 JSON 快照仍只保留记忆引用。

## 同时查找决策和阻塞项

支付重试规则已经发布，测试却遇到了另一件事。把它记作阻塞项，再搜索同一主题。

```sh
contextdock --agent qa write "支付重试测试被阻塞，证书过期" --kind blocker
contextdock --agent backend find "支付重试"
```

`items` 按相关度列出命中正文的共享笔记和当前有效的项目记忆。每一项用 `source` 和 `id` 共同定位。`note` 表示日志笔记，用 `contextdock show note ID` 查看。`memory` 表示项目记忆，用 `contextdock memory get ID` 查看。两类编号可以相同。项目内单独抄写的笔记不随记忆归档而删除。

没有附加总结的本地任务状态排在正文之后，每个任务最多一条。用 `search` 查看完整的状态变化。用 `find` 或 `memory recall` 查 `C++`、`C#` 和 `F#` 时，符号会保留。旧索引尚未重建时，这类查询会自动扫描正文。

默认返回 10 条，可用 `--limit` 调整为 1 至 20 条。`--min-score` 和命中词解释与 `memory recall` 一致。由于参与排序的正文不同，同一记录的分数可能不同。按文件、作者等条件筛选或需要逐字匹配时，请使用 `search`。只读客户端也能调用 MCP 的 `context_find` 和 Context v1 的 `find`。

## 看懂召回结果

```sh
contextdock --agent qa memory recall "付款再试" --min-score 1.5
```

默认最低分为 1.5。分数表示在当前有效记忆中的相对相关度，可能随项目内容变化。阈值可设为任意有限的非负数。召回先保留大于或等于阈值的命中项，再按条数截取。要检查弱匹配或主动搜索单个字，可传 `--min-score 0`。

`matched_terms` 按查询顺序列出正文中实际命中的归一化词语或中文相邻字对。例如“付款”能命中“支付”。本地内置少量别名，`alias_matches` 会列出每次替换。`match_type` 区分短语、词语、别名和单字匹配。直接问“下一步”时，可以按最近变更返回决定，这类结果的 `match_type` 为 `recent`，命中词列表为空。即使直接问“我的偏好”，也只检索主动发布到本项目的内容。可运行 `python -m pytest -q tests/test_recall_quality.py` 检查中英文改写和反例。

## 更新决定

用返回的 `id` 和记忆版本 `revision` 替换示例数字。若另一位 Agent 已经更新，请先查看最新版本再编辑。日志事件编号与记忆版本相互独立。

```sh
contextdock --agent backend memory correct 1 "支付重试最多两次" --revision 1
contextdock --agent qa memory get 1
contextdock --agent qa memory history 1
contextdock --agent backend memory archive 1 --revision 2
contextdock --agent backend memory restore 1 --revision 3 --from-revision 2
```

- 发布 1 到 1000 个字符，可以选择 `note`、`decision`、`preference`、`experience` 或 `finding`。用 `-` 从标准输入读取正文。加上 `--source-note 7` 可关联项目日志中的已有记录。同一 Agent 重试相同发布请求时可复用请求编号。
- 默认长期保留。临时决定可加 `--until 2030-07-01T00:00:00Z`。恢复旧版本正文时沿用当前有效期。已过期的记忆须指定未来时间或 `--until never`。
- 召回仅检索当前有效版本。列表与详情隐藏已归档、已过期的正文。项目内所有读者，包括只读客户端，都能通过历史记录查看旧正文。列表和历史记录可用返回的 `next_before` 作为下一次查询的 `--before`，每页可选 1 到 20 条。
- 经明确授权后，`memory forget ID --revision N` 会从项目记忆中删除所有版本。日志引用、重试键的哈希、独立笔记、备份和已经分享的副本仍可能保留。

## 接入其他客户端

MCP 和 [Context v1](context.zh-CN.md) 均提供 `memory_publish`、`memory_recall`、`memory_get`、`memory_history`、`memory_list`、`memory_correct`、`memory_archive`、`memory_restore` 和 `memory_forget`。运行 `contextdock --agent reviewer context stdio --read-only` 后可逐行输入以下内容。

```jsonl
{"v":1,"op":"find","query":"支付重试"}
{"v":1,"op":"memory_recall","query":"支付重试","limit":3,"min_score":1.5}
{"v":1,"op":"memory_get","memory_id":1}
```

**只分享核对过的项目信息。** 项目中有写权限的客户端都能修改或删除共享记忆。Agent 名称仅用来标记作者。请使用可信客户端，核对写入内容，避免发布密钥和私人对话。项目接口无法读取个人记忆或私有的 DocThinker 导入内容。个人助手在明确指定该项目时可以推荐共享记忆，默认的私人工作区独立存储。Git 推送和个人备份都不会带走项目数据库。

## 在 DocThinker 中实时读取项目记忆

在同一个 Python 环境中安装 ContextDock 和提供 `docthinker.memory_core` 的可信 DocThinker 版本后，可在前面的项目里运行以下示例。

```python
import asyncio
from contextdock.docthinker_backend import project_memory_core

core = project_memory_core(".")
bundle = asyncio.run(core.recall(session_id="qa", query="支付重试"))
for match in bundle.long_horizon_matches:
    print(match["id"], match["version"], match["summary"])
```

这个函数创建 DocThinker 自己的 `AgentMemoryCore`，只启用项目长期记忆层并关闭写入。如果已有自己的记忆核心，可把同模块的 `ProjectMemoryBackend(".")` 作为 `AgentMemoryBackends` 的 `long_horizon` 参数，查询范围需包含 `project`。自定义数据目录可传入 `home`。

每次召回都读取当前项目的有效版本。同一实例下的所有会话共享这个项目。最多返回 20 条，未评级内容的置信度统一为 0.5，相关度单独计算。后端不保存对话原文，也不会修改记忆。请在 ContextDock 中审核并主动发布变更。DocThinker 为可选依赖，将查询结果发送给模型之前请先确认内容。
