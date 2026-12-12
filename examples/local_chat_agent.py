"""Text-only ContextDock adapter for a trusted local Chat Completions server.

Edit these two settings in your own copy. Use a local model without cloud
fallback. There is no network activity until the program receives a reviewed job.
"""

import json
import sys
from http.client import HTTPConnection, HTTPException

PORT = 1234
MODEL = ""  # Empty requires exactly one model in GET /v1/models.

PROTOCOL = "contextdock.worker.v1"
MAX_REPLY_BYTES = 1024 * 1024


def _exchange(path, body=None):
    # HTTPConnection talks directly to this loopback address. No redirect
    # handling, proxy lookup, discovery outside this machine or API keys.
    if type(PORT) is not int or not 1 <= PORT <= 65535:
        raise ValueError("Invalid port")
    client = HTTPConnection("127.0.0.1", PORT, timeout=10 if body is None else 240)
    try:
        if body is None:
            client.request("GET", path)
        else:
            client.request(
                "POST",
                path,
                json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
        with client.getresponse() as reply:
            if reply.status != 200:
                raise ValueError("Local server rejected the request")
            data = reply.read(MAX_REPLY_BYTES + 1)
            if len(data) > MAX_REPLY_BYTES:
                raise ValueError("Local response is too large")
            return json.loads(data.decode("utf-8"))
    finally:
        client.close()


def _model():
    selected = MODEL
    if selected == "":
        models = _exchange("/v1/models")["data"]
        if not isinstance(models, list) or len(models) != 1:
            raise ValueError("Set MODEL to an exact local model ID")
        selected = models[0]["id"]
    if (
        not isinstance(selected, str)
        or not selected.strip()
        or not selected.isprintable()
        or len(selected) > 256
    ):
        raise ValueError("Invalid local model ID")
    return selected


def answer(request):
    if not isinstance(request, dict) or request.get("protocol") != PROTOCOL:
        raise ValueError("Wrong protocol")
    instructions = request["instructions"]
    context = {field: request[field] for field in ("title", "handoff", "files")}
    if "local_tools" in request:
        context["local_tools"] = request["local_tools"]
    result = _exchange(
        "/v1/chat/completions",
        {
            "model": _model(),
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
            "stream": False,
            "max_tokens": 1200,
        },
    )
    choice = result["choices"][0]
    message = choice["message"]
    content = message["content"]
    if (
        choice["finish_reason"] != "stop"
        or message["role"] != "assistant"
        or message.get("tool_calls")
        or message.get("function_call")
        or not isinstance(content, str)
        or not content.strip()
    ):
        raise ValueError("Incomplete text answer")
    return {"protocol": PROTOCOL, "answer": content}


def main():
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError("Invalid request size")
        reply = answer(json.loads(raw.decode("utf-8")))
        line = (json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8")
        if len(line) > 65536:
            raise ValueError("Response too large")
    except (
        OSError,
        HTTPException,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        # Never echo a prompt, response, or server diagnostic to the caller.
        raise SystemExit("Check the local server, PORT, MODEL and text response.") from None
    sys.stdout.buffer.write(line)


if __name__ == "__main__":
    main()
