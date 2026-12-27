"""Prepares a copy of the source code for development. It can be repeated at any time.

uv run --no-project --managed-python --python 3.14 scripts/dev/bootstrap.py
"""

from tools import FRONTEND, ROOT, Application, node_env, npm, run, run_script


def main() -> int:
    print("Installing Python and the backend packages ...", flush=True)
    Application(ROOT).install_packages(development=True)
    print("Installing the interface packages ...", flush=True)
    run(npm("ci", "--no-audit"), folder=FRONTEND, env=node_env(), what="Installing the interface packages")
    run(["git", "config", "core.hooksPath", ".githooks"], folder=ROOT, what="Turning on the check before commits")
    print("Ready. DEVELOPMENT.md explains how to start and test the application.")
    return 0


if __name__ == "__main__":
    run_script(main)
