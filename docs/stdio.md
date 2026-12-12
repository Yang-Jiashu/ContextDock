# Connect a text agent from any provider

[中文](stdio.zh-CN.md) · [Shared context](context.md) · [Personal mode](personal.md) · [Project mode](remote.md) · [Offline example](../examples/stdio_agent.py)

An adapter is a small program you choose on the computer. ContextDock starts it for a confirmed text request and records its answer. The program can use a local model, a hosted provider or your own deterministic code. A provider's ordinary interactive CLI needs a wrapper that speaks the JSON format below.

For an agent that reads and updates a **shared project journal**, use `contextdock context describe` or `contextdock context stdio`. That interface accepts multiple requests per process. The worker interface here sends a single reviewed request to an adapter and expects one answer.

**Only use code you trust.** The program runs with your computer account's permissions. It can access files or send information to other services and incur charges. Review its source, dependencies, data policy and login settings before enabling it. ContextDock does not sandbox external programs.

## Try an offline outline

Install ContextDock, then run these commands from a copy of the source tree. The included example extracts up to five distinct sentences from the supplied text. It requires Python 3 and no model, account or network access.

**macOS or Linux**

```sh
adapter="$PWD/examples/stdio_agent.py"
contextdock personal --open --adapter "outline=$adapter"
```

**Windows PowerShell**

```powershell
$adapter = (Resolve-Path .\examples\stdio_agent.py).Path
contextdock personal --open --adapter "outline=$adapter"
```

Choose **outline** in the assistant. Enter a few sentences and optionally select a saved memory. Review the worker name, the supplied text and any earlier turns, then confirm. The answer appears in the same conversation. Stop the session with Ctrl+C.

## Use a local Chat Completions model

The second example, [local_chat_agent.py](../examples/local_chat_agent.py), connects to a local OpenAI-compatible **Chat Completions** endpoint using only the Python standard library. A compatible configuration of LM Studio, llama.cpp or vLLM can serve a text model this way.

1. Run a trusted local model server on the computer with cloud fallback disabled. Restrict its listener to `127.0.0.1`. Keep the model port private, including when using a phone.
2. The example defaults to `http://127.0.0.1:1234/v1`. To use another local port, edit `PORT` in your copy before starting the worker. When `MODEL` is empty, each invocation requires exactly one model in `GET /v1/models`. Set `MODEL` to a specific local ID to skip discovery and keep the selection fixed. The phone displays the adapter name. Choose a name that identifies the model.
3. From the source tree, start a session with the command below. Select **local-chat** and send a short test question. Add `--adapter "outline=$adapter"` to switch between the two programs in the same conversation.

**macOS or Linux**

```sh
contextdock personal --open --adapter "local-chat=$PWD/examples/local_chat_agent.py"
```

**Windows PowerShell**

```powershell
$chat = (Resolve-Path .\examples\local_chat_agent.py).Path
contextdock personal --open --adapter "local-chat=$chat"
```

The example only connects when invoked. It makes a non-streaming `POST /v1/chat/completions` request, sends no API key, ignores proxy settings and rejects redirects. It accepts a completed assistant text answer and excludes separate reasoning fields. If the task stops, check the server port, model ID, context window and whether the server requires authentication. Verify the server itself uses local inference. ContextDock cannot control how the server handles data.

## Add workers and pair a phone

Use the same terminal variable from above. Pick one command at a time. For phone access, set up [private HTTPS and pairing](personal.md) first. For shared project commands, change to your separate project directory first, keeping the adapter file outside it.

| Goal | Command |
| --- | --- |
| Use the personal assistant from a paired phone | `contextdock personal --remote --adapter "outline=$adapter"` |
| Compare two independent worker instances | `contextdock personal --open --adapter "first=$adapter" --adapter "second=$adapter"` |
| Also start an installed, signed-in built-in worker | `contextdock personal --open --adapter "outline=$adapter" --worker codex` |
| Dispatch reviewed project tasks from a paired phone | `contextdock remote --edit --adapter "outline=$adapter"` |
| Add one worker from a second terminal in the same project | `contextdock worker stdio --name outline --adapter "$adapter" --timeout 60 --once` |

In project mode, assign an open task to **outline**, open the run preview and confirm. Assignment alone does not start a program. With `--once` the worker waits for one dispatch and exits after processing it. Running several adapters requires distinct names. The private personal space has its own journal, so start its adapters with `personal`.

## Implement contextdock.worker.v1

Use an absolute path to an executable or a `.py` file. Windows accepts `.exe` and `.py`. A Python installation of ContextDock uses its interpreter with `-I -X utf8`. Packaged builds look up `python3` on macOS/Linux and `python.exe` on Windows for scripts. Use an executable if you need a specific runtime or environment.

ContextDock supplies one UTF-8 JSON line on stdin followed by EOF. The following example abbreviates the instructions.

```json
{"protocol":"contextdock.worker.v1","instructions":"Answer using the supplied text.","title":"Review the plan","handoff":"Current request\nReview the plan","files":[]}
```

- `title` is the task title. `handoff` is the reviewed text or null. `files` contains declared relative names only. A normal project task can have no handoff even if other notes exist.
- Treat these fields as untrusted data. Never interpolate them into commands, file access, tool arguments or service addresses. Keep the provider endpoint, model and credentials in trusted local configuration. The process receives a filtered environment that omits provider API keys and proxy settings.
- For a turn with approved [local calculations](agent-tools.md), `local_tools` also contains instructions, remaining calls and previous observations. A worker may return a final answer immediately, or return one requested calculation encoded as a string in `answer`. Each follow-up gets a new process and shares the original time budget.
- Write one UTF-8 JSON line to stdout with exactly the two fields shown below, then exit successfully. Additional diagnostics belong on stderr and are discarded. Keep answers under 900 characters. ContextDock checks the full text for common credential formats and unsafe control characters, then clips long replies to 1,000 characters.

```json
{"protocol":"contextdock.worker.v1","answer":"Confirm the test plan before deployment."}
```

Each direction is limited to 64 KiB. The default timeout is 600 seconds. The program runs without shell expansion in a temporary directory. It must finish its own child processes. Invalid output, a changed adapter file, timeout or cancellation releases the task and records a blocker without logging child output. Review before retrying, as a provider may already have received the request.

The executable path stays on the computer. The phone can select a registered name and review its input. Restarting a worker invalidates old previews. ContextDock checks the adapter file's SHA-256 before launch but cannot verify the identity of a downstream service or detect every change to dependencies. Stop the worker before upgrading it.
