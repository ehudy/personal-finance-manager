#!/bin/sh
# Finds Python and calls scripts/launcher.py, which does the work. For macOS and Linux.
# Usage: sh scripts/run.sh setup    (or start, stop, status, update, backup, restore)

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
python="$root/backend/.venv/bin/python"

# A standalone package brings its own Python, for everything.
packaged="$root/python/bin/python3"
if [ -x "$packaged" ]; then exec "$packaged" -I -X utf8 "$root/scripts/launcher.py" "$@"; fi

# Setup and update replace the application's packages, so they run with a Python outside of them.
case "${1:-}" in
  setup | update) ;;
  *) if [ -x "$python" ]; then exec "$python" -I -X utf8 "$root/scripts/launcher.py" "$@"; fi ;;
esac

PATH="$PATH:$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin"
if ! command -v uv >/dev/null 2>&1; then
  echo "The setup needs uv. The file docs/INSTALLATION.md, section 1, explains how to install it." >&2
  exit 1
fi
cd -- "$root" || exit 1
# "exec" matters: an update may replace this file while it runs.
exec uv run --no-project --managed-python --python 3.14 -- python -I -X utf8 scripts/launcher.py "$@"
