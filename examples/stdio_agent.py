"""Offline outline adapter. Replace outline() with a trusted provider to use an LLM."""

import json
import re
import sys

PROTOCOL = "contextdock.worker.v1"


def outline(request: dict) -> str:
    """Extract up to five distinct sentences from the supplied text only."""
    text = request["handoff"] or request["title"]
    headings = {
        "Current request",
        "Selected memories",
        "Recent conversation",
        "当前请求",
        "选中记忆",
        "近期对话",
    }
    pieces = re.split(r"\n+|(?<=[。！？])|(?<=[.!?])\s+", text)
    lines = []
    for piece in pieces:
        line = piece.strip().removeprefix("- ").strip()
        if not line or line in headings or line in lines:
            continue
        lines.append(line)
        if len(lines) == 5:
            break
    if not lines:
        lines = [request["title"]]
    return "\n".join("• " + (line if len(line) <= 150 else line[:149] + "…") for line in lines)


def main():
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise SystemExit(1)
    request = json.loads(raw.decode("utf-8"))
    if request["protocol"] != PROTOCOL:
        raise SystemExit(1)
    reply = {"protocol": PROTOCOL, "answer": outline(request)}
    sys.stdout.buffer.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
