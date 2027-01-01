<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/readme/frost-en-compact.webp">
    <img width="100%" src="docs/readme/frost-en.webp" alt="ContextDock · A personal agent for the promises you mean to keep.">
  </picture>
</p>

<p align="center">
  <a href="README.zh-CN.md">中文</a> · <strong><a href="#download">Download</a></strong> · <a href="#just-in-time">Film</a> · <a href="#use-your-phone">Phone</a> · <a href="#cli-and-mcp">CLI</a>
</p>

**ContextDock is a personal agent that runs on your computer.** Dori connects the mail, calendar and agent conversations you share. It remembers why plans changed, reschedules private tasks with permission and shows its sources when you have a decision to make.

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme/debut-en-compact.webp">
  <img width="100%" src="docs/readme/debut-en.webp" alt="As you type, Dori finds a saved train time. Take the 18:09 and arrive 13 minutes early. Take the 18:39 and miss the first 17 minutes.">
</picture>

## Just in Time

**It’s 17:40. Lin has 29 minutes to leave.** Twice already, he’s told his friend Yan, “Next time.” Tonight is Yan’s debut. Dori checks the two invitations, the team meeting and the train times, then asks one question.

> Want to send the weekly update now and ask the team if they can skip the meeting?

<a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-MemoryGraph.mp4">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/brand/memory-graph.jpg">
    <img width="100%" src="docs/brand/memory-graph.webp" alt="In this film excerpt the graph connects two missed rehearsals with the concert on May 18. Download the full film.">
  </picture>
</a>

<p align="center"><strong><a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-MemoryGraph.mp4">Film · 60s · 中文</a></strong> · <a href="docs/first-song.md">Replay the month</a> · <a href="docs/brand/film-credits.txt">Credits</a></p>

When the sixth teammate withdraws consent, the old approval expires. The meeting stays on the calendar. The film dramatizes an accelerated 30-day test with local Qwen3, fictional travel data and isolated mail and calendar services.

## Which deadline actually needs me?

The spring exhibition asks you to choose one print. Dori puts the cutoff in your time zone, keeps the original condition beside it and prepares a short question you can use to verify the details.

<p align="center"><a href="docs/quiet.md"><img width="438" src="docs/readme/matters-en.png" alt="A fictional exhibition notice in Secretary with a local cutoff, original wording and permission to follow just this matter."></a></p>

| What changes | How Dori follows up |
| --- | --- |
| You promise to share materials and find only part of the set | Distinguishes a promise, partial delivery and an acknowledgement. Stops nudging without claiming the rest was delivered. |
| Two applications have the same subject | Scopes evidence by account, conversation and item reference. Permission for one does not cover the other. |
| Several messages report one broken build | Checks the repository, run and retry. Recovery withdraws the pending automatic to-do. A fresh failure gets a new review. |

