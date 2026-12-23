# Connect personal evidence sources

[简体中文](stream-sources.zh-CN.md) · [Personal assistant](personal-agent.md) · [Follow-ups](attention.md)

A weekly meeting transcript, the latest Git commits and a revised acceptance decision can all inform a single review. ContextDock checks locations you approve and links suggestions back to their evidence.

## Start with a dedicated folder

Use a folder containing only material you have permission to process. **Consent covers future changes and new supported files at this location.** The standalone personal workspace caches records locally in plaintext. Keep sensitive data out of the source. Common credential patterns are checked, but this cannot find every secret.

```sh
contextdock stream connect docs ./meeting-notes
contextdock stream connect docs ./meeting-notes --confirm PREVIEW_DIGEST
contextdock stream sources
contextdock stream sync
contextdock stream list
```

1. The preview includes the location, count, up to two samples and a digest. Review all files before replacing `PREVIEW_DIGEST` with the returned `digest`. Changes before approval require a fresh preview.
2. `sync` refreshes once. Use `contextdock stream run --interval 30` to poll every 30 seconds and advance approved plans while the process runs. The personal assistant service also checks in the background. Checks stop during sleep or when all services exit.
3. Use `contextdock stream show KEY` with a key from `list` to inspect supporting records. No suggestions may be warranted. Checks use local rules by default. Before turning on model review, verify how your chosen local service handles data.
4. Run `contextdock stream disconnect 1` with the ID from `sources` to stop reading a source and erase its cache. Manage separately saved memories, generated files and original records independently.

Use the standalone personal workspace. Project-attached and encrypted workspaces do not support these connections. Mobile access, if enabled, applies to all paired sessions with editing privileges.

## Inspect links while data arrives

After connecting a mail export and a calendar, run `contextdock stream graph` to inspect current links. During each successful scan the local database connects distinct source types with the same normalized topic. For example, a message titled “Re: North Pier opening” can connect to a calendar event titled “North Pier opening” before the meeting takes place. In the personal Graph, select either endpoint to inspect its title, source type and time. Remote access to these records requires both edit access and `stream configure --mobile on`.

Matching ignores case and repeated whitespace. Mail parsing removes common reply and forwarding prefixes. Each record connects to the nearest earlier match from another source type. The comparison skips empty, short or potentially truncated topics and common calendar boilerplate. Similar wording, dates alone and the same sender do not establish a link. A matching topic says nothing about cause, approval or a person's intentions. Matching can miss paraphrases and join unrelated events sharing a distinctive title.

The stream graph stores only references to the active cache, versions and observation times. It excludes the personal journal. Failed scans, disconnections and changed records remove unsupported links at the next update. This differs from the [case history](first-song.md), which records the evidence available at each decision and has its own removal command. Neither graph initiates actions or notifications.

## Supported sources

Use the installed [read-only Google collectors](google.md) for Gmail and Google Calendar. The assistant reads explicitly connected local snapshots. ContextDock does not discover accounts or browser profiles, sign in to mail, calendar or GitHub, or fetch upstream changes by itself. Use the original application or a trusted local sync tool to refresh the export. An optional read-only collector is described below.

