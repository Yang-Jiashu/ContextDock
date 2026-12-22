# Attention 1.0 · Keep track of the result you’re waiting for

[简体中文](attention.zh-CN.md) · [Personal assistant](personal.md) · [Phone setup](phone-check.md)

**[ContextDock v3.0.0](../README.md#download)** includes Attention 1.0.0. Use the web app to create and manage watches. For native phone access, upgrade both the host and the phone app to v3.0.0 and pair with full access.

Watches check an outcome at a time you specify. To find unexpected changes, such as a break in a regular schedule of updates, see [Insights](stream-mind.md).

On Wednesday, a browser simulation passes. On Thursday, you decide Friday’s video has to show a real iPhone receiving a task completion alert on its lock screen over cellular data. Dori can tell you that the earlier review used the old criteria. If you check off the recording before the shoot, Dori stays quiet.

## Replay the change in one minute

For the interactive demo, choose **8** in the [Quickstart launcher](../packaging/quickstart/README.md#english). To try both terminal and interactive modes from the source directory, use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked
uv run python examples/attention_demo.py
uv run python examples/attention_demo.py --serve
```

The first run finishes in the terminal. The second creates a fresh temporary space, opens the local web app and stops at the decision point. The [Chinese walkthrough](../examples/attention_demo.py) uses synthetic data and a scripted reply. No model, account or phone is required. It previews and confirms two revisions of a DocThinker record, dispatches a real local handoff and checks that the obsolete answer no longer appears in the evidence.

1. On **Today** (今天), open the watch and expand **Evidence** (判断依据). Check the goal step, the v2 DocThinker decision and the linked filming preference. The old reply remains in conversation history.
2. In **Goals** (目标), tick the recording step. Return to **Today**. The cue disappears. Reopen the step to bring it back if the watch still needs review.
3. Press Ctrl+C to stop. The temporary space is removed on normal exit. Keep the one-use link private and leave personal data out of the demo.

The commands below assume this version of `contextdock` is installed in your active environment. In a uv checkout, prefix them with `uv run`.

## Watch a result of your own

Run `contextdock --lang en personal --open`. Open **Watches** from **Today** or **Goals**. Choose **New watch**, enter what matters to you, the evidence you expect and when to check. Optionally select an open goal step and an active personal memory. Saving pins that step and the selected memory revision.

**Find ideas** compares recurring terms in recent goal steps, active memories and your questions in completed conversations. It offers up to three local suggestions. Choose **Use as draft**, edit the details and save only what you want tracked. A word match is a lead. Dori has no automatic access to your inbox or calendar.

| At check time | What happens |
| --- | --- |
| No confirmation on file | Dori asks you to check. Choose **Mark handled** if you took care of it elsewhere. |
| An agent answered the linked step | You decide whether the answer meets the criteria. The step stays open. |
| The pinned revision changed or an answer relied on outdated context | Review the change. Edit the watch to confirm the current revision. |
| A linked source was deleted, expired or became unavailable | Dori stays quiet until you replace or restore the source. |
| The step is complete or you paused, handled or dismissed the watch | No cue. |

**Today** shows only the earliest due item that needs your attention. Open **Watches** for the rest. **Mark handled closes only the watch.** It leaves the goal step unchanged. Choose **In one hour** to defer a check, or **Dismiss** to stop following it. Deleting the watch leaves the goal and memory intact.

**Draft a question** starts with the goal and expected result. Choose memories or a step in **Evidence** if needed. Check the full preview and recipient before sending. Discovery, checks and drafting require no model calls.

## Inspect and change watches from the CLI

Substitute your own time with a UTC offset or `Z`. Use the returned watch `id` and the latest `revision`. These examples assume the first watch in a new space.

```sh
contextdock attention suggest "phone alert"
contextdock attention create "Film the opening" --expect "A recording of the lock screen alert" --at 2030-09-06T09:00+08:00 --request-id video-1
contextdock --local-time attention list
contextdock attention show 1
contextdock attention snooze 1 --revision 1 --until 2030-09-06T10:00+08:00
contextdock attention resolve 1 --revision 2
```

- Add `--step GOAL_ID ITEM_ID` and `--memory ID REVISION` to `create` to link a step’s to-do ID and a reviewed personal memory revision. Check these references in the results of `suggest`.
- `update ID --revision REV --intent ... --expect ... --at ...` reactivates the watch and replaces it in full. Repeat the link options to keep them. The commands `pause`, `resume`, `dismiss` and `delete` also require the ID and `--revision`.
- After a conflict, run `show` again. Use `contextdock --envelope attention ...` for a structured error with `current_revision`. The separate `contextdock watch` command still tracks Git changes.

## Bring in evidence from your other projects

### Follow a DocThinker memory revision

Prepare a research memory page using the [DocThinker guide](docthinker.md). Replace the session ID and use the preview’s top-level `digest` for the approved selection.

```sh
contextdock docthinker preview memories.json --scope research --session "#00001"
contextdock docthinker import memories.json --scope research --session "#00001" --confirm PREVIEW_DIGEST
```

Inspect the saved entry in **Memory** and select it in **Watches**. **Evidence** shows the source ID, scope and source version. Importing newer content from the same source can invalidate the pinned local revision and answers based on it. **Imports are one-way.** If the source changes or is withdrawn, review the local copy.

### Pick one follow-up from WorkplaceThinker or LongHorizonOS

Use a trusted local UTF-8 JSON export you have permission to process, up to 2 MiB. ContextDock reads these snapshots without starting either application.

- For [WorkplaceThinker](https://github.com/Yang-Jiashu/WorkplaceThinker), save the full analysis returned by `WorkplaceInsightHarness.analyze_information` as `case.json`, including `harness`, `work_graph` and `evidence`. A work item citing a low-sensitivity direct observation can yield a neutral verification question. Multiple items citing the same event yield one question. People profiles and hypotheses are excluded. [Example analysis](../tests/test_attention_workplace.py)
- For [LongHorizonOS](https://github.com/Yang-Jiashu/LongHorizonOS), save schema 0.1 output from `lhos status --json` or `lhos graph --json` as `status.json`. Dori prioritizes stale or invalid upstream tasks and can suggest a ready, unverified task. Busy, verified and blocked tasks are skipped. Dori does not open artifacts or restart work. [Example status](../tests/test_attention_horizon.py)

Preview the relevant file first. This step saves no watch or memory.

```sh
contextdock attention intake workplace case.json --at 2030-09-06T09:00+08:00
contextdock attention intake horizon status.json --at 2030-09-06T09:00+08:00
```

Check `target` and each candidate’s `source_id`, `expectation`, `memory_note` and `omitted_references`. If references were omitted, check the original context. Copy **one item’s** `digest` into the matching command below. Run only the command you intend to approve.

```sh
contextdock attention intake workplace case.json --at 2030-09-06T09:00+08:00 --confirm WORKPLACE_ITEM_DIGEST
contextdock attention intake horizon status.json --at 2030-09-06T09:00+08:00 --confirm HORIZON_ITEM_DIGEST
```

Use `--id SOURCE_ID` to narrow the preview. Confirmation saves a watch and its linked private snapshot note together. Changes to the file contents, destination or check time require a fresh preview. Repeating an identical confirmation creates no duplicate. If the list is empty, check the export format and task states. Snapshots do not sync automatically. Review, update or close the watch yourself when the situation changes.

## Phones, privacy and backups

- **Mobile web.** Start `contextdock --lang en personal --remote` on the computer and [pair over private HTTPS](phone-check.md). On iPhone, add the page to your Home Screen in Safari and launch it from the icon. On Android use Chrome. Enable alerts in Settings before the check and keep the computer online. Push notifications use generic text. Several checks due together can share one alert. Missed alerts are not replayed on restart. Check your notification settings after pairing again.
- **Native clients.** The [iPhone](../mobile/ios/README.md) and [Android](../mobile/android/README.md) companions let you review the first due item in the foreground, mark it handled or defer it one hour. Use the web app for full evidence and management. Native watch alerts do not appear on the lock screen. Read-only pairings cannot access watches.
- **Storage.** The standard local space stores plaintext. Shell history, previews, exported files and paired devices with edit access can reveal private text. For an [encrypted space](vault.md), use commands such as `contextdock attention --vault list`. Putting `--project DIR` before `attention` selects a project’s attached private space and cannot be combined with `--vault`. Watches stay out of the shared journal. A question you explicitly send in an attached project enters that journal.
- **Moving computers.** Make a [personal backup](backup.md) or a [separate attached backup](attached-backup.md). Restore it with a version that supports Watches. Deleting a watch leaves imported memories, source files, messages and existing backups in place.
