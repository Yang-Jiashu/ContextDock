# Turn one insight into a follow-up plan

[简体中文](stream-actions.zh-CN.md) · [Project overview](../README.md)

Suppose a demo is due on Friday and the evidence for a release decision still looks incomplete. Open the original records. If the question warrants a follow-up, you can authorize a briefing, a calendar file, an email draft and a private reminder in one review. You decide whether to send the email or import the calendar event.

## Choose the outcome

| Action | Verified result | Time |
| --- | --- | --- |
| `brief` | UTF-8 text file with the headline, reasoning and suggestion | None |
| `calendar` | An `.ics` file for a 30-minute event with that description | Event start required |
| `mail` | A plain-text `.eml` draft marked unsent, without recipients | None |
| `todo` | A private ContextDock to-do titled with the headline | Optional reminder |
| `prepare` | Briefing, calendar file, email draft and to-do, in that order | Required for the event and reminder |

Use a UTC offset or `Z` for times. Work starts on the next polling cycle. An event scheduled for next week can have its files ready today.

## Review before approving

Connect a source in your standalone personal space. Replace `KEY` with an insight key from the list and choose your own time. Use the same language and settings throughout.

```sh
contextdock --lang en stream list
contextdock --lang en stream show KEY
contextdock --lang en stream plan KEY prepare --due-at 2032-03-12T14:00+08:00
```

Review `content`, `evidence`, `steps`, `outputs` and `due_at`. Previewing creates no plan or file. If you agree, replace `DIGEST` with this preview's `digest` within ten minutes.

```sh
contextdock --lang en stream plan KEY prepare --due-at 2032-03-12T14:00+08:00 --confirm DIGEST
contextdock stream plans
```

Repeating the same confirmation returns the existing plan. Confirming a fresh preview creates another plan. Approval refreshes source data and requires a new preview if the action or evidence changed.

Run `contextdock stream run --interval 10` on the computer for a check every ten seconds. Stop with Ctrl+C and run again to resume. For one manual cycle, use `contextdock stream run --once`. Each cycle advances one step for up to eight plans. Without retries, a full `prepare` takes four cycles. Progress requires a running poller on an awake computer.

## Verify and control execution

- `contextdock stream plans` shows `status`, the number of verified steps in `completed`, timestamped `events`, SHA-256 file digests and to-do IDs. A plan marked `done` has completed the approved local steps. Confirm the actual release decision, email delivery or meeting separately.
- Files appear in the personal `outbox` directory, normally `~/.contextdock/personal/outbox`. If you use `--home` or `CONTEXTDOCK_HOME`, look under `personal/outbox` there. Wait for completion before editing the files.
- `retry` indicates a temporary I/O failure. Each step has up to three attempts, with minimum waits of 5 and 10 seconds before the next eligible poll. If a crash follows file publication, recovery reuses the file after checking its exact contents.
- Each step checks its predecessors before and after running. Conflicting, changed or missing files stop the plan with `failed` and are never overwritten. If disconnecting a source, closing a suggestion or changing evidence invalidates the insight, the plan stops with `stale`.
- Use `contextdock stream cancel 1` to stop remaining steps or `contextdock stream forget 1` to stop them and erase details. Replace 1 with the plan ID. Forgetting retains only an ID and digest marker for replay protection. Disconnecting a source leaves approved plan details intact. Delete previously created files and to-dos separately if needed.

## Scope and privacy

Plans, files and cited text are plaintext on this computer. Shared projects and encrypted vaults cannot authorize these exports. Personal backups exclude plans and approvals. Created to-dos follow normal personal backup rules. Review any private details before sharing previews, logs or files.

Only the listed local actions can run. Insight text cannot select a file path, recipient, external program or script. Connecting a source, confirming a hypothesis or saving a finding grants no action permissions. Enabling `stream configure --mobile on` allows all paired personal sessions with edit access to see evidence and authorize local plans.

## Implementation and checks

This workflow adapts the file evidence and recovery patterns from LongHorizonOS [file verification](https://github.com/Yang-Jiashu/LongHorizonOS/blob/38e5e3a512f5a9f8b7bf562c11ec2c16403f58ed/src/lhos/verification/file_verifier.py) and [crash recovery](https://github.com/Yang-Jiashu/LongHorizonOS/blob/38e5e3a512f5a9f8b7bf562c11ec2c16403f58ed/src/lhos/runtime/recovery.py). ContextDock keeps the verification history in the personal database and works without a running LongHorizonOS instance. See the [implementation](../src/contextdock/stream_actions.py) and [regression tests](../tests/test_stream_actions.py).
