# Use DeepSeek Harness for a handoff

[简体中文](deepseek-harness.zh-CN.md) · [Worker guide](agent-runtime.md) · [Private phone access](remote.md)

Choose **DeepSeek Harness** (`dsh`) to run the official CLI on the computer hosting your project. Choose **DeepSeek API** (`deepseek`) for a direct API request without installing a CLI. Both can use your DeepSeek API key. The provider may charge for model calls.

## Start the official CLI

Install the [official runtime](https://github.com/deepseek-ai/deepseek-harness) outside the project. The npm version tested here requires Node.js 24.22.3 or later in the 24.x line, or 26.13.1 or later.

```sh
npm install -g @deepseek-ai/dsh@0.3.0-rc.2
dsh --version
```

In ContextDock Desktop, choose **DeepSeek Harness** and set the API key on the computer. For the terminal, supply `DEEPSEEK_API_KEY` to the worker process through your secret manager. The defaults are `https://api.deepseek.com` and [`deepseek-flash`](https://api-docs.deepseek.com/quick_start/pricing). Saved DSH Web credentials and extensions stay outside this worker.

In the project directory, create a linked handoff and open the same shared journal with `--project .`. Omit that flag to use your separate personal space.

```sh
contextdock --agent developer handoff "Retry failed payments at most twice." --task "List three boundary tests" --to reviewer
contextdock --project . personal --worker dsh=reviewer
```

For a paired phone, use `contextdock remote --edit --worker dsh=reviewer` after [setting up private HTTPS](remote.md). Review the recipient, model, destination and handoff before dispatch. If the session is already running, add the worker from another terminal in the same project with `contextdock worker dsh --name reviewer`.

## Use another model or gateway

Select a trusted **streaming Chat Completions** service that accepts a bearer key, `max_tokens`, text content parts and server-sent events. Set `WORK_API_KEY` through your secret manager. Replace the sample host and model.

```sh
contextdock provider set work --protocol chat --base-url https://gateway.example/v1 --model my-model --key-env WORK_API_KEY
contextdock worker dsh --profile work --name reviewer
```

The same profile works with `contextdock --project . personal --worker dsh:work=reviewer`. DSH appends `/chat/completions` to the base URL. Plain HTTP is allowed only on loopback. DSH requires a key even for loopback. For keyless local models, use the direct API worker or Ollama. After changing a profile, restart the worker and check the new preview.

## What runs

- ContextDock starts the official [headless runner](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/bundle/headless) with a temporary `DSH_HOME` and a dedicated, minimal profile. It loads the agent loop, an empty tool registry and DSH's [Chat Completions adapter](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/llm/llm-pi-ai). No shell, file tools, MCP clients, user hooks, telemetry or session uploads are enabled. Use a trusted runtime and gateway. The CLI runs with your computer account's permissions.
- The request reaches the CLI on standard input. The API key is passed in the child process environment. Only the completed session's final text can become the answer. Reasoning and partial events stay out of the journal. Temporary session files are removed when the worker finishes normally.
- If the worker fails, check `dsh --version`, the key in the launching process, the model ID and streaming support. A successful `provider check` only verifies model listing. A provider that sends tool calls or an incomplete final event cannot produce an accepted result.

Developers can point `CONTEXTDOCK_TEST_DSH` at a trusted absolute path to `dsh` and run `pytest -q tests/test_deepseek_harness.py`. The optional integration test sends a synthetic handoff to a loopback server using a dummy key.
