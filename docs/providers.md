# Choose an agent or connect your own API

[中文说明](providers.zh-CN.md) · [Desktop](desktop.md) · [Personal assistant](personal.md) · [Phone access](remote.md) · [Agent handoff](agent-runtime.md)

Want a second opinion on a plan? Have Codex write the first draft and ask a DeepSeek model to check it. Both workers run on your computer. You choose the recipient and review the text before dispatch. The selected provider can process the approved text and charge for it.

## Connect from a chat

From a checkout of the latest main branch, run `uv run contextdock --lang en personal --open`. Choose **Connect an agent**, enter a unique name and select a harness or API. Test the connection if desired, then choose **Start and select**. Repeat with different names to run two models from the same provider. Stop workers created in this tab from the same dialog. Disconnecting the local session or shutting down the service removes these connections.

[![Select a custom API in the local browser](showcase/providers-en.png)](deepseek-harness.md)

For [phone access](desktop.md), set up the workers on the computer first. Phones can select a running worker. Review the destination again after switching gateways or restarting a worker. Native CLIs may add runtime metadata such as a temporary working directory. Only send text to providers you trust.

## Start on the computer

Open `contextdock desktop`. Select a worker. Choose **Set API** to enter the base URL, protocol, model ID and key for this session. Confirm with **Use this session**. The desktop form keeps the key in memory. For repeatable setup with named profiles, use the CLI below.

| Worker | What you need | Optional profile protocol |
| --- | --- | --- |
| `codex` | [Codex CLI](https://developers.openai.com/codex/cli/) and a local login or gateway | `responses` |
| `claude` | [Claude Code](https://code.claude.com/docs/en/setup) and a local login or gateway | `messages`, base URL ending in `/v1` |
| `dsh` | [DeepSeek Harness](deepseek-harness.md), the `dsh` command and a key | `chat` |
| `deepseek` | Direct HTTP access to DeepSeek via `DEEPSEEK_API_KEY` | `chat` |
| `api` | A compatible endpoint and exact model ID | `chat`, `responses` or `messages` |
| `ollama` | [A local Ollama model](ollama.md) | Uses Ollama settings |
| `stdio` | [A trusted external program](stdio.md) | Uses `--adapter` |

Install CLI harnesses on the computer's PATH outside the project. A profile overrides the model and endpoint for the selected worker. Each CLI harness requires a key when using a profile, even on loopback. Direct API workers do not require the corresponding CLI. All built-in workers handle confirmed text requests. They do not drive an open IDE.

## Try Codex and DeepSeek together

Set `DEEPSEEK_API_KEY` privately in the terminal that will start ContextDock. Use your secret manager or one of these prompts to keep the key out of shell history.

**Bash on macOS or Linux**

```bash
read -rsp 'DeepSeek API key: ' DEEPSEEK_API_KEY
echo
export DEEPSEEK_API_KEY
```

**PowerShell on Windows**

```powershell
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'DeepSeek API key' -AsSecureString)).Password
```

With Codex installed and signed in, start both workers.

```sh
contextdock personal --open --worker codex=writer --worker deepseek=reviewer
```

In [Relay](relay.md), ask **writer** to draft a three-step rollout plan and **reviewer** to identify a missing rollback condition. Check both recipients and the included material before approving the relay. To review each answer yourself before sharing it, use separate chat turns.

Both `deepseek` and `dsh` default to `deepseek-flash` at `https://api.deepseek.com`. To run the Harness instead, install `dsh` and use `--worker dsh=reviewer`. To use another model ID, save a profile with the exact model offered by your account.

## Save a gateway profile

Replace the sample URL and model ID. Set `WORK_API_KEY` with a private prompt as above, using your gateway's own key. Run all commands on the computer.

```sh
contextdock provider set work --protocol chat --base-url https://gateway.example/v1 --model vendor/model --key-env WORK_API_KEY
contextdock provider list
contextdock provider check work
contextdock personal --open --worker api:work=analyst
```

- **Choose the API base carefully.** Include the service's version path if required. The direct worker appends `/chat/completions`, `/responses` or `/messages`. Use HTTPS, with no embedded login, query or fragment. For a local service, HTTP is allowed on `127.0.0.1`, `localhost` or `[::1]` only. For a keyless local API, omit `--key-env` and use `api`.
- **Use a dedicated variable.** Provide an uppercase variable name ending in `_KEY` or `_TOKEN`. Never put a secret in a command argument, profile name, URL or model ID. Profiles restrict `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `DEEPSEEK_API_KEY` to their respective official HTTPS origins. Use a separate key and variable for a gateway.
- **Understand the check.** `list` works offline. `configured` indicates that local settings can create an API connection. `check` sends a single authenticated `GET` to the base URL plus `/models` and looks for the exact ID. It sends no prompt or project content. Some gateways omit this endpoint. Verify protocol support and permissions with your provider before approving a small request.
- **Change or remove a profile.** Repeat `provider set` with the same name to replace it, or run `contextdock provider remove work`. Restart workers to pick up changes. Removing a profile does not revoke the key. Close the terminal or clear the variable when finished.

For an environment-only API, set `CONTEXTDOCK_API_BASE_URL`, `CONTEXTDOCK_API_MODEL`, `CONTEXTDOCK_API_KEY` and optionally `CONTEXTDOCK_API_PROTOCOL` (default `chat`). Use `contextdock personal --open --worker api`.

## Share a profile across sessions

Use `--worker ENGINE[:PROFILE][=NAME]` repeatedly. For example, `--worker api:work=writer --worker dsh:work=reviewer` uses the same chat gateway twice, once directly and once through the Harness. The direct worker requires non-streaming replies, and DeepSeek Harness requires streaming replies. The worker name defaults to the profile name when supplied, or the engine name otherwise. Use distinct names and reserve `phone` for paired devices.

| Goal | Command |
| --- | --- |
| Personal chat on a paired phone | `contextdock personal --remote --worker api:work` |
| Shared project with phone dispatch | `contextdock --project . remote --edit --worker api:work=analyst` |
| Wait for one confirmed task in an existing project session | `contextdock --project . worker api --profile work --name analyst --once` |
| Run a Responses gateway with Codex | `contextdock worker codex --profile responses-gateway` |
| Run a Messages gateway with Claude Code | `contextdock worker claude --profile messages-gateway` |

Create the corresponding profiles first. Use a lowercase name starting with a letter, up to 48 characters including digits, `_` and `-`. The names `api` and `deepseek` are reserved for the environment defaults. ContextDock stores only protocol, URL, model ID and variable name in the local `providers` directory under `--home`, `CONTEXTDOCK_HOME` or `~/.contextdock`, in that order. Use a trusted private data directory outside your checkout, for example `contextdock --home ~/.contextdock provider list`.

[Set up private HTTPS and pair the phone](remote.md) before using cellular data. Keep the computer awake and the session running. A phone with edit access can choose among online workers. Configure keys on the computer. Project handoffs and results are visible to other users of that journal. Keep private requests in your personal space.
