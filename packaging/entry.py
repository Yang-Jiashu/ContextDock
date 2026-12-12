"""Absolute imports work when PyInstaller uses this script as __main__."""

import sys
from multiprocessing import freeze_support
from pathlib import Path

from contextdock.cli import main

if __name__ == "__main__":
    freeze_support()
    if sys.argv[1:] == ["--licenses"]:
        sys.stdout.write(Path(__file__).with_name("LICENSES.txt").read_text(encoding="utf-8"))
    else:
        raise SystemExit(main(["desktop"] if len(sys.argv) == 1 else None))
