# Send a message to an agent later

[中文说明](planner.zh-CN.md) · [Personal assistant and phone pairing](personal.md)

Use this for one text request at a specific time. For example, schedule a packing checklist for the evening based on the trip details you choose to share. For a simple alarm, set a to-do reminder. Scheduled messages can incur model fees.

## Schedule once

1. Start the personal service on a computer with a signed-in worker. For example, run `contextdock personal --worker codex`. For a phone over cellular data, [set up private HTTPS and pair the phone](personal.md#pair-a-phone-and-enable-alerts) using `contextdock personal --remote --worker codex`.
2. Compose a message, choose a worker and select the memories you want it to see. Review the complete outgoing text, including any previous turns.
3. Choose a future time on the device and confirm the scheduled send within five minutes of previewing. Check the date and time zone before approving. The server receives a fixed UTC time. Changing time zones later leaves that instant unchanged.
4. Keep the computer awake, with the service and the same worker running. Enable phone alerts and send a test if you want a completion notification.

Only the device session that created a plan can list or cancel it. Cancel before dispatch to change the message or time, then preview and approve a new one. Signing out of that device cancels its pending plans. Losing network coverage or closing a browser does not sign you out on the server.

## What happens at dispatch

- **Scheduled** means the server holds the approved request in memory. Up to 64 plans, including cancelled and completed entries, can be created per device session. Choose a time before the session ends, up to seven days ahead. The default session lasts 24 hours from startup. Stopping or restarting the service discards pending plans.
- **Needs review** means automatic dispatch has stopped. This happens if the conversation changes, a selected memory is removed, the original worker is unavailable or replaced, the server misses the time by more than 60 seconds, or the database cannot complete the operation. Check the conversation and preview again if needed. No automatic retries occur.
- **Dispatched** means the request entered the normal task queue. The worker has two minutes to claim it. Check the conversation for the result. A schedule cancellation cannot recall an already submitted request. Completion alerts depend on the phone subscription and network.

After dispatch, the outgoing text and selected context become part of the conversation and journal. Other paired devices have access. If you selected a project with `--project`, users of that shared project may also read this content. Keep sensitive details out of shared requests.
