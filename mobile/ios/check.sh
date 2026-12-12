#!/bin/sh
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"${PYTHON:-python3}" Tests/artwork.py
swiftc -frontend -parse Core/*.swift App/*.swift
swiftc -swift-version 5 -parse-as-library -typecheck Core/*.swift
swiftc -swift-version 5 -parse-as-library -D CONTRACT_TEST Core/*.swift Tests/Contract.swift -o "$work/Contract"
"${PYTHON:-python3}" Tests/bridge.py "$work/Contract"
