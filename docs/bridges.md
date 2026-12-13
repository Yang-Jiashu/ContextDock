# Turn a list into a personal goal

[简体中文](bridges.zh-CN.md) · [Set up the assistant](personal.md)

On your computer or a phone with full access, open the **web app** and choose **Goals → Import a list**. Paste text or choose a UTF-8 file up to 120 KiB. Try this short list first.

```markdown
# Prepare for Friday
- [x] Reserve a room
- [ ] Review the agenda
- [ ] Send the slides
```

Choose **Preview list**. You should see two steps. Check the titles, edit reminders and remove anything you do not want to save. Choose **Save goal** to create personal to-dos visible on devices with full access. [Read-only phones](desktop.md) cannot browse goals or to-dos. They can still see details quoted in recent conversations. A step such as “Send the slides” remains a to-do until you take action.

**Before importing**, remove personal details, credentials and unrelated records. The submitted text goes to the paired computer for parsing. Previewing a list writes no records, calls no model and never follows links or runs commands. Review suggestions from other people and models before using them. To encrypt the saved checklist on disk, open the [encrypted personal space](vault.md) before importing. The original file stays where you put it.

## What gets imported

| Source | Converted to editable steps |
| --- | --- |
| Markdown or plain text | Open checkboxes. If there are no checkboxes, ordinary `-`, `+`, `*` and numbered list items are used. Fenced code blocks are ignored. |
| LongHorizonOS | Titles of schedulable `subtask` nodes with no state or a pending, ready or waiting state, in file order. |
| WorkplaceThinker | Suggested follow-up questions from the analysis result. |
| DocThinker | Action items from the document snapshot. |
| iCalendar | One-time events with a summary and start time. See timing rules below. |

The first 12 distinct steps are shown in source order. Within a preview, equal titles with the same reminder time count once, ignoring case and whitespace differences. There is no comparison with previously saved goals. Titles over 240 characters are skipped. The browser counts some emoji as two characters. Split larger lists into batches. A JSON list can have up to 4,096 entries.

## Project examples

For privacy, copy just the relevant fields. Each example below can be pasted as a complete JSON object.

### [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS)

Use a [task definition](https://github.com/Yang-Jiashu/LongHorizonOS/blob/main/tasks/example_task.json). A short `goal` becomes the proposed goal title. Reorder the steps yourself if the file order differs from the dependency order. Scripts, verification commands, artifacts and dependency edges are ignored.

```json
{
  "goal": "Review the release",
  "nodes": [
    {"temp_id": "n1", "kind": "subtask", "title": "Check the notes", "schedulable": true},
    {"temp_id": "n2", "kind": "subtask", "title": "Review the test report", "schedulable": true}
  ]
}
```

### [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker)

Copy the `recommended_questions` field of an [analysis result](https://github.com/Yang-Jiashu/WorkplaceThinker/blob/main/workplace_thinker/insights.py) returned by `/api/v1/workplace/analyze` or `/api/v1/workplace/analyze/raw`. The separate memory export has a different format. Keep profiles and conversations out of the pasted JSON.

```json
{"recommended_questions": ["Who approves the draft?", "What would count as complete?"]}
```

### [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker)

Find a [JSON snapshot](https://github.com/Yang-Jiashu/Doc-thinker/blob/main/docthinker/server/routers/ingest.py) in the session’s `code` directory. Copy `metadata.action_items` or just the inner object containing `action_items`. Only string entries become steps.

```json
{"metadata": {"action_items": ["Check the references", "Update the appendix"]}}
```

### [OpenBridge](https://github.com/Yang-Jiashu/openbridge)

If a [chat reply](https://github.com/Yang-Jiashu/openbridge/blob/main/remote-commander-node/server.js) contains a checklist, copy the visible Markdown list into the importer. This manual workflow needs no API key or live connection to OpenBridge.

## Calendar timing

Paste a `VEVENT` block or select an `.ics` calendar. This example proposes a reminder at 09:30 UTC.

```text
BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:review-1@example.invalid
DTSTAMP:20300101T100000Z
SUMMARY:Quarterly review
DTSTART:20300308T093000Z
END:VEVENT
END:VCALENDAR
```

- UTC start times ending in `Z` become reminders at the event start. Check the displayed local time before confirming. Change or clear past times before saving.
- For all-day dates, floating times or named time zones such as `Asia/Shanghai`, the date and available time details stay in the title. **Set the reminder manually.**
- Cancelled events, recurring events and recurrence exceptions are skipped. Alarms, descriptions, attachments and meeting links are ignored. Changes in the source calendar do not update a saved goal.
