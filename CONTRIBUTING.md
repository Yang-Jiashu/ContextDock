# Contributing to ContextDock

A useful change starts with a handoff you can reproduce. Include the operating system, client version and expected result. Use synthetic data. Avoid sharing transcripts, private repository paths, project configurations or exported journals in issues.

## Run locally

Use Python 3.11 or newer and uv in a fresh checkout.

```sh
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run contextdock demo
uv run contextdock demo --regression
uv build
```

On a Linux machine with Tk, Xvfb and xauth, run `xvfb-run -a uv run --with pytest-cov pytest -q --cov=contextdock --cov-report=term --cov-report=html` for Python coverage including desktop pairing. The report covers Python code executed by the test process. Browser scripts and native mobile apps have separate checks.

With a compatible Codex CLI and Git installed, `uv run python examples/check_codex.py` starts a temporary signed-out Codex app-server. It checks project configuration, tool discovery, a two-way exchange and MCP resource reads. It does not start a model turn.

For the live dashboard, follow [the Playwright smoke check](examples/check_dashboard.py). It uses an isolated local journal and a headless browser. Run [the Linux upgrade check](examples/check_upgrade.py) with the old archive and the newly built executable to exercise both releases on one temporary journal.

[The phone checks](examples/check_phone.py) use disposable data over loopback. Run them with both Chromium and WebKit to exercise touch controls, pairing, write access, reconnecting and revocation. Test physical devices separately on a trusted network. Never post the terminal QR or a pairing link.

## What to test

- For a new client, show the configuration shape and cover conflicts, idempotency, whitespace in paths and standalone launches.
- For a storage change, exercise two independent clients, rollback on failure and reopening a journal from the previous release.
- For UI changes, verify English and Chinese, narrow screens, keyboard controls and untrusted text.
- For a new distribution target, include a clean install and `contextdock demo` on that platform. See the [build guide](packaging/README.md).

Keep unrelated formatting changes out of a pull request. State which clients you actually ran and which configurations you only inspected.

## Licensing contributions

Keep third-party notices intact and identify material you did not author. For new contributions, please state in the pull request whether you own or control the rights and agree to the [noncommercial license](LICENSE) and to the maintainer offering your contribution as part of this project under separate commercial terms. The maintainer should obtain written permission before including outside contributions in commercial licenses. Copyright stays with the contributor.

For commercial inquiries, [open a public request](https://github.com/Yang-Jiashu/ContextDock/issues/new?template=licensing.yml) with the product, deployment type and intended use. Keep customer data and financial terms private. A public request does not authorize commercial use.
