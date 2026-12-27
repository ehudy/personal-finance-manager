"""The setup: everything between unpacking the application and using it. It can be repeated at any time."""

import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from pfm.config import Settings
from pfm.errors import Problem, problem_from
from pfm.launcher.application import Application
from pfm.launcher.control import is_older, launch, open_in_browser, stop
from pfm.launcher.messages import say
from pfm.system import FolderLock, ask_in_terminal, create_shortcut
from pfm.version import APP_NAME, VERSION


def database_command(settings: Settings, application: Application, action: str) -> dict[str, str | None]:
    """Ask the installed application to work on the database, in a process of its own."""
    result = subprocess.run(
        application.command("database", action), cwd=application.root, env=settings.for_programs(),
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    try:
        answer = json.loads(result.stdout.strip().splitlines()[-1])
    except ValueError, IndexError:
        lines = result.stderr.strip().splitlines()[-3:]
        raise Problem("database_step_failed", "The database could not be prepared.", "\n".join(lines)) from None
    if "problem" in answer:
        raise problem_from(answer["problem"])
    return dict(answer)


def work_with_backups(settings: Settings, application: Application, *arguments: str) -> int:
    """The installed application asks and answers in this terminal by itself."""
    application.require_installed()
    return subprocess.run(
        application.command(*arguments), cwd=application.root, env=settings.for_programs()
    ).returncode  # fmt: skip


def _last_use(database: Path) -> tuple[str, str] | None:
    """The structure of the database, and the version of the application that used it last."""
    if not database.exists():
        return None
    try:
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
            row = connection.execute("SELECT version_num, last_app_version FROM alembic_version, database_info")
            revision, version = row.fetchone()
            return str(revision), str(version)
    except sqlite3.Error, TypeError:
        return None  # what is wrong with it is explained later, when the database is prepared


def _is_wanted(settings: Settings, application: Application) -> bool:
    """Notice an older version that was opened by mistake, before anything is stopped or changed."""
    last = _last_use(settings.database)
    if last is None:
        return True
    revision, version = last
    if revision not in application.known_revisions():
        raise Problem(
            "newer_database",
            f"This is version {VERSION}, and your data already belongs to the newer version {version}.",
            "Nothing was changed. Go on with the newer version, or get it again if you have deleted it.",
        )
    if is_older(VERSION, version):
        say(f"Your data was last used with the newer version {version}.")
        answer = ask_in_terminal(f"Install the older version {VERSION} anyway? [y/N] ")
        return answer is None or answer.casefold() in {"y", "yes"}
    return True


def setup(
    settings: Settings,
    application: Application,
    *,
    browser: bool = True,
    start: bool = True,
    shortcut: bool = True,
    shortcut_folder: Path | None = None,
) -> None:
    say(f"{APP_NAME} {VERSION}")
    settings.create_folders()
    lock = FolderLock(settings.update_lock)
    if not lock.acquire():
        raise Problem("update_running", "Another setup or update is running.", "Wait until it has finished.")
    try:
        if not _is_wanted(settings, application):
            say("Nothing was changed.")
            return
        if stop(settings):
            say("Stopped the running application.")
        if application.is_package:
            say("Checking the files of the application ...")
        else:
            say("Installing Python and the packages. The first time takes a minute ...")
        application.install_packages()
        if not application.interface.exists():
            say("Building the interface ...")
            application.build_interface()
        if not settings.config_file.exists():
            shutil.copyfile(application.root / "config.example.toml", settings.config_file)
        result = database_command(settings, application, "prepare")
        created = result.get("created") == "True"
        say(f"{'Created an empty' if created else 'Found your'} database in {settings.data}")
        if shortcut:
            try:
                place = create_shortcut(
                    APP_NAME, application.start_command(), start_in=application.root, folder=shortcut_folder
                )
                say(f"Created the shortcut {place}")
            except (OSError, subprocess.SubprocessError) as error:
                # Without a shortcut the application still works, so the setup goes on.
                say(f"The shortcut could not be created: {error}")
        if start:
            say("Starting ...")
            open_in_browser(launch(settings, application), browser=browser)
        say("The setup is complete.")
    finally:
        lock.release()
