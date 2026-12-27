#!/bin/sh
# Starts a demo with an invented household. It has its own data and never touches yours. Double-click this file.
exec sh "$(dirname -- "$0")/../run.sh" demo "$@"
