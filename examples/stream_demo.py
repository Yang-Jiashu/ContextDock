"""Try insights on three disposable records. This demonstration uses no model or account."""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import assistant, cli, stream


def seed(root, app):
    now = datetime.now(UTC)
    for n, text in enumerate(
        (
            "我想周五发布澄海版本，担心锁屏推送验收延误。",
            "旧标准：允许模拟推送。",
            "新标准：必须真机验收，禁止模拟推送。",
        )
    ):
        source = root / f"record-{n}.jsonl"
        source.write_text(
            json.dumps(
                {
                    "title": "澄海发布",
                    "text": text,
                    "topic": "澄海",
                    "at": (now - timedelta(days=3 - n)).isoformat(),
                    "key": str(n),
                }
            ),
            encoding="utf-8",
        )
        stream.connect(app, "jsonl", source, stream.connect(app, "jsonl", source)["digest"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serve", action="store_true", help="Open the loopback-only personal app")
    args = p.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "home"
        with closing(assistant.workspace(None, home)) as app:
            seed(root, app)
            card = stream.insights(app)[0]
            if card["kind"] != "conflict":
                raise ValueError("Missing evidence")
            print(card["headline"], card["reason"], card["suggestion"], sep="\n")
        if args.serve:
            return cli.main(
                ["--home", str(home), "--lang", "zh", "personal", "--open", "--hours", "1"]
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
