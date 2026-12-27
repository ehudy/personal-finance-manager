#!/bin/sh
# Updates an installation made with Git. Double-click this file, or run it in Terminal.
exec sh "$(dirname -- "$0")/../run.sh" update "$@"
