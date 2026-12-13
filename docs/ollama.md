# Use a local Ollama model

[中文说明](ollama.zh-CN.md) · [Personal mode](personal.md) · [Project mode](remote.md)

You can ask a model running on your own Windows, macOS or Linux computer for a text reply, including from a paired phone. The computer needs to be awake with both Ollama and ContextDock running. You can try local chat without a cloud AI account.

## Choose a model in the desktop app

1. Install and start [Ollama](https://ollama.com/download) on your computer. Use a current version that supports the `:local` source suffix. Install a local chat model in Ollama if you have none. ContextDock never downloads models.
2. Open the desktop app or run `contextdock desktop`. Select **Local only**, open **Choose models** and check **Ollama**. Choose an installed model under **Local model** or enter the exact name from `ollama list`, such as `gemma3:4b`. ContextDock adds `:local` for you.
3. Click **Start and open assistant**. In the conversation, choose `ollama`, ask a short question and check the model name and text before confirming.

**Refresh** reads the local model list with `GET /api/tags`. It sends no prompt. The app checks chat support again when you start the worker. If you have set `CONTEXTDOCK_OLLAMA_MODEL`, you can replace that selection for this session without changing the environment. Stop the session before choosing a different model.

## Start from a terminal

Set the model in the terminal where you run ContextDock. Replace `gemma3:4b` with the exact installed name.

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

Only the computer needs Ollama. Keep port 11434 private. Follow the [phone pairing steps](personal.md#pair-a-phone-and-enable-alerts) for your chosen mode.

- **To check progress and receive alerts**, use **View on phone** in the [desktop window](desktop.md). If you started the local worker in a terminal, leave it running and open another terminal for `contextdock personal --remote --read-only`. For an [encrypted space](vault.md), select it before starting the desktop session or add `--vault` to both terminal commands for the same existing vault.
- **To send requests from your phone**, stop the local session when your tasks finish. Choose **Full access** and **Start phone access**. All paired devices can edit the entire space.

For full access from a terminal, stop the local session with Ctrl+C and choose a command below.

| Goal | Command |
| --- | --- |
| Personal chat over a private HTTPS connection | `contextdock personal --remote --worker ollama` |
| Switch between local chat and a signed-in Codex CLI | `contextdock personal --remote --worker ollama=local --worker codex` |
| Review and dispatch project tasks from your phone | `contextdock remote --edit --worker ollama=writer` |
| Add one worker to an existing project session, from the same project in another terminal with the variable set | `contextdock worker ollama --name writer` |

For a project task, assign it to `writer`, open the run preview and confirm dispatch. Assignment alone leaves the task waiting. To change the model, stop the worker, change the environment variable and restart. Review the new preview. Each process uses a single Ollama model.

## Review a local answer with a second agent

With two workers online, open [Relay](relay.md) in Today. Choose the local worker first. If you choose a cloud reviewer, your original question and the upcoming local answer will go to that provider after you approve the relay. To inspect the answer before sharing, send the first question normally and review the next message manually.

## What stays local

- ContextDock contacts only `http://127.0.0.1:11434` for this worker. It ignores `OLLAMA_HOST` and proxy variables, refuses redirects and cloud aliases, and never falls back to another provider. Use a trusted local Ollama service. For additional protection, disable cloud features in Ollama itself.
- At startup and before each reply, ContextDock checks the installed model in `/api/tags` and its text capability via `/api/show`. It checks the model digest against the worker's startup value before sending the reviewed text to `/api/chat`. Avoid replacing files or tags while a job is running.
- The worker gets text only, including any file names you see in the task. The preview may include approved excerpts. [Local calculations](agent-tools.md) require permission for each personal request. Separate reasoning fields are discarded. The journal still records confirmed handoffs, tasks and results. Devices with full access can read the journal. Read-only phones can still see details quoted in recent chats. If you switch to a cloud worker, check the preview for prior exchanges and selected memories before sharing.
- Phone access and system notifications use the usual private connection and push services. These require connectivity even when inference is local.

## If you get no reply

Run `ollama list` on the computer and check the exact name, local availability and free memory. For a service error, make sure Ollama is running at the default loopback address. For a model error, check for updates, choose a local chat model and restart the worker. Embedding-only models and cloud tags are rejected. A changed model, a timeout or an unsafe answer releases the task and records a blocker. Review the task before retrying.
