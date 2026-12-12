#!/bin/sh
folder=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || exit 1
if ! python3 -I -X utf8 "$folder/launch.py"; then
    printf '%s\n' 'Check Python 3.11+, venv and README.md. Press Enter to close.'
    read -r answer
    exit 1
fi
