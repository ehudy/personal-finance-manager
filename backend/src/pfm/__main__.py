"""Commands of the installed application. Users call the launcher, which calls these.

The launcher of one version may call the commands of the next one during an update, so their names
and options must stay the same.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from pfm.backup import commands as backup_commands
from pfm.backup.safety import make_safety_copy
from pfm.backup.service import reset_demo
from pfm.config import load_settings
from pfm.db.migrate import prepare_database
from pfm.errors import Problem
from pfm.logs import start_logging
from pfm.server import serve
from pfm.system import FolderLock
from pfm.version import VERSION

log = logging.getLogger("pfm.database")


def _with_lock(action: str) -> dict[str, str | None]:
    settings = load_settings()
    settings.create_folders()
    lock = FolderLock(settings.instance_lock)
    if not lock.acquire(wait=2):
        raise Problem("already_running", "The application is running.", "Stop it first.")
    try:
        start_logging(settings.logs)  # only now, because a running server writes to the same file
        if action == "prepare":
            prepared = prepare_database(settings)
            return {"created": str(prepared.created), "migrated_from": prepared.migrated_from}
        if action == "reset-demo":
            reset_demo(settings)
            return {"created": str(True)}
        if not settings.database.exists():
            return {"copy": None}
        return {"copy": str(make_safety_copy(settings.database, settings.safety, "update"))}
    except Exception as error:
        log.exception("database %s failed: %s", action, getattr(error, "code", "unexpected"))
        raise
    finally:
        lock.release()


def main() -> int:
    parser = argparse.ArgumentParser(prog="pfm", description="Personal Finance Manager")
    parser.add_argument("--version", action="version", version=VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve", help="run the server in this process")
    server.add_argument("--instance", default="manual-start")
    server.add_argument("--report", type=Path)
    database = commands.add_parser("database", help="work on the database while the application is stopped")
    database.add_argument("action", choices=["prepare", "safety-copy", "reset-demo"])
    backup = commands.add_parser("backup", help="make a backup and check it")
    backup.add_argument("--kind", choices=["full", "portable"], default="full")
    restore = commands.add_parser("restore", help="replace the data by a backup while the application is stopped")
    restore.add_argument("file", type=Path, nargs="?")
    restore.add_argument("--yes", action="store_true", help="do not ask")
    options = parser.parse_args()

    if options.command == "serve":
        return serve(options.instance, options.report)
    if options.command in {"backup", "restore"}:
        try:
            if options.command == "backup":
                backup_commands.back_up(load_settings(), options.kind)
            else:
                backup_commands.restore(load_settings(), options.file, yes=options.yes)
        except Problem as problem:
            print(f"\n{problem.title}\n{problem.advice}".rstrip(), file=sys.stderr)
            return 1
        return 0
    try:
        print(json.dumps(_with_lock(options.action)))
    except Problem as problem:
        print(json.dumps({"problem": problem.as_dict()}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
