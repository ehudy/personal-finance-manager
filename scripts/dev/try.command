#!/bin/sh
# Builds and starts the latest development version, with its own data. Double-click this file, or run it in Terminal.
cd -- "$(dirname -- "$0")/../.." || exit 1
exec backend/.venv/bin/python -X utf8 scripts/dev/dev.py --finished "$@"
