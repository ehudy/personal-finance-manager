#!/bin/sh
# Builds the latest development version and starts its demo. Double-click this file, or run it in Terminal.
cd -- "$(dirname -- "$0")/../.." || exit 1
exec backend/.venv/bin/python -X utf8 scripts/dev/dev.py --demo "$@"
