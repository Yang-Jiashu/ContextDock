# Personal insights in ContextDock 3.1

[简体中文](stream.zh-CN.md) · [Sources](stream-sources.md) · [How suggestions work](stream-mind.md) · [Action plans](stream-actions.md)

## Try it

From the source checkout run `uv run python examples/stream_demo.py --serve`. This opens a temporary personal space with a simulated launch and conflicting acceptance criteria. Inspect both references, preview a brief and approve it. Reopen Insights and refresh the plan. Normal shutdown removes the demonstration. It uses no accounts or models.

For your own records, [back up first](backup.md). Run `contextdock --lang en personal --open` and open Today → Insights → Connect my journal. Review the samples before allowing ongoing access. The journal covers active memories, unfinished goals and up to 200 recent user questions that received replies. Agent responses do not establish your preferences.

Use [stream connect](stream-sources.md) on your computer to grant individual locations. Optional standalone collectors refresh IMAP, calendar and GitHub snapshots. Use `--public-proxy` for anonymous public GitHub requests through HTTPS_PROXY only. A token and that option cannot be combined.

The personal service checks about every 30 seconds. Alternatively, keep `contextdock stream run --interval 30` in the foreground. Polling stops on sleep or exit. Pending approved plans resume on restart after evidence checks. This release does not register an operating system service.

Expand evidence before acting. Incorrect closes a hypothesis and lowers the rank of similar future suggestions. Save a separate memory creates a versioned finding using the headline and analysis. Ask an agent prepares a draft that you can edit before sending. Plan an action requires approval of the preview. Email stays in a draft and calendar files need to be imported. No autonomous sending, booking or arbitrary application control is granted.

## Local model review

