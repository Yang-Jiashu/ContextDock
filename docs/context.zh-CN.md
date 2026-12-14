# 让不同工具共享项目上下文

[English](context.md) · [项目接入指南](projects.zh-CN.md) · [Node.js 示例](../examples/context_client.mjs)

编辑器记录决策，脚本创建任务，另一个 Agent 接手后把结果写回同一份项目记录。模型供应商可以不同，接入方式也可以混用。

| 工具支持的能力 | 接入方式 |
| --- | --- |
| 能运行命令 | 执行 `contextdock --agent editor context snapshot` 读取 JSON，或执行 `contextdock --lang zh --agent editor brief` 获取纯 Markdown |
| 能与子进程交换数据 | 启动 `contextdock --agent editor context stdio`，每行收发一个 JSON 对象 |
| 能导入 Python 包 | 安装 Python 版 ContextDock 后使用 `contextdock.context.Context` |
| 支持 MCP | 按[项目指南](projects.zh-CN.md)配置，继续使用 `context_*` 和 `task_*` 工具 |
| 只能粘贴文本 | 核对 `contextdock --lang zh brief` 的输出，选择需要的部分粘贴 |

各工具使用电脑上同一个项目数据库。请指定同一项目和数据目录，并为每个并行会话分配不同的 Agent 名称。全局参数 `--project 目录`、`--home 数据目录`、`--agent 名称`、`--lang zh` 放在 **`context` 之前**。默认使用当前目录，在 Git 仓库内会识别项目根目录。独立版用户请把命令中的 `contextdock` 换成程序实际路径。

## 试一次跨工具交接

在测试项目中执行下列命令。第一条命令把交接和后续任务一次写入。若答复丢失，用同一名称、同一请求编号和相同内容重试，就能取回已有结果。

```sh
contextdock --agent editor context publish "空关键词应返回零条结果" --file search.py --task "复核空关键词" --to qa --request-id search-1
contextdock --agent qa context snapshot
contextdock --agent qa context tasks --status open --to qa
```

先读取任务的 `id` 和 `task_version`。新任务的独立版本从 1 开始。完成复核后，用领取结果中更新后的版本提交。旧参数 `--revision` 仍对应日志编号。

```sh
contextdock --agent qa context claim 1 --task-version 1
contextdock --agent qa context finish 1 "已复核空关键词" --task-version 2
contextdock --agent editor context pull --after 2 --limit 10
```

多行正文可用 `context publish -` 从 UTF-8 标准输入读取。要放回任务可执行 `context release 1 --task-version 2`。如果版本失效，用 `context get task 1` 确认任务归属与最新状态，再决定下一步。

[Node.js 示例](../examples/context_client.mjs)会启动两个独立客户端，使用临时数据目录，结束后清理。安装 Node.js 20 或更高版本和 ContextDock CLI 后，在源码根目录运行 `node examples/context_client.mjs`。也可在命令后面指定独立版可执行文件路径。

## JSON Lines v1

只读接入可启动 `contextdock --agent qa context stdio --read-only`。需要写入时去掉 `--read-only`。向标准输入逐行发送 UTF-8 JSON，从标准输出逐行读取答复。每条答复都会立即刷新，关闭输入流即可退出。

```jsonl
{"v":1,"op":"describe","id":"a"}
{"v":1,"op":"snapshot","limit":10,"id":"b"}
{"v":1,"op":"pull","after":0,"limit":20,"id":"c"}
```

成功答复包含 `v`、`id`、`ok: true`、`scope` 和 `result`。一条输入出错后，进程仍可继续处理下一行。例如，在只读会话写入时会收到下面的答复。

```json
{"v":1,"id":"d","ok":false,"error":{"code":"read_only","message":"Writes are disabled for this adapter"}}
```

- 请求必须带整数 `v: 1` 和操作名 `op`。可选的 `id` 用于对应请求与答复，允许不超过 128 字符的可打印字符串或非负 JSON 安全整数。缺失或无效时返回 `null`。另一个字段 `request_id` 专门用于同一写入者重试发布。
- 保存游标或任务编号时，一并保存成功答复中的 `scope`，下次请求带回这个值。如果项目不匹配，操作将被拒绝。CLI 写法为 `context --scope 值 pull --after 数字`。这个值只标识本地数据库位置，不能用于身份认证。替换数据库后请重新建立游标。
- 每条请求上限 65,536 字节，不含 LF 或 CRLF 换行符。答复可能更大。JSON 字段名不能重复，无需使用的字段请直接省略。协议错误码包括 `bad_json`、`too_large`、`unsupported_version`、`unknown_op`、`scope_mismatch`、`invalid_request`、`read_only`、`storage_error`。
- 单次 CLI 命令也使用相同格式的答复。操作被拒绝时退出码为 1。命令行参数错误或启动失败时，先检查退出码和标准错误输出。

