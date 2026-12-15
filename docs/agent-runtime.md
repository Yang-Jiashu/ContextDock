# Give the next agent the linked handoff

[简体中文](agent-runtime.zh-CN.md) · [Remote dispatch](remote.md) · [Harnesses and API settings](providers.md)

When the reviewer needs the developer’s exact decision, create the handoff and its follow-up task together.

```sh
contextdock --agent developer handoff "Retry a failed payment at most twice." --task "Propose boundary tests" --to reviewer
```

From the same project on a computer with [private HTTPS](remote.md), run `contextdock remote --edit --worker codex=reviewer`. On your phone, choose **Dispatch**, check the recipient, title, declared paths and original handoff, then confirm. Reassignment only changes the recipient. A separate note never attaches itself to an existing task.

- An associated handoff from CLI, MCP, Context or phone is visible in the preview. Codex, Claude Code, DeepSeek Harness, direct API workers, Ollama and external adapters receive the linked text. Workers treat it and file names as untrusted reference material. Built-in workers operate on text. Project files, unrelated notes and unselected personal memories stay out of the automatic request.
- Upgrade the remote service and workers together. Restart them and refresh the browser. Older pages cannot approve agent-authored handoffs. When building your own remote client, return any `handoff_digest` and `model_id` supplied by `/api/preview` to `/api/dispatch` after review. Preview again when switching devices, recipients or gateways.

## Use a designated Codex gateway

The default Codex worker keeps its isolated configuration. For a service with **streaming OpenAI Responses API and bearer-key support**, configure the following variables on the worker computer. Chat Completions-only endpoints and services requiring custom authentication scripts are unsupported.

| Environment variable | Value |
| --- | --- |
| `CONTEXTDOCK_CODEX_BASE_URL` | API base such as `https://gateway.example/v1`. Codex appends `/responses`. Keep credentials out of the URL. Queries and fragments are rejected. Plain HTTP requires loopback |
| `CONTEXTDOCK_CODEX_MODEL` | Model name supported by the gateway |
| `CONTEXTDOCK_CODEX_API_KEY` | Dedicated gateway key. Use a secret manager or hidden input in a separate terminal. Keep credentials out of the repository, arguments and shell history |

Start the worker in a separate Bash terminal with the remote service running. Replace the gateway and model first. Choose a worker name that is free.

```bash
(
  export CONTEXTDOCK_CODEX_BASE_URL=https://gateway.example/v1
  export CONTEXTDOCK_CODEX_MODEL=my-model
  read -rs -p "Gateway key: " CONTEXTDOCK_CODEX_API_KEY
  echo
  export CONTEXTDOCK_CODEX_API_KEY
  contextdock worker codex --name reviewer
)
```

All three settings are required together. You can also supply them to `remote --worker` or `personal --worker`, where they apply to Codex workers without an explicit profile or session connection. Each invocation uses a temporary `CODEX_HOME` with a minimal configuration referencing the key by variable name. Codex keeps the read-only sandbox with shell, MCP, plugins and hooks disabled. A paired device cannot override this destination.

Check the gateway host and model before confirming. The gateway receives approved text and may bill usage. The key is in the worker process environment. Use a trusted computer. Restart workers and preview again after changing settings. Remove all three variables to return to defaults.
