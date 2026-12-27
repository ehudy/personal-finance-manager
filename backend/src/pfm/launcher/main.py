"""The commands of the launcher."""

import argparse
import os
from collections.abc import Sequence
from pathlib import Path

from pfm.config import Environment, load_settings
from pfm.errors import Problem, explain
from pfm.launcher.application import Application
from pfm.launcher.control import refuse_during_update, start, status, stop
from pfm.launcher.install import database_command, setup, work_with_backups
from pfm.launcher.messages import say, show_problem
from pfm.launcher.update import update
from pfm.version import APP_NAME, VERSION


def _complete_path(text: str) -> Path:
    """The scripts change the current folder, so an incomplete path would lead to a surprising place."""
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise argparse.ArgumentTypeError(f"{text} is not a complete path")
    return path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="launcher", description=f"{APP_NAME} {VERSION}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--no-browser", action="store_true", help="print the address instead of opening it")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    install = commands.add_parser("setup", parents=[common], help="install or repair, then start")
    install.add_argument("--no-start", action="store_true", help="do not start the application afterwards")
    install.add_argument("--no-shortcut", action="store_true", help="do not create a shortcut")
    install.add_argument("--shortcut-folder", type=_complete_path, help="create the shortcut in this folder")
    commands.add_parser("start", parents=[common], help="start, or open it if it is already running")
    commands.add_parser("stop", parents=[common], help="stop")
    commands.add_parser("status", parents=[common], help="say whether it is running and healthy")
    backup = commands.add_parser("backup", help="make a backup in the backup folder, and check it")
    backup.add_argument("--kind", choices=["full", "portable"], default="full")
    old = commands.add_parser("restore", parents=[common], help="replace your data by a backup, after a preview")
    old.add_argument("file", type=_complete_path, nargs="?", help="without it, the newest backups are listed")
    old.add_argument("--yes", action="store_true", help="do not ask")
    new = commands.add_parser("update", parents=[common], help="update an installation made with Git")
    new.add_argument("--yes", action="store_true", help="do not ask")
    demo = commands.add_parser("demo", parents=[common], help="start with an invented household, to try everything")
    demo.add_argument("--reset", action="store_true", help="bring back the original demo data")
    demo.add_argument("--stop", action="store_true", help="stop the demo")
    return parser


def _demo(application: Application, *, reset: bool, only_stop: bool, browser: bool) -> None:
    """It has a data folder, a backup folder and a port of its own, and can run beside the real application."""
    settings = load_settings({**os.environ, "PFM_ENV": Environment.DEMO.value})
    if only_stop:
        say("The demo was stopped." if stop(settings) else "The demo was not running.")
        return
    application.require_installed()
    if reset:
        stop(settings)
        say("Creating the demo data. Please wait ...")
        database_command(settings, application, "reset-demo")
    say(f"This is the demo. Its invented data is in {settings.data}")
    start(settings, application, browser=browser)


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    browser = not getattr(options, "no_browser", True)
    try:
        if options.command == "demo":
            _demo(Application.here(), reset=options.reset, only_stop=options.stop, browser=browser)
            return 0
        settings, application = load_settings(), Application.here()
        if options.command == "setup":
            setup(
                settings, application, browser=browser, start=not options.no_start,
                shortcut=not options.no_shortcut, shortcut_folder=options.shortcut_folder,
            )  # fmt: skip
        elif options.command == "start":
            start(settings, application, browser=browser)
        elif options.command == "stop":
            say("Stopped." if stop(settings) else "It was not running.")
        elif options.command == "status":
            return status(settings)
        elif options.command == "backup":
            return work_with_backups(settings, application, "backup", "--kind", options.kind)
        elif options.command == "restore":
            refuse_during_update(settings)
            was_running = stop(settings)
            chosen = [str(options.file)] if options.file else []
            code = work_with_backups(settings, application, "restore", *chosen, *(["--yes"] if options.yes else []))
            if code == 0 or was_running:
                start(settings, application, browser=browser)
            return code
        else:
            update(settings, application, yes=options.yes, browser=browser)
    except Problem as problem:
        show_problem(problem, browser=browser)
        return 1
    except KeyboardInterrupt:
        say("\nCancelled.")
        return 130
    except Exception as error:
        # Started from the shortcut on Windows, nobody would see an ordinary error message.
        show_problem(Problem("unexpected", "Something unexpected went wrong.", explain(error)), browser=browser)
        return 1
    return 0
