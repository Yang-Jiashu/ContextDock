# Let the assistant check a calculation

[中文说明](agent-tools.zh-CN.md) · [Set up a worker](personal.md) · [Work on a goal](goals.md)

In the personal web app, ask a connected worker a question. In the preview, select **Allow local tools for this request** and review the outgoing message before confirming. The option starts off for each new request.

Try “Three tickets cost 12.30 each. Use the calculator to check the total.” If the model requests a calculation, the reply includes a line such as `12.30 * 3 → 36.9` under **Local calculations**. Compare the inputs with your question. The model chooses which values to use and can also answer directly.

| Ask about | What to provide | What to check |
| --- | --- | --- |
| Arithmetic | Two decimal numbers and one of `+`, `-`, `*`, `/` | Finite results are exact. A repeating decimal appears as a reduced fraction, such as `1/3`. |
| Date offset | A date such as `2028-02-28` and a signed count of calendar days | One day later is `2028-02-29`. Weekends count. |
| Free time | A single day's search window, meeting duration in minutes and the busy intervals you want to share | For 30 minutes between 09:00 and 17:00 with 09:00–09:45 busy, the first slot is 09:45–10:15. |

## Privacy, limits and cost

These calculations run on the paired computer. They use only the arguments supplied by the model. They have no access to calendars, other private records, files, shell commands or the network. A free-slot result leaves the calendar unchanged.

One approval permits up to **three model requests and two local calculations** within the same worker timeout. Each round sends the original approved context to the same worker, plus previous calls and results. A remote model provider may receive that information multiple times and charge for each request. The final reply, including the calculation summary, is stored with the task. Long replies are shortened to fit 1,000 characters, preserving the calculations.

Unknown tools, invalid arguments or another tool request after the second calculation stop this attempt. Review the numbers and format before trying again.

## Worker protocol

The worker receives `local_tools.instructions`, `remaining` and `observations`. Plain text ends the exchange. For a calculation the model must return one JSON object on its own. Each line below is an independent example.

```jsonl
{"tool":"calculate","a":"12.30","op":"*","b":"3"}
{"tool":"date_offset","date":"2028-02-28","days":1}
{"tool":"free_slot","start":"09:00","end":"17:00","minutes":30,"busy":[["09:00","09:45"]]}
```

- Decimal strings allow an optional minus sign, 1–12 integer digits and up to 6 fractional digits. Exponents, redundant leading zeroes and division by zero are invalid.
- Dates use `YYYY-MM-DD`. The offset is an integer from −3,660 through 3,660. The result must fall within years 0001–9999.
- Times use a single local clock in `HH:MM` format. Only an exclusive end may be `24:00`. Duration is 1–1,440 minutes. Supply 0–12 busy intervals. Missing availability returns `none`.
- After a valid call, the next prompt includes `{"call":{...},"result":"..."}` in `observations`. Once `remaining` reaches zero only a plain-text answer is accepted.
