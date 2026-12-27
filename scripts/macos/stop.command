#!/bin/sh
# Stops the application. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" stop "$@"
