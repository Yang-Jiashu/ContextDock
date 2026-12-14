# Disconnect one phone or replace a pairing code

[简体中文](devices.zh-CN.md) · [Desktop setup](desktop.md) · [Phone pairing](personal.md#pair-a-phone-and-enable-alerts)

In ContextDock 2.2.0, open **Devices** in the desktop window while **View on phone** or **Full access** is running. This control is available only on the computer. In v1.4.1, stop phone access and pair trusted devices again to remove a lost phone.

## If a phone is missing

1. On the devices you still have, open **Settings** in the paired web app. Match **This device**, for example `D-AC80E2`, against the desktop list. The time shows when each browser or app paired, using the computer’s clock. A browser and an app on the same phone may occupy two slots.
2. Select **Revoke** for each missing or unknown session. Other sessions keep working. If cleanup fails, retry the revocation. If you cannot identify the right session, disconnect all phones in **View on phone** or stop the service in **Full access**. Stopping the service can interrupt work.
3. If unused pairing codes may also have been exposed, choose **New code**. This replaces **all unused codes** with one fresh code. A new code alone leaves existing sessions connected.

Revocation blocks further requests from that session, removes its Web Push subscription and cancels pending schedules, follow-up reviews and unclaimed dispatches. Work an agent has already claimed can still finish. Previously delivered data and notifications already in transit cannot be recalled. Check recent activity on the computer.

## Pair another device

- While phone access is running and a slot is free, choose **New code**. Pair within ten minutes and before the original session expires. Repeat for another device only after the previous code has been used. Replacing codes never extends the session.
- If you revoke the last session from the computer, you have up to ten minutes to request another code, subject to the session deadline. No replacement code is issued automatically.
- Each new pairing gets its own random label. The label identifies a session for comparison, grants no access and does not track the physical device. Re-enable alerts after pairing.

All phones paired to the same service share its access mode. **View on phone** shows recent questions and replies, which may contain sensitive text. **Full access** also allows editing and dispatching tasks. Pair only your own trusted devices.
