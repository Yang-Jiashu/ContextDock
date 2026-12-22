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

For continuous review use `contextdock --lang en stream run --model Qwen3-30B-A3B-Instruct-2507 --port 18763`. This grants the current process access to candidates from every connected source. Selection covers up to six observations within the last 180 days and favors different sources. Each request includes IDs, versions, dates, kinds, titles, topics and the first 260 characters of each selected body. Requests go to the chosen 127.0.0.1 port without account keys or browser credentials. Check that your server does not forward requests. Matching input is cached for up to 24 hours. Use `review --force` to reconsider. A model can recommend silence. Model-only suggestions cannot send alerts or approve plans. Local rule checks remain independent.

## Phones and privacy

In the desktop web app use Insights → Access and alerts or run `contextdock stream configure --mobile on --alerts on`. This permits **all editable personal sessions** to see evidence and authorize plans. [Pair a phone](phone-check.md) and test Web Push from the iPhone Home Screen app or Android Chrome. Observer sessions stay excluded. Native companions do not expose this new panel. Alert text contains no source content. The one-batch-per-24-hours budget covers proactive insights only. Existing reminders, watches and task completions have separate rules.

Revoke with `contextdock stream configure --mobile off --alerts off`. Material already seen, explicitly saved or sent cannot be recalled. Use `stream disconnect ID` to withdraw a connection. Previously approved plans, output files, independent memories and existing to-dos need separate management.

Stream caches, permissions, votes, reviews, plans and audit events reside on the original computer in the standalone plaintext personal database. Enable disk encryption. These records are excluded from portable backup and project context. Keep original documents and outputs separately. Reconnect on a new computer. Saved memories and created to-dos are included in personal backups. Vault and project-attached assistants do not support source connections.

[Real model check](../examples/check_stream_live.py) · [Cross-project integration](../examples/check_stream_bridges.py). Both use synthetic records. They cannot establish long-term precision or physical push delivery.