Use [uv](https://docs.astral.sh/uv/) from the v3.1 source directory. Start with connected sources in a standalone personal space. Keep topic names consistent across sources.

```sh
uv run --locked contextdock stream sync
uv run --locked contextdock stream perspective
uv run --locked contextdock stream perspective --topic Atlas
```

`perspective` reads the last authorized snapshot locally. Use a topic from the unfiltered output. It shows the latest statement, the source IDs for goals, tradeoffs, premises, concerns, expectations and revisions, and the records behind local measurements. Journal statements (`personal`) take precedence over indirect first-person reports (`reported`). A tie at the latest timestamp sets `ambiguous`. This view uses phrase matching, calls no model and saves no inferred preferences. Sync or disconnect a source to change the underlying snapshot.

### Optional inference

Run a trusted local server with OpenAI-compatible Chat Completions and strict JSON Schema support. Replace the sample model ID and port with the server's exact values. The service must return that model ID. Check that it does not forward data.

```sh
uv run --locked contextdock --lang en stream review --model Qwen3-4B-Instruct-2507 --port 18767
uv run --locked contextdock --lang en stream list
```

Replace `review` with `run` for foreground monitoring, or add `--force` to `review` to bypass the 24-hour cache for identical inputs. A review can use all connected sources. The app posts to `http://127.0.0.1:18767/v1/chat/completions` at the chosen port without account credentials. Each request can include up to six excerpts of 260 body characters each, metadata and local summaries. The window covers 180 days and can include same-topic calendar events in the next 48 hours marked as scheduled. No model tools are available. Model suggestions alone cannot send alerts or authorize actions. Local rules run independently.

## How a single review works

**Replay a ¥480,000 decision** with the server above. These commands create two new files. The demo uses ten synthetic sources in a temporary space, independent of your journal.

```sh
uv run --locked python -m contextdock.contract_demo --model Qwen3-4B-Instruct-2507 --port 18767 --report contract.json
uv run --locked python examples/personas/contract_report.py contract.json contract.html
```

Open the Chinese HTML offline. On day 145, expand the evidence behind a possible warning about a nonrefundable annual contract. Trial usage rose 44%, hosted preference fell from 20 to 8 of the same 24 customers, and the weekly conversion list has a 21-day gap. Missing updates cannot establish lost sales. Switch to day 146 when the buyer chooses monthly billing and cancels the annual deal, then day 149 when a report says the list was reposted elsewhere. The live check expects one card, then silence twice, with unchanged reruns deduplicated. A mismatch returns exit code 1 and retains the JSON. Omit both model flags for statistics only.

**One decision per review.** The app groups evidence by purpose, changes, schedules and receipts. It can stop locally for insufficient evidence or explicit completion. Other decisions can be missed. Two paths use the same local model.

- **Structured decisions.** For eligible notices a request compares the current plan with historical facts, conditions, exemptions and any completion record. A Chinese quantitative notice with historical data and an inconclusive verdict or a possibly premature exemption based on a proposed fix can get one independent second read of the same evidence. Ambiguous exclusions and claims of completion before the notice can also get a second check. The structured notice path makes at most two model calls per review. When an identifiable completion record appears to require more work, a second check must agree that the same notice still applies. A reminder needs an explicit outstanding duty and a continuous quote from one of the two latest notices. The app checks the quote, some arithmetic, corrections and exemptions locally before citing the notice. This works best with short, clearly scoped records. For a pending commitment with measurable changes, one yes/no request asks whether the premise warrants review. The app assembles the card from original terms and local measurements.
- **Open questions.** First check applicability and exceptions. Only a supported link proceeds. The app checks the snapshot again, then asks the same model for one reversible next step using selected excerpts, including relevant changes, schedules and receipts. The first answer stays out of the second prompt. Either stage can choose silence.

**Limits.** Literal English and Chinese checks can miss paraphrases or complex exceptions. A direct journal confirmation can close a single matching wait, such as receiving the Atlas approval letter. Ambiguous waits or multiple mailboxes may stay open. Removing confirmation can restore the cue.

Measurements use same-topic observations before excerpt selection. Put JSON such as `{"entity":"Atlas","fields":{"deployment":"hosted"}}` or `{"metric":"usage","value":1440,"unit":"hours"}` inside each record's `text`. Comparisons require at least three matched entities across two periods, or three dates for a single source and unit. Detected forwards are skipped. Same-day conflicts suppress the affected series. A stable recurring title in one source needs at least five dates and two elapsed intervals for a gap. See also [rule-based absence cards](stream-mind.md).

[Run the paired scenarios and verify a saved run offline](../examples/personas/README.md). For a smaller smoke test use `uv run --locked python examples/check_stream_scope.py --model MODEL --port PORT --report results.json`. Add `--cases examples/stream_decision_cases.json` for three alternate pairs. Inspect `calls`, `actual` and `insight` together. Use synthetic data only because reports include inputs and outputs.

## Phones and privacy

In the desktop web app use Insights → Access and alerts or run `contextdock stream configure --mobile on --alerts on`. This permits **all editable personal sessions** to see evidence and authorize plans. [Pair a phone](phone-check.md) and test Web Push from the iPhone Home Screen app or Android Chrome. Observer sessions stay excluded. Native companions do not expose this new panel. Alert text contains no source content. The one-batch-per-24-hours budget covers proactive insights only. Existing reminders, watches and task completions have separate rules.

Revoke with `contextdock stream configure --mobile off --alerts off`. Material already seen, explicitly saved or sent cannot be recalled. Use `stream disconnect ID` to withdraw a connection. Previously approved plans, output files, independent memories and existing to-dos need separate management.

Stream caches, permissions, votes, reviews, plans and audit events reside on the original computer in the standalone plaintext personal database. Enable disk encryption. These records are excluded from portable backup and project context. Keep original documents and outputs separately. Reconnect on a new computer. Saved memories and created to-dos are included in personal backups. Vault and project-attached assistants do not support source connections.

[Real model check](../examples/check_stream_live.py) · [Cross-project integration](../examples/check_stream_bridges.py). Both use synthetic records. They cannot establish long-term precision or physical push delivery.
