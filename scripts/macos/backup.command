#!/bin/sh
# Makes a backup in the backup folder and checks it. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" backup "$@"
