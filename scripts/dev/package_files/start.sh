#!/bin/sh
# Starts the application, or opens it if it is already running. This is what a double-click on a Mac runs.
exec sh "$(dirname -- "$0")/../Resources/app/scripts/run.sh" start
