#!/bin/sh
# Installs or repairs the application, then starts it. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" setup "$@"