**New in 3.5** · [Gmail context](docs/google.md) · [GitHub Actions](docs/operations.md) · [Setup, limits and replay](docs/quiet.md#english). The screenshot uses a fictional notice. Connect sources explicitly and approve automatic follow-ups separately.

## Can Grandpa pick her up tonight?

You’ve asked twice about evening pickup before your night shift. The daycare register says Grandpa is approved. A newer email says he isn’t. Dori puts both records beside your question and leaves a review of the same center’s summer art class in the background.

| What you do | What changes next time |
| --- | --- |
| Choose **Show less** for two different missed bulletins on different days | Similar gaps stay quiet. A fresh conflict is evaluated separately. |
| Allow follow-up for a topic for 30 days | Dori maintains one undated private to-do and withdraws it if its evidence disappears. |
| Check off focus blocks in the afternoon on the last three recorded days for a topic | Your next authorized block favors afternoons, subject to your calendar and explicit preferences. |

On your computer, open **Today → Secretary → Quiet discovery**. It starts off. [See the controls](docs/quiet.md) · [Replay the longitudinal comparison](docs/quiet-evaluation.md)

## Switch agents without starting over

Save “Take the 18:09 train” from a Codex reply. Attach it when you ask Claude to check your plan. In the [graph](docs/graph.md), follow the solid line back to the original reply. The dashed arrow shows which request included the memory.

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme/graph-en-compact.png">
  <img width="100%" src="docs/readme/graph-en.png" alt="The context graph connects Yan’s debut, the train check, the Codex reply and Claude’s review through the saved 18:09 departure.">
</picture>

<sub>Today and Graph show the v3.3.0 web app with the same sample records and scripted replies. Exploring the graph makes no model calls.</sub>

## Keep 45 minutes free when a meeting runs over

“Find me 45 minutes tomorrow to review the contract.” When the calendar update comes in, Dori moves the same private to-do to 11:00. If there’s no time left, you decide what gives.

<a href="docs/autonomy.md"><img width="100%" src="docs/readme/schedule-en.svg" alt="Scheduling illustration. The meeting runs an hour longer and the same contract review moves from 10:00 to 11:00."></a>

[Delegate one private work block](docs/autonomy.md) for up to 31 days. Revoke it anytime. Automatic changes require a running personal service, polling and fresh calendar snapshots. Scheduling cannot edit external calendars, send email, sign contracts or make payments.

<details>
<summary><strong>How does Dori decide when to interrupt?</strong></summary>

- **Connect the clues.** A school email requires authorized pickups. A family chat says Grandpa is collecting the kids tonight and his name is missing. Inspect [both sources](docs/semantics.md) and dismiss a mistaken link. The nearby court booking stays out of the way.
- **Remember why the plan changed.** Switch from comparing quotes to checking the exit clause. The [next review](docs/secretary.md) keeps the new goal and the original limits on signing and payment.
- **Surface one decision at most.** Open **Today → Secretary** on your computer or run `contextdock secretary focus`. If nothing needs a decision, the spot stays empty.

In [12 isolated scenarios](docs/secretary-field.md) with synthetic data and local Qwen3, v3.3.0 passed [264 checks](docs/secretary-results.json). The [multi-year replay](examples/secretary_year.py) uses a simulated clock.

</details>

## Download

**Standalone builds include Python.** Check the [v3.5.0 release][release], [SHA-256 checksums][sha] and [signing status](docs/signing.md) before opening. Windows and macOS builds lack publisher signatures.

<p align="center">
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-windows-x86_64.zip"><img width="48%" src="docs/readme/get-win.svg" alt="Windows x64"></a>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64.tar.gz"><img width="48%" src="docs/readme/get-linux.svg" alt="Linux / Ubuntu x64"></a><br>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64.tar.gz"><img width="48%" src="docs/readme/get-arm.svg" alt="macOS · Apple silicon"></a>
  <a href="https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64.tar.gz"><img width="48%" src="docs/readme/get-intel.svg" alt="macOS · Intel"></a>
</p>

**Desktop icons** — Windows includes the Frost icon. On Mac, extract the [Apple silicon app][app-arm] or [Intel app][app-intel] and drag ContextDock.app into Applications. For the [Linux desktop download][menu], extract it and run `sh install-desktop.sh` as your desktop user.

Extract the archive. In the [desktop window](docs/desktop.md), choose **Local only → Start and open assistant**. Type **Remind me tomorrow at 3 pm to pick up a parcel**, check the time and save it. No model account required.

<details>
<summary>Launch commands, model setup and migration</summary>

| Computer | Launch after extracting |
| --- | --- |
| [Windows x64][win] | Double-click `contextdock-windows-x86_64.exe` |
| [Mac · Apple silicon][arm] | `./contextdock-macos-arm64` |
| [Mac · Intel][intel] | `./contextdock-macos-x86_64` |
| [Linux / Ubuntu x64][linux] | `./contextdock-linux-x86_64` |

- **Models** — [Connect an agent](docs/providers.md) on your computer. Choose Codex, Claude Code, DeepSeek, Ollama or a custom API. External providers receive the requests you send them and may charge for them.
- **Sources** — Preview and authorize [local records](docs/stream-sources.md) or [Gmail and Google Calendar](docs/google.md). Enable [local model review](docs/semantics.md) separately to find connections across different wording.
- **Upgrades** — Let tasks finish and stop services and workers. Back up your [personal space](docs/backup.md), [projects](docs/project-backup.md) and [attached private data](docs/attached-backup.md) separately. After [updating](docs/updates.md), pair phones again, enable alerts and reconnect custom APIs.
- **Privacy** — Personal and project spaces are separate by default. Ordinary spaces, default personal backups and source caches are plaintext. Keep them private and check [what the vault protects](docs/vault.md).

</details>

## Use your phone

Keep your computer awake and the service running. Join both devices to the same [Tailscale](https://tailscale.com/download) network and enable MagicDNS, HTTPS and Tailscale Serve. Choose view-only or full access on your computer, [check the connection](docs/phone-check.md) and scan the QR code.

**iPhone** users on iOS 16.4+ should add the web app to the Home Screen in Safari, then launch it from the icon before pairing. **Android** users can open it in Chrome. Task completion alerts use Web Push. [Cellular access and lock-screen delivery](docs/phone-field.md) still need verification on physical phones. If the old icon persists, remove the Home Screen shortcut, add it again, pair and enable alerts.

<details>
<summary>Native previews, alerts and revoking access</summary>

- The [Android 8+ test APK][android] uses a new test key for each build. Disconnect and uninstall any earlier preview first.
- For iOS 17+, [build from source in Xcode](mobile/ios/README.md) or provision and sign the [unsigned IPA][ios]. The [simulator ZIP][sim] only works in Xcode Simulator on Mac.
- Full access covers the entire space. [Revoke access](docs/devices.md) on your computer. After a restart or session expiry, pair again and enable [task alerts](docs/remote.md).

</details>

## CLI and MCP

With Python 3.11+ and [uv](https://docs.astral.sh/uv/), run these commands from the extracted [source][source]. A [Quickstart ZIP][quickstart] and [Python wheel][wheel] are also available.

```sh
uv tool install .
contextdock personal --open
```

To see two MCP clients hand off a task, run `contextdock demo --board` in another terminal. It uses a temporary project and needs no model key. Press Ctrl+C to exit.

[24 MCP tools](docs/projects.md) · [CLI and JSON](docs/context.md) · [Long-term memory](docs/memory.md) · [DocThinker](docs/docthinker.md) · [Agent relay](docs/relay.md)

---

[User guide](docs/personal.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Brand kit](docs/brand/README.md)

**[License](LICENSE)**　Source available. Free self-hosting is limited to noncommercial use. Internal business use, paid services, resale and commercial integration require [prior written permission](https://github.com/Yang-Jiashu/ContextDock/issues/new?template=licensing.yml). Fees or revenue sharing are negotiated separately. Earlier releases under [Apache-2.0](https://github.com/Yang-Jiashu/ContextDock/blob/v3.5.0/LICENSE) retain their original terms.

[release]: https://github.com/Yang-Jiashu/ContextDock/releases/tag/v3.5.0
[win]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-windows-x86_64.zip
[arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64.tar.gz
[intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64.tar.gz
[linux]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64.tar.gz
[quickstart]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-Quickstart.zip
[sha]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/SHA256SUMS
[source]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0.zip
[android]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-android-test.apk
[ios]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-ios-unsigned.ipa
[sim]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-ios-simulator.zip
[wheel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/contextdock-3.5.0-py3-none-any.whl
[app-arm]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-arm64-app.zip
[app-intel]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-macos-x86_64-app.zip
[menu]: https://github.com/Yang-Jiashu/ContextDock/releases/download/v3.5.0/ContextDock-3.5.0-linux-x86_64-desktop.tar.gz
