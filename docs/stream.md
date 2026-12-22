# Personal insights in ContextDock 3.0

[简体中文](stream.zh-CN.md) · [Sources](stream-sources.md) · [How suggestions work](stream-mind.md) · [Action plans](stream-actions.md)

## Try it

From the source checkout run `uv run python examples/stream_demo.py --serve`. This opens a temporary personal space with a simulated launch and conflicting acceptance criteria. Inspect both references, preview a brief and approve it. Reopen Insights and refresh the plan. Normal shutdown removes the demonstration. It uses no accounts or models.

For your own records, [back up first](backup.md). Run `contextdock --lang en personal --open` and open Today → Insights → Connect my journal. Review the samples before allowing ongoing access. The journal covers active memories, unfinished goals and up to 200 recent user questions that received replies. Agent responses do not establish your preferences.

Use [stream connect](stream-sources.md) on your computer to grant individual locations. Optional standalone collectors refresh IMAP, calendar and GitHub snapshots. Use `--public-proxy` for anonymous public GitHub requests through HTTPS_PROXY only. A token and that option cannot be combined.

The personal service checks about every 30 seconds. Alternatively, keep `contextdock stream run --interval 30` in the foreground. Polling stops on sleep or exit. Pending approved plans resume on restart after evidence checks. This release does not register an operating system service.

Expand evidence before acting. Incorrect closes a hypothesis and lowers the rank of similar future suggestions. Save a separate memory creates a versioned finding using the headline and analysis. Ask an agent prepares a draft that you can edit before sending. Plan an action requires approval of the preview. Email stays in a draft and calendar files need to be imported. No autonomous sending, booking or arbitrary application control is granted.

## Local model review

The default path uses local rules. For optional review, run a trusted loopback server supporting OpenAI-compatible Chat Completions and structured JSON Schema. Substitute the model name and port actually configured.

```sh
contextdock --lang en stream review --model Qwen3-30B-A3B-Instruct-2507 --port 18763
contextdock --lang en stream list
```

For continuous review use `contextdock --lang en stream run --model Qwen3-30B-A3B-Instruct-2507 --port 18763`. This grants the current process access to candidates from every connected source. The model receives up to six excerpts with IDs, versions, dates, kinds, titles, topics, evidence roles and the first 260 characters of each body. The history covers the last 180 days. A goal may also bring in an upcoming calendar entry with the same topic in the next 48 hours, marked as scheduled. All other future records stay out. A gap within the same source, topic and title may add the number of dates, typical interval and days since the last entry. Requests go to the chosen 127.0.0.1 port without account keys or browser credentials. Check that your server does not forward requests. Matching input is cached for up to 24 hours. Use `review --force` to reconsider. A model can recommend silence. Model-only suggestions cannot send alerts or approve plans. Local rule checks remain independent.

## How a single review works

Use the same project name in your notes, mail subjects and calendar entries. For example, a note that says “I am waiting for the Atlas approval letter” can be matched to a later confirmation about that same item.

1. **Frame the decision locally.** Group records into the latest purpose, earlier evidence, new observations, scheduled events and receipts. Prefer a direct statement over an unverified report. Skip inference without a purpose and a matching observation or upcoming event. One review can miss concurrent decisions.
2. **Check who is affected.** The first request identifies the user's choice, changed requirements and exceptions. It cannot propose an action. Unrelated, resolved and uncertain decisions stop here. Local checks require references to the current purpose and new evidence. They also check some explicit audiences and exemptions. For instance, a singer who already uploaded a valid backing track may be exempt from a new deadline. Literal checks in English and Chinese can miss paraphrases, mixed choices and conditional exceptions.
3. **Prepare one next step.** Only supported cases receive a second request to the same local model. The app rechecks the connected snapshot first. This request includes selected original excerpts, current changes, scheduled events and receipts. The first model response stays out of the next prompt. The writer can still abstain. Neither request has tools. The second call adds latency. This describes the development branch. Released v3.0.0 packages predate this change.
4. For a stable series of at least five dates with two missing intervals, a cited gap uses locally calculated timing. Its supporting records remain available to inspect. Missing entries cannot establish what happened offline. This calculation is independent of the regular [absence cards](stream-mind.md).
5. To close a wait, enter a direct confirmation in the personal journal, such as “I received the Atlas approval letter.” The two statements, topic, item and single mail source must match. Imports, model findings, ambiguous paraphrases, concurrent waits and multiple mailboxes cannot silently close the item. Removing a confirmation can restore the cue.

Run `python examples/check_stream_scope.py --model MODEL --port PORT --report results.json` for eight synthetic cases in temporary workspaces. The model sees no labels. Mismatches keep their reports and cause a nonzero exit. Inspect the suggestions as well as the classifications.

Append `--cases examples/stream_decision_cases.json` to compare three pairs. The notices within each pair stay the same. The decision depends on whether a sealed transcript is essential, which building had its service restored, or whether actual attendance exceeds an inclusive limit.

Some voluntary offers trigger a stricter check of whether the user depends on the offer. The app checks for contradictions between the verdict and the proposed action. It also checks some explicit headcount limits and can quote a single time-bound obligation to preserve the original terms. These checks have limited coverage of paraphrases and compound exceptions. Compare the reports’ raw model responses in `stages` with the final `actual` and `insight`. Use only synthetic data with this script because its reports contain input excerpts and model responses.

## Phones and privacy

In the desktop web app use Insights → Access and alerts or run `contextdock stream configure --mobile on --alerts on`. This permits **all editable personal sessions** to see evidence and authorize plans. [Pair a phone](phone-check.md) and test Web Push from the iPhone Home Screen app or Android Chrome. Observer sessions stay excluded. Native companions do not expose this new panel. Alert text contains no source content. The one-batch-per-24-hours budget covers proactive insights only. Existing reminders, watches and task completions have separate rules.

Revoke with `contextdock stream configure --mobile off --alerts off`. Material already seen, explicitly saved or sent cannot be recalled. Use `stream disconnect ID` to withdraw a connection. Previously approved plans, output files, independent memories and existing to-dos need separate management.

Stream caches, permissions, votes, reviews, plans and audit events reside on the original computer in the standalone plaintext personal database. Enable disk encryption. These records are excluded from portable backup and project context. Keep original documents and outputs separately. Reconnect on a new computer. Saved memories and created to-dos are included in personal backups. Vault and project-attached assistants do not support source connections.

[Real model check](../examples/check_stream_live.py) · [Cross-project integration](../examples/check_stream_bridges.py). Both use synthetic records. They cannot establish long-term precision or physical push delivery.
