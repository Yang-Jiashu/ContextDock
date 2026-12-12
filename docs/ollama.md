# Use a local Ollama model

[中文说明](ollama.zh-CN.md) · [Personal mode](personal.md) · [Project mode](remote.md)

You can ask a model running on your own Windows, macOS or Linux computer for a text reply, including from a paired phone. The computer needs to be awake with both Ollama and ContextDock running. You can try local chat without a cloud AI account.

## Start a conversation

1. Install and start [Ollama](https://ollama.com/download) on the computer. Choose an already installed local chat model with `ollama list`. If you have none, install a suitable model in Ollama first. ContextDock never downloads models.
2. In the same terminal where you will run ContextDock, set the model name. Replace `gemma3:4b` with its exact name from the list. Use a current Ollama version that supports the `:local` source suffix. ContextDock appends this suffix for you.
3. Start personal mode. Choose `ollama`, ask a short question, check the model name and text in the preview and confirm once. The result appears in the conversation.

**Windows PowerShell**

```powershell
$env:CONTEXTDOCK_OLLAMA_MODEL = "gemma3:4b"
contextdock personal --open --worker ollama
```

**macOS or Linux**

```sh
export CONTEXTDOCK_OLLAMA_MODEL='gemma3:4b'
contextdock personal --open --worker ollama
```

## From your phone

Stop the local session with Ctrl+C and use one command below in the same terminal. Follow the [phone pairing and notification steps](personal.md#pair-a-phone-and-enable-alerts). Only the computer needs Ollama. Keep port 11434 private.

| Goal | Command |
| --- | --- |
| Personal chat over a private HTTPS connection | `contextdock personal --remote --worker ollama` |
| Switch between local chat and a signed-in Codex CLI | `contextdock personal --remote --worker ollama=local --worker codex` |
| Review and dispatch project tasks from your phone | `contextdock remote --edit --worker ollama=writer` |
| Add one worker to an existing project session, from the same project in another terminal with the variable set | `contextdock worker ollama --name writer` |

For a project task, assign it to `writer`, open the run preview and confirm dispatch. Assignment alone leaves the task waiting. To change the model, stop the worker, change the environment variable and restart. Review the new preview. Each process uses a single Ollama model.

## What stays local

- ContextDock contacts only `http://127.0.0.1:11434` for this worker. It ignores `OLLAMA_HOST` and proxy variables, refuses redirects and cloud aliases, and never falls back to another provider. Use a trusted local Ollama service. For additional protection, disable cloud features in Ollama itself.
- At startup and before each reply, ContextDock checks the installed model in `/api/tags` and its text capability via `/api/show`. It checks the model digest against the worker's startup value before sending the reviewed text to `/api/chat`. Avoid replacing files or tags while a job is running.
- The worker gets text only, including any file names you see in the task. ContextDock supplies no tools or file contents. Separate reasoning fields are discarded. The journal still records confirmed handoffs, tasks and results. Anyone with access to that space can read them. If you switch to a cloud worker, check the preview for prior exchanges and selected memories before sharing.
- Phone access and system notifications use the usual private connection and push services. These require connectivity even when inference is local.

## If you get no reply

Run `ollama list` on the computer and check the exact name, local availability and free memory. For a service error, make sure Ollama is running at the default loopback address. For a model error, check for updates, choose a local chat model and restart the worker. Embedding-only models and cloud tags are rejected. A changed model, a timeout or an unsafe answer releases the task and records a blocker. Review the task before retrying.
