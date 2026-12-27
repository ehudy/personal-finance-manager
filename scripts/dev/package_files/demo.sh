#!/bin/sh
# Starts the demo of the application, which has its own invented data. The application itself must be there.
beside=$(CDPATH='' cd -- "$(dirname -- "$0")/../../.." && pwd)
for place in /Applications "$HOME/Applications" "$beside"; do
  run="$place/Personal Finance Manager.app/Contents/Resources/app/scripts/run.sh"
  if [ -f "$run" ]; then exec sh "$run" demo; fi
done
exec osascript -e 'display alert "Personal Finance Manager was not found." message "Drag it into the folder Applications first. Then open the demo again."'
