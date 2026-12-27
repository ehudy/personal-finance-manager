#!/bin/sh
# Replaces your data by a backup, after a preview and a question. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" restore "$@"
