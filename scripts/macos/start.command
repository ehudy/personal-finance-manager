#!/bin/sh
# Starts the application, or opens it if it is already running. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" start "$@"