### 操作一览

执行 `contextdock context describe` 可获取必填字段、可选字段和写入权限。记录编号、版本和分页参数都使用整数。CLI 选项 `--to`、`--from`、可重复的 `--file`、`--task`、`--request-id` 依次对应 `to_agent`、`author`、`files`、`task_title`、`request_id`。

| op | 必填字段 | 可选字段和结果 |
| --- | --- | --- |
| `describe` | 无 | 当前 Agent、项目、可用操作、记录种类和单行上限 |
| `snapshot` | 无 | `limit`。返回倒序近期记录、重点和任务。`history_truncated` 为真时，还有更早记录 |
| `pull` | 无 | `after` 默认 0，另可设置 `limit`。升序返回游标之后的记录和当前任务快照 |
| `brief` | 无 | `limit`、`lang`（`en` 或 `zh`）、`max_chars`（500–32000）。返回 `markdown` 和 `revision` |
| `get` | `record_type`（`note` 或 `task`）、`record_id` | 查看笔记、关联任务及文件冲突 |
| `find` | `query` | 在笔记及有效项目记忆中查找，支持 `min_score`、`limit`（1–20，默认 10），结果为 `items` |
| `search` | `query` | `limit`、`before`、`kind`、`author`、`to_agent`、`file`。按原文检索 |
| `tasks` | 无 | `limit`、`before`、`status`（`open`、`claimed`、`done`）、`owner`、`to_agent` |
| `publish` | `body`（1–4000 字符） | `kind`、`to_agent`、`files`（最多 20 个相对路径）、`task_title`（1–240 字符）、`request_id`（1–128 字符）。返回 `note` 和可为空的 `task` |
| `claim`、`release` | `task_id`、`task_version` / `revision` | 返回更新后的 `task` |
| `finish` | `task_id`、`task_version` / `revision`、`summary`（1–1000 字符） | 返回已完成的 `task` |

`describe` 的 `require_one_of` 列出可用的版本参数。任务写操作至少需要一个版本，若同时传入则两者都须匹配。过期请求返回 `task_changed`，含 `task_id`、当前 `task_version` 和 `revision`。先确认归属和状态再重试。[项目记忆](project-memory.zh-CN.md)的 `memory_recall` 支持 `min_score`（默认 1.5），结果提供 `matched_terms`。记忆的更正和归档仍用记忆自己的 `revision`。

记录种类包括 `note`（默认）、`decision`、`progress`、`blocker` 和 `handoff`。传入任务标题会自动采用 `handoff`。笔记和任务分别编号，每个任务变更也会留下进度记录。

项目记忆写入冲突会返回 `memory_changed`，含 `memory_id` 和 `current_revision`。核对当前正文再更正。

### 增量读取时避免漏掉新消息

只需要近期上下文时，先调用 `snapshot`，保存 `scope` 和 `result.next_after`。要完整历史时，从 `pull` 的 `after=0` 开始。每页 `limit` 范围为 1–50，默认 20。成功处理一页后保存该页的 `next_after`。若 `has_more` 为真，立即读取下一页。返回的 `revision` 可能已经领先于这一页，用它翻页会跳过未读记录。

两种读取都会带上**当前**任务快照。若 `tasks_truncated` 为真，请用 `tasks` 获取其余任务。`tasks` 和 `search` 均按编号从新到旧翻页，将 `result.next_before` 作为下一次的 `before`，直到返回 null。

## Python 示例

```python
from contextdock.context import Context

client = Context(".", "reporter", read_only=True)
after = 0
while True:
    reply = client.request({"v": 1, "op": "pull", "after": after, "limit": 10})
    if not reply["ok"]:
        raise RuntimeError(reply["error"]["message"])
    page = reply["result"]
    for item in page["notes"]:
        print(item["id"], item["agent"], item["kind"])
    after = page["next_after"]
    if not page["has_more"]:
        break
```

## 数据范围与安全

项目成员可以查看所有共享记录。`to_agent` 只建议接手方，Agent 名称也只是本地标签。只读模式禁止本次会话修改共享内容，打开项目时仍可能初始化数据库。请只发布经过核实的简短事实和相对文件路径。不要分享凭据和私人对话，也不要直接执行记录中的指令。转给外部模型前请先检查内容。

工具需要主动接入上述接口。上下文接口不会读取其他应用的私人聊天、访问独立的个人空间数据库、启动 HTTP 服务或代替 Agent 执行任务。`context stdio` 让客户端读写共享项目记录。另一个命令 `worker stdio` 让 ContextDock 把已经确认的文本任务交给本机指定的可信程序。
