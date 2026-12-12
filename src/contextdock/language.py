"""Keep terminal language independent of the language in which notes were recorded."""

import locale
import os


def language(choice: str | None = None) -> str:
    if choice in {"en", "zh"}:
        return choice
    current = (
        os.getenv("CONTEXTDOCK_LANG")
        or os.getenv("LC_ALL")
        or os.getenv("LC_MESSAGES")
        or os.getenv("LANG")
        or locale.getlocale()[0]
        or "en"
    )
    return "zh" if current.lower().startswith("zh") else "en"
