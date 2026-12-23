"""Compatibility entry point for the installed 'contextdock collect' command."""

from contextdock.collector import main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
