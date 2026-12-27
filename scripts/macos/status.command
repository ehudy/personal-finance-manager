#!/bin/sh
# Shows whether the application is running and healthy. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" status "$@"
