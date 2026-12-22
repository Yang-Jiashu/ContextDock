"""Local-only stdio test worker. Give the operator time to lock both screens."""

import json
import sys
import time


def main():
    request = json.loads(sys.stdin.buffer.read(65537))
    if request["protocol"] != "contextdock.worker.v1":
        raise SystemExit(1)
    # Only the bundled sample work is supported, regardless of other input.
    tasks = {
        "A": ("14 + 27", 14 + 27),
        "B": ("92 - 35", 92 - 35),
    }
    key, separator, expression = request["title"].partition(" · ")
    if not separator or key not in tasks or tasks[key][0] != expression:
        raise SystemExit(1)
    time.sleep(35)
    answer = f"{key} · {expression} = {tasks[key][1]}"
    print(json.dumps({"protocol": request["protocol"], "answer": answer}))


if __name__ == "__main__":
    main()
