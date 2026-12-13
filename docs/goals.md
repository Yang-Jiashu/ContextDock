# Turn a goal into a checklist

[中文说明](goals.zh-CN.md) · [Set up the personal assistant](personal.md) · [Schedule one message](planner.md)

Open **Goals** in the personal web app on your computer or a phone with full access. You can save a plan and track progress without a model account. For example, start with a short checklist for a weekend trip.

## Start with your own list

1. Choose **New goal** and enter “Weekend trip”. Add steps such as “Check train times”, “Confirm the hotel” and “Pack an overnight bag”. Or choose a template.
2. Arrange the steps in the order you want. Add a future reminder time to any step, or leave it blank. Check the device's time zone.
3. Choose **Save goal**. The computer saves the goal and its to-dos together. If a step is invalid the whole draft stays unsaved. On a connection error, check Goals before starting a new draft. Retrying the same save is safe.

Each goal takes 1–12 steps. The goal name and each step can contain up to 240 characters. If two steps have the same title, give them different reminder times. To receive due alerts, enable notifications in Settings and keep the service running on an awake computer.

## Other ways to draft a goal

- **Import a list** accepts pasted text or a supported UTF-8 file up to 120 KiB. Try the Markdown below. **Preview list** sends the input to the paired computer for local parsing. Review any warnings, order and dates before saving.
- **Plan with AI** drafts a question for a connected worker. Describe the outcome and constraints. Review the message and selected context before confirming. Choose **Make goal** on the reply to edit the checklist before saving. Model fees may apply.

```markdown
# Weekend trip
- [ ] Check train times
- [ ] Confirm the hotel
- [ ] Pack an overnight bag
```

## Work through a step

1. With a worker online, choose **Ask agent** on an open step. For example, ask it to turn your travel notes into a packing list. The draft includes the goal and step titles. Check the outgoing text, attached context and destination before sending or [scheduling](planner.md).
2. Choose **View result** to inspect the reply and the original question. You can review up to 30 runs. **Get a second review** quotes the answer in a new draft. Check which worker will receive it before approving.
3. Mark the step complete when satisfied. A reminder triggers an alert. For requests linked to a step, approve each send separately.

If you complete a step and reopen it, earlier approvals become invalid. Deleting a step, archiving its goal, replacing the worker or receiving a newer result for that step also invalidates a pending approval. Check the step and preview again. Already dispatched messages cannot be recalled this way.

For an automatic second opinion, open [Relay](relay.md) in Today and enter a self-contained request. One approval covers the draft and the review. They appear in a new chat and leave goal progress unchanged.

## How progress and privacy work

- Steps and their entries in **To-dos** are the same records. For a three-step goal, checking one item gives 1/3. Deleting another gives 1/2. Deleting all steps leaves an empty goal.
- Archiving hides the goal. Its to-dos and alerts stay active. Complete or delete individual to-dos to stop their reminders.
- Goals survive restarts in the same workspace. Devices with full access can view and edit them. [Read-only phones](desktop.md) cannot browse goal lists. Details quoted in recent chats are still visible. Saving a checklist leaves the shared agent journal untouched. Confirmed model messages and replies enter the journal. Keep private details out of messages sent in a shared project.
- To protect goals on disk, create or unlock the [encrypted personal space](vault.md). Existing plaintext goals stay in the original space if you copy them.
