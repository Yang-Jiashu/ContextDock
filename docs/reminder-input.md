# Set a reminder in one sentence

[简体中文](reminder-input.zh-CN.md) · [Personal assistant](personal.md)

On **Today** or **Chats**, enter `Try “Remind me tomorrow at 3 pm to pick up a parcel”` and choose **Review**. Check the title “pick up a parcel” and tomorrow’s date at 15:00 in this device’s time zone. Choose **Save**. Parsing uses local rules on your computer and needs no model or API key.

You can also paste the same sentence in **To-dos → Add to-do**. Choose **Review reminder** to send the draft to your computer for parsing. You can still edit or cancel before saving. If you already picked a time manually, the form keeps that time and the title you entered.

| Input | Result |
| --- | --- |
| `Remind me tomorrow at 3:30 pm to join the call` | “join the call” at 15:30 tomorrow |
| `Remind me in 10 minutes to stretch` | “stretch” 10 minutes after parsing |
| `试试「明天下午 3 点提醒我取快递」` | “取快递” at 15:00 tomorrow |

Reminders run once. For recurring wording, past times or an unrecognized date, pick a single future time manually in **Add to-do**. **Save text only** creates an unscheduled task. Enable notifications and keep the host computer and service running to receive alerts.

## Time across devices

- The browser resolves a calendar time in this device’s time zone on the selected date. Choose another time if the clock jumps forward over it. If a clock rolls back and a time occurs twice, browsers normally pick its first occurrence. Review the time before saving.
- A saved reminder refers to one instant. A 15:00 reminder in Shanghai appears at 02:00 or 03:00 in New York, depending on the date. A device that changes zones shows the new local time.
- When calling `reminders.add` or `/api/personal/add`, supply `due_at` as `2026-12-15T15:00+08:00` or `2026-12-15T07:00:00Z` for the same instant. Storage and responses use UTC with millisecond precision. A time without an offset is rejected. Use `null` for no reminder.
