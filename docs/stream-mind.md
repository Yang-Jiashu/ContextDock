# Why did I get a suggestion today?

[简体中文](stream-mind.zh-CN.md) · [Connect sources](stream-sources.md) · [Prepare a follow-up](stream-actions.md)

Imagine a note that says “I plan to ship Bay on Friday.” An older acceptance rule allows simulated push. A newer entry prohibits simulated push and calls for a physical phone. Give these records the same `Bay release` topic. The assistant can flag the potential conflict and show both dated records. Check which release each rule covers before changing the plan.

[Connect a source](stream-sources.md) after previewing its scope. Refresh it and inspect a suggestion using the `KEY` returned by the list.

```sh
contextdock stream sync
contextdock --lang en stream list
contextdock --lang en stream show KEY
```

## What the local rules look for

The rules use UTC dates and current snapshots up to 180 days old. Future events are ignored. Give related records the same `topic`. A literal mention of one short project name can also link personal notes, confirmed DocThinker memories and direct WorkplaceThinker quotes to a named project in another source. Shared labels do not establish truth.

| Signal | Criteria and limits |
| --- | --- |
| Conflict | Opposite statements about permission, requirements or a test result on the same subject. The newer entry must be within 56 days. Passing a simulation and failing on a phone are compatible. The rules cover a subset of English and Chinese expressions. |
| Personal interpretation | Open personal goals and first-person statements at the start of entries from the last 56 days can suggest goals, concerns, priorities, hypotheses or commitments. Chat and agent exports require an explicit `user` role. Email, assistant replies and workplace profiles do not establish a personal intention. Check whose words these are and whether they still apply. |
| Shift of focus | A stated priority has no updates in 14 days while another topic has four or more entries on at least three days from two or more sources. Record counts cannot measure time spent. |
| Trend | Compare the last 56 days to the previous 56 days. Both windows need evidence. The busier one needs at least four records on at least three days, from two or more sources. Counts must differ by at least three and by a factor of two. Same-day copies of the same text count once. Check for changes in source coverage. |
| Missing update | At least four dates from the same source and topic establish a cadence. The last seven dates at most are used. The median interval must be at most 45 days, with each interval within 25% or one day of the median. After 1.5 times the usual interval without another record, check feed health and other channels first. For irregular contact, a 42-day gap also prompts a review when each of the preceding three 28-day periods has entries on at least two days and the highest count is at most twice the lowest. Offline activity is unknown. |
| Verification | Stale, invalid or unverified LongHorizonOS tasks can point to related research decisions and work observations. The suggestion clears when the task leaves the next valid snapshot. |

For long series the explanation uses total counts. Citations sample both ends and include an entry from each contributing source. The `confidence` value describes evidence strength on a heuristic scale. It has no statistical calibration. Feedback affects ranking (`score`) without changing evidence strength or rewriting the source.

## Feedback and next steps

- `contextdock stream feedback KEY useful` boosts similar suggestions. Use `dismiss` or `reject` to close a suggestion and reduce the rank of future ones with the same topic and kind. Use `confirm` to close and give positive feedback, `done` to close only and `snooze` to defer one hour. Ranking considers the most recent response per suggestion within 56 days. Changes in evidence or revisions can produce a fresh suggestion.
- To save a separate personal memory, verify the wording and use `contextdock --lang en stream keep KEY`. It survives disconnection. [Preview and approve a plan](stream-actions.md) separately to create a brief, calendar file, draft email or to-do.
- Proactive push starts off. With editable mobile access, proactive alerts and a browser subscription enabled, the service can send at most one stream suggestion per 24 hours. It picks the highest-ranked eligible suggestion without a recent alert, requiring a score of at least 75. Temporary delivery failures may be retried up to six times per destination within five minutes. Provider acceptance does not establish device display. User reminders and task completions are separate. Mobile access grants **all editable paired sessions** access to evidence and approval of plans.

These rules need no model. You can request an additional review with `contextdock --lang en stream review --model MODEL --port PORT`. Check how the local model service handles data before sending selected records. It must support structured output. It may recommend silence. Its suggestion alone cannot trigger an alert or authorize work. See the [local rule tests](../tests/test_stream_mind.py) for examples and counterexamples.