| Kind | Location and coverage |
| --- | --- |
| `personal` | Omit the path. Reads active memories, open goals and user text from recent answered requests in this personal workspace. |
| `docs` | One file or a flat directory of TXT, MD, CSV, SRT, VTT and PDF files, including meeting notes and transcripts. PDFs need selectable text, at most ten pages and 12,000 characters. |
| `mail` | One EML file, a flat EML directory, or Maildir with `cur` and `new`. Uses subject, date and plain text. Message IDs support deduplication. Attachments and HTML-only messages are unsupported. Quoted messages and signatures can contain private text. |
| `calendar` | One ICS calendar. Uses event UID, start, summary and description. UTC, named TZIDs with installed timezone data and all-day dates are supported. All-day dates map to midnight UTC. Cancelled events are skipped. Expand recurring events to individual UIDs and give times an explicit time zone. |
| `git` | A trusted working tree with a real `.git` directory and Git installed. Reads the most recent 200 commit IDs, commit times and subjects on HEAD locally. Excludes patches and working files. |
| `github` | One repository's JSON or JSONL issue or pull request export with the `id,number,title,body,state,updatedAt` fields from `gh issue list` or `gh pr list`. |
| `chat`, `agent` | JSON or JSONL records with optional `role` of `user` or `assistant`. System and tool messages are skipped. |
| `history` | JSON or JSONL browser export with `url`, `at` and optional `title`. Keeps the HTTP(S) hostname and title. Paths, queries and fragments are omitted from the text. Titles can still reveal searches. |
| `jsonl` | Custom dated records as below. Use a shared `topic` to connect evidence across sources. |
| `docthinker` | One schema 2 [DocThinker](https://github.com/Yang-Jiashu/Doc-thinker) research JSON page of up to 100 memories. Tracks revisions by session and memory ID. Only confirmed, currently valid entries qualify. Archived, expired and withdrawn entries leave the snapshot. Keep each connection on the same page. |
| `workplace` | Complete [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker) `WorkplaceInsightHarness.analyze_information` JSON. Only eligible low-sensitivity observations directly cited by work objects qualify. Excludes people profiles and inferred motives. |
| `horizon` | [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS) 0.1 `lhos status --json` or `lhos graph --json`. Selects upstream tasks needing review and omits verified, blocked and busy tasks. No artifact access or task restart. |

## Optional collectors for IMAP, subscribed calendars and GitHub

The source checkout includes [a standalone desktop script](../examples/sync_stream.py). It reads a specific source over TLS only when you launch it. The script cannot be started from a web client or model request. It has no send, edit, delete or upload commands. These examples require the matching ContextDock Python installation. Work in the trusted checkout and select a private local output directory outside the repository or any shared folder.

Set private values in your environment with your password manager or another trusted mechanism. The flags take **variable names only**. Never paste credentials or a calendar URL into a command line, a chat, the repository or an issue. For each source you want, run just its command. Substitute your actual host, account and repository. Check the output privately before attaching it.

```sh
python examples/sync_stream.py imap --host imap.example.org --account reader@example.org --password-env CD_MAIL_PASS --out ~/private/inbox.jsonl
python examples/sync_stream.py ical --host calendar.example.org --feed-env CD_FEED_URL --out ~/private/events.jsonl
python examples/sync_stream.py github --repo owner/repo --out ~/private/issues.jsonl
```

- IMAP uses TLS on port 993, opens the chosen folder read-only and fetches messages with `BODY.PEEK[]`. A provider allowing IMAP with an app password is required. Use `--folder Updates` to select a simple ASCII folder name instead of INBOX. A message is downloaded in full, including attachments, but only the selected text is exported. Keep each message under 2 MiB and the entire selection under 8 MiB. A message without a plain text body prevents refresh.
- The calendar variable contains the complete private HTTPS URL at the exact specified host on port 443. Redirects, URL user information and compressed responses are not accepted. The same ICS restrictions as above apply.
- GitHub requests the most recently updated issues and pull requests from `api.github.com`. Public repositories work without credentials. To supply a repository-scoped read-only token, add `--token-env CD_GH_READ`. No ambient GitHub token or CLI account is used.
- IMAP and GitHub export the most recent 25 items by default. Use `--limit N` for 1–100 items. Older items leave the snapshot as the selection moves. Each HTTPS response and final snapshot is limited to 2 MiB.

Connect each export using its matching kind. For example, run `contextdock stream connect mail ~/private/inbox.jsonl`, review, then repeat with `--confirm PREVIEW_DIGEST`. Use `calendar` for the events file and `github` for issues. The first JSONL line contains a format label, source kind, source fingerprint, count and checksum. The remaining lines are local evidence records. Keep this file private and do not edit it by hand.

By default a collector exits after one pass. To poll, add `--interval 600` to its command in a separate terminal. This refreshes the file every ten minutes while running. Run ContextDock separately for automatic analysis. On provider or validation errors the collector prints a short error and preserves the previous file. **A readable file can be out of date.** Check the collector before relying on apparent silence. An empty successful response intentionally clears earlier entries. Stop with Ctrl+C, disconnect the source and separately delete the export when no longer needed.

## Provide your own records

Save one object per line in UTF-8 as `phone.jsonl`. Use the real dates of your observations. Preview with `contextdock stream connect jsonl ./phone.jsonl` and follow the approval steps above.

```jsonl
{"key":"demo","at":"2026-11-06T09:30:00+08:00","topic":"Phone demo","title":"Goal","text":"I plan to record a phone demo on Friday."}
{"key":"test","at":"2026-11-07T15:00:00+08:00","topic":"Phone demo","title":"Acceptance","text":"Browser simulation passed. Cellular delivery is still unverified."}
```

- A `.json` array of objects also works. Use offset-aware ISO times or Unix seconds in `at` or `timestamp`. Put up to 1,800 characters in `text` or `content`. Titles retain up to 160 characters and topics up to 100. The title usually supplies the default topic.
- Use a stable `key` or `id` of up to 128 characters, free of private information. Keep this value for corrections. When omitted, an identity derived from time and content changes with edits. Duplicate identities invalidate the whole read.
- To prepare an issue export, use `gh issue list --state all --limit 100 --json id,number,title,body,state,updatedAt`. Save the output to a temporary file first. Check that the command succeeded and the scope is right before replacing the connected export.

## Updates and troubleshooting

Each successful snapshot replaces the previous evidence for that source. Removing an item withdraws it. A JSON array of `[]` explicitly clears a list. Blank JSONL and malformed files put the source in an error state. Cached evidence is excluded until recovery. Check `contextdock stream sources`, correct the file, then use `contextdock stream sync`. Keep terminal output containing private locations and samples off public channels.

Each external source supports up to 256 files, 2 MiB per file, 8 MiB total and 1,000 records. Directory scans skip hidden names. Use regular files without symlinks or hard links. Long documents, mail and GitHub bodies split into 1,800-character records with up to 120,000 characters per body. Use UTF-8 for plain text. Documents, work analyses and task snapshots without native timestamps use the file modification time. Avoid rewriting unchanged exports.

## Verify against all three upstream projects

From the ContextDock source root, substitute the paths of trusted checkouts. The command downloads Python dependencies. This optional test imports all three producers and runs in a temporary workspace with synthetic records. It checks that one review contains a revised research decision, a direct work graph observation and a stale upstream task. Archiving the decision withdraws that evidence. Verifying the task clears the review. No model, personal account or phone is needed.

```sh
uv run --no-project --with-editable . --with aiohttp --with 'networkx>=3' --with pyyaml python -B examples/check_stream_bridges.py --docthinker ../Doc-thinker --workplace ../WorkplaceThinker --horizon ../LongHorizonOS
```
