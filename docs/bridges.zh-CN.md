# 把清单变成个人目标

[English](bridges.md) · [设置个人助理](personal.zh-CN.md)

用电脑或有操作权限的手机打开**网页版**，选择 **目标 → 导入清单**。可以粘贴文字，或选择一个最大 120 KiB 的 UTF-8 文件。先试试这份清单。

```markdown
# 准备周五的会议
- [x] 预订会议室
- [ ] 核对议程
- [ ] 发送幻灯片
```

点 **预览清单**，应该能看到两步。你可以改标题、设提醒、删除不需要的步骤。点 **确认并添加** 后才会创建目标和个人待办，有操作权限的设备可以查看。[只读手机](desktop.zh-CN.md)不能浏览目标或待办清单，仍可看到近期对话引用的内容。“发送幻灯片”只会记为待办，系统不会自动发消息。

**导入前请先删去个人信息、密码和无关内容。** 提交的原文会传到配对电脑上解析。预览不保存记录，不调用模型，不访问链接，也不执行命令。来自他人和模型的建议请先自行核实。希望保存的清单在磁盘上保持加密时，请先打开[加密个人空间](vault.zh-CN.md)再导入。原文件仍保留在原位置。

## 哪些内容能导入

| 来源 | 生成可编辑步骤的内容 |
| --- | --- |
| Markdown 或纯文本 | 未勾选的任务。如果没有复选框，则读取以 `-`、`+`、`*` 或数字序号开头的列表。忽略围栏代码块。 |
| LongHorizonOS | 按文件顺序提取可调度的 `subtask` 标题，状态须为空缺、`pending`、`ready` 或 `waiting`。 |
| WorkplaceThinker | 分析结果中建议追问的问题。 |
| DocThinker | 文档快照中的行动项。 |
| iCalendar | 带标题和开始时间的单次日程。时间规则见下文。 |

每次按原始顺序预览前 12 个不同步骤。标题和提醒时间相同的步骤只保留一次，忽略大小写和多余空格。去重仅限本次预览，不与已保存的目标比较。超过 240 个字符的步骤会被跳过，部分表情在浏览器中计作两个字符。清单过长时请分批导入，JSON 中的待导入数组最多可有 4,096 项。

## 项目示例

建议只复制必要的字段。下面的每段 JSON 都可以直接粘贴试用。

### [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS)

选择[任务定义文件](https://github.com/Yang-Jiashu/LongHorizonOS/blob/main/tasks/example_task.json)。较短的 `goal` 会成为目标标题。导入时忽略脚本、验证命令、产物及依赖关系。如果文件顺序与实际执行顺序不同，请先调整清单。

```json
{
  "goal": "检查发布准备",
  "nodes": [
    {"temp_id": "n1", "kind": "subtask", "title": "核对更新说明", "schedulable": true},
    {"temp_id": "n2", "kind": "subtask", "title": "查看测试报告", "schedulable": true}
  ]
}
```

### [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker)

在 `/api/v1/workplace/analyze` 或 `/api/v1/workplace/analyze/raw` 返回的[分析结果](https://github.com/Yang-Jiashu/WorkplaceThinker/blob/main/workplace_thinker/insights.py)中复制 `recommended_questions` 字段。记忆导出文件使用另一种格式。请勿粘贴人物档案或聊天记录。

```json
{"recommended_questions": ["这份初稿由谁确认？", "验收标准是什么？"]}
```

### [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker)

从会话的 `code` 目录找到 [JSON 快照](https://github.com/Yang-Jiashu/Doc-thinker/blob/main/docthinker/server/routers/ingest.py)。复制 `metadata.action_items`，或只复制含有 `action_items` 的内层对象。仅把字符串条目转换为待办。

```json
{"metadata": {"action_items": ["核对参考文献", "更新附录"]}}
```

### [OpenBridge](https://github.com/Yang-Jiashu/openbridge)

如果[聊天回复](https://github.com/Yang-Jiashu/openbridge/blob/main/remote-commander-node/server.js)中有清单，直接复制可见的 Markdown 列表，再粘贴到导入框。这个手动流程无需提供 API 密钥或连接 OpenBridge 服务。

## 日历时间规则

可以粘贴一个 `VEVENT` 区块，或选择 `.ics` 日历文件。以下示例会预填 UTC 09:30 的提醒。

```text
BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:review-1@example.invalid
DTSTAMP:20300101T100000Z
SUMMARY:季度复盘
DTSTART:20300308T093000Z
END:VEVENT
END:VCALENDAR
```

- 以 `Z` 结尾的 UTC 开始时间会自动填入提醒时间。确认前请核对设备显示的本地时间，修改或清空已过去的时间。
- 全天日期、未指定时区的时间及 `Asia/Shanghai` 等具名时区会保留在标题里。**请自行设置提醒时间。**
- 跳过已取消、重复和单独变更的重复日程。忽略原有闹钟、描述、附件和会议链接。日后修改原始日历不会改变已保存的目标。
