# Inferred links in the personal graph

A mail says “鹊桥项目报销已批准”. A calendar entry says “鹊桥项目审批不通过”. A secretary should raise a **possible conflict**, show both statements, and leave the approval unresolved. ContextDock does this on sync, even when the subjects differ. The result is a lead to check. It cannot grant an agent permission to spend, send mail or change the calendar.

## Check an inference

1. Connect [mail and calendar](google.md) or consent to local sources through `contextdock stream connect`. Run `contextdock stream sync` for a fresh snapshot.
2. Open **Graph** on the host. Select a linked source, expand the score below **Inferred link** and read the excerpts, origin, score and timestamps. The exact wording follows your display language. `contextdock stream graph` shows the IDs, evidence and revisions. Treat this output as private. It can contain body excerpts.
3. Choose **Reject this link** on the host if the inference is wrong. The records stay intact. To use the CLI, copy the source and target IDs from the edge in their displayed order.

```sh
contextdock stream reject-link signal:1 signal:2
contextdock stream restore-link signal:1 signal:2
```

Dismissals apply to those two versions and survive another sync. A source change allows a new assessment. Restoring a rule link recomputes it immediately. Restoring a model pair makes it eligible for another review. Revoking a source, an unhealthy sync or a superseded revision withdraws the affected links. A later healthy sync can rebuild eligible rule matches. Model links require fresh review after withdrawal.

## How links form

- **Same topic** retains the original cross-source subject match. The graph skips generic topics and truncated prefixes.
- **Local rule** looks for a shared reference or distinctive name plus compatible activity words in Chinese or English. For example, “OR824 配送物流” and “OR824 shipment confirmed” share an order reference and a delivery concept. Conflicting explicit reference sets exclude a semantic pair. Qualifiers around both terms help distinguish a possible dependency, disagreement, correction, corroboration or general relation.
- **Local model** can review ambiguous pairs when you opt in. ContextDock sends up to 120 characters each of title and body per record to the selected loopback server. Use a server you trust with this data. It must support the [stream model interface](stream.md). Opening Graph never starts model review.

```sh
contextdock stream relate --model YOUR_LOCAL_MODEL --port 8080 --limit 4
contextdock stream relate --model YOUR_LOCAL_MODEL --port 8080 --discover --watch --interval 60
contextdock stream clear-model-links
```

Stop the watcher before clearing links to prevent it from inferring them again. A pass reviews one to six pairs. With `--discover`, each observation can add up to two nearby earlier candidates of other source types within three days, even without shared words. **Timing alone never publishes an edge.** A model can abstain. A one-off `--force` retries abstentions while respecting dismissals. ContextDock rechecks versions and literal excerpts after review. The extra graph metadata stores offsets into the authorized records and fixed labels, without copying excerpts or saving model reasoning.

The numeric strength is a heuristic ranking score. It does not estimate probability. A matching code and activity score 93, a distinctive term with different activity wording scores 82, and accepted model classifications score 80. The graph excludes the private personal journal from this source comparison. Linked excerpts can be visible on editable paired devices if you enable stream access. A large view may omit excerpts to stay within the response budget.

## Limits

Retrieval considers the first 512 characters of each field and caps recent neighbors per anchor. It can miss distant, rare or highly paraphrased links. Repeated names, indirect quotations, ambiguous negation and unrelated events under one reference can produce wrong links. A conflict label never chooses which source is true. Inferred links are excluded from automatic expansion of context drafts. Verify original records before acting.

Run the mail/calendar fixtures and CLI feedback checks with `python -m pytest tests/test_stream_graph.py`. They work offline and simulate model verdicts for validation tests.

### What the reviewer can see

Each model request contains one independent pair. Two messages about the same person cannot influence one another through other candidates in a shared prompt. The model selects a label. The host resolves both citations from source text, checks for a revocation between requests and refreshes the sources before writing. A malformed response discards the batch. An unchanged abstention is cached per model name, prompt and pair of record versions. Use a distinct model ID or `--force` when replacing the weights. A concrete obstacle to a stated requirement keeps the requirement in force unless the text explicitly replaces it.

In the secretary view, an exact topic takes precedence. A unique project-number prefix on an otherwise exact match may connect a bare topic to its evidence. Multiple competing project numbers suppress this fallback. The [desktop focus view](secretary.md) reads live evidence on demand. No model is asked to rank permissions.
