"""Setup, start, stop, status and update for every operating system.

Usage:  sh scripts/run.sh setup      (macOS and Linux)
        scripts\\run.cmd setup        (Windows)

Those two files only find Python and call this one. The work is done in backend/src/pfm/launcher.
"""

import sys
from pathlib import Path

if sys.version_info[:2] != (3, 14):
    sys.exit("This launcher needs Python 3.14. Start it with scripts/run.sh or scripts\\run.cmd.")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from pfm.launcher.main import main

if __name__ == "__main__":
    sys.exit(main())
