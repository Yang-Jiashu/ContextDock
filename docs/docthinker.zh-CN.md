# 把 DocThinker 的记忆带到个人助手

[English](docthinker.md) · [个人助手](personal.zh-CN.md) · [共享项目记忆](project-memory.zh-CN.md) · [加密空间](vault.zh-CN.md)

例如，你之前告诉研究助手「发布报告要引用一手资料」。现在可以找到这条偏好，核对后存入个人记忆库。下次请另一个 Agent 审稿时，勾选这条记忆即可。导入本身不会发消息，也不会写入共享项目。

在运行 ContextDock 的电脑上打开私密终端。**预览会显示记忆原文**。请使用可信本地文件，先停止 DocThinker 的写入操作，妥善保护导出文件、终端日志和临时目录。已有加密空间时，预览和导入**两条命令都要加** `--vault`。导入时会提示输入口令。普通空间以明文存储记忆。

## 读取长期记忆数据库

请使用 Python 版 ContextDock，并让同一 Python 环境能导入你单独安装的可信 [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker)。DocThinker 适用其独立的 [PolyForm Shield 许可](https://github.com/Yang-Jiashu/Doc-thinker/blob/main/LICENSE)。ContextDock 不捆绑 DocThinker 运行时。独立可执行版可使用下方的研究记忆导出文件。

找到 `LONG_HORIZON_DB_PATH` 指向的文件，或 `RAG_WORKDIR` 下的 `long_horizon_memory.db`。默认目录为 `./rag_storage_api`。将示例中的路径和关键词替换为自己的。

```sh
contextdock docthinker preview ./rag_storage_api/long_horizon_memory.db --scope user --query "一手资料"
contextdock docthinker import ./rag_storage_api/long_horizon_memory.db --scope user --query "一手资料" --confirm PREVIEW_DIGEST
```

逐条核对预览内容，将 `PREVIEW_DIGEST` 换成预览结果里的 `digest`。只想保存其中一条时，加入 `--id 来源ID` 重新预览，再以相同参数和新的摘要值导入。可以重复使用 `--id` 选择多条。

| 想读取的内容 | 参数 |
| --- | --- |
| 用户偏好等用户级记录 | `--scope user` |
| 来源数据库的项目级记忆 | `--scope project` |
| 指定会话里的记忆 | `--scope session --session chat-1` |
| 由有效证据支持的推断 | 在上述任意一组参数后加 `--cognitions` |

每次读取都在本机创建数据库及 WAL 的临时快照，合计上限为 128 MiB。DocThinker 的 `SQLiteLongHorizonBackend` 只在快照上运行，结构升级和召回计数都留在副本里。正常退出时删除临时目录。敏感资料建议放在加密磁盘上，并使用加密的临时存储。指定 `--query` 后会调用 DocThinker 自己的检索接口，结果可能包含图谱关联项。推断预览会列出证据 ID，存入记忆库的研究发现会保留推断标记和适用条件。只会导入选中的摘要或推断，原始文档、对话和整张图谱留在 DocThinker。

## 读取研究项目的记忆导出文件

使用 DocThinker 的 `ResearchStore.export_memories` 导出格式版本为 2 的 JSON。下面的 Python 示例中，`store` 是你正在使用的研究项目存储实例。换成实际会话 ID，在私密目录下保存文件。

```python
import json
from pathlib import Path

page = store.export_memories("#00001", limit=100)
with Path("memories.json").open("x", encoding="utf-8") as file:
    json.dump(page, file, ensure_ascii=False)
```

```sh
contextdock docthinker preview memories.json --scope research --session "#00001"
contextdock docthinker import memories.json --scope research --session "#00001" --confirm PREVIEW_DIGEST
```

只接收该会话内经用户确认、当前生效的偏好、决策和研究发现，并保留到期时间。`--query` 在当前文件内按文字筛选。每个文件最多 100 条，大小上限为 2 MiB。若返回了下一页游标，在下一次导出时传入 `cursor=page["next_cursor"]`，并换一个新文件名。

## 核对导入结果，处理后续变化

- 运行 `contextdock personal --open`，使用加密空间时加 `--vault`。在「记忆」中核对新记录。需要交给 Agent 时，勾选相应条目，发送前检查完整消息。
- 默认每次最多预览 20 条。当 `more` 为真时，可用 `--limit 100` 扩大范围，或用 `--offset 20` 查看下一批，也可能需要导出下一页。ID 筛选只在当前批次内生效。超过 500 字符或疑似含凭据的内容会被拒绝。即使检查通过，仍需人工核对隐私信息。
- 确认摘要绑定选中的内容、范围、会话、来源路径、目标路径和空间类型。指定数据目录时，每条命令都应在 `docthinker` 前使用相同的 `--home PATH`。请勿传入 `--project`。选中内容变化时需要重新预览。
- ContextDock 记录来源 ID、范围和版本。多次导出时，范围、会话和 ID 相同的记录视为同一条。不同数据集有重叠 ID 时，请使用不同的数据目录。重复导入不会重复建档。确认较新的来源版本可更新同一条记忆。版本冲突、本地改写、记忆失效或已遗忘都会阻止整批写入。
- **导入是单向复制。** 系统不会在后台同步。若日后在来源端删除记忆或撤销证据，请在 ContextDock 中检查并清理相应副本和推断。删除记忆无法撤回已发出的消息或已有备份。

## 复现一次完整交接

在同一 Python 环境安装两个项目后，从 ContextDock 源码根目录运行 `python examples/check_memory_integration.py`。脚本在临时目录创建自己的测试记忆，使用真实 DocThinker SQLite 后端、ContextDock CLI 和 AgentMemoryCore。它核对源库未变、个人偏好默认不进入派发预览、项目更正能在下个会话生效。测试执行器只预览，不调用模型。更多用法见[让 DocThinker 读取项目决策](project-memory.zh-CN.md)。
