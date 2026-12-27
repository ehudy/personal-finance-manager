"""Updating an installation made with Git. If anything fails, the previous version returns."""

import re
import shutil
import sqlite3
from contextlib import closing, suppress
from pathlib import Path

from pfm.config import Settings
from pfm.errors import Problem, explain
from pfm.launcher.application import Application, run
from pfm.launcher.control import launch, open_in_browser, stop
from pfm.launcher.install import database_command
from pfm.launcher.messages import say
from pfm.launcher.running import RunningServer
from pfm.system import (
    FolderLock,
    ask_in_terminal,
    find_program,
    flush_file,
    one_interruption,
    remove_folder,
    replace_file,
)


class Repository:
    def __init__(self, application: Application) -> None:
        self.root = application.root
        if application.is_package:
            raise Problem(
                "standalone_package",
                "This is a standalone package.",
                "Get the package of the new version, and put it in the place of this one. Your data is kept.",
            )
        git = find_program("git")
        if not (self.root / ".git").exists():
            raise Problem(
                "not_a_git_installation",
                "This installation was made from an archive.",
                "Download the new version, unpack it next to this folder, and run its setup. Your data is kept.",
            )
        if git is None:
            raise Problem("git_missing", "Git is needed for updating.", "Install Git, then try again.")
        self._git = str(git)

    def git(self, *arguments: str, what: str = "Reading the version") -> str:
        return run([self._git, *arguments], folder=self.root, what=what).strip()

    def version_at(self, commit: str) -> str:
        match = re.search(r'^VERSION = "([^"]+)"', self.git("show", f"{commit}:backend/src/pfm/version.py"), re.M)
        return match[1] if match else "unknown"

    def interface_is_included(self) -> bool:
        return bool(self.git("ls-files", "backend/src/pfm/web/index.html"))


def _confirmed(question: str) -> bool:
    answer = ask_in_terminal(f"{question} [y/N] ")
    if answer is None:
        raise Problem("no_answer", "An update needs your agreement.", "Run it in a terminal, or add --yes.")
    return answer.casefold() in {"y", "yes"}


def _revision(database: Path) -> str | None:
    try:
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
            return str(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0])
    except sqlite3.Error, TypeError:
        return None


def return_database(settings: Settings, copy: Path) -> bool:
    """Put the safety copy back, but only if the failed update really changed the database."""
    if _revision(settings.database) == _revision(copy):
        return False
    lock = FolderLock(settings.instance_lock)
    if not lock.acquire(wait=5):
        raise Problem("already_running", "The database is in use.", f"Your safety copy is {copy}")
    try:
        with suppress(sqlite3.Error), closing(sqlite3.connect(settings.database)) as connection:
            # Close the database completely, so that no side file is left to damage the one put back.
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            connection.execute("PRAGMA journal_mode = DELETE")
        for suffix in ("-wal", "-shm", "-journal"):
            settings.database.with_name(settings.database.name + suffix).unlink(missing_ok=True)
        returning = settings.database.with_name("pfm.sqlite3.returning")
        shutil.copyfile(copy, returning)  # the copy is closed and complete, so an ordinary copy is safe
        flush_file(returning)
        replace_file(returning, settings.database)
        return True
    finally:
        lock.release()


def update(settings: Settings, application: Application, *, yes: bool = False, browser: bool = True) -> None:
    application.require_installed()
    repository = Repository(application)
    git = repository.git
    if git("status", "--porcelain", "--untracked-files=no"):
        raise Problem(
            "local_changes",
            "Files of the application were changed on this computer, so it cannot be updated automatically.",
            "Undo the changes with Git, then try again. Your financial data is not affected.",
        )
    say("Looking for a new version ...")
    git("fetch", "--quiet", what="Asking for the new version")
    new = git("rev-parse", "@{upstream}", what="Finding the source of updates")
    old = git("rev-parse", "HEAD")
    if git("rev-list", "--count", f"{old}..{new}") == "0":
        say(f"Version {repository.version_at(old)} is up to date.")
        return
    if git("rev-list", "--count", f"{new}..{old}") != "0":
        raise Problem("not_a_continuation", "The new version does not continue the installed one.", "Nothing changed.")
    before, after = repository.version_at(old), repository.version_at(new)
    say(f"Installed: {before}. Available: {after}. The changes are described in CHANGELOG.md.")
    if not yes and not _confirmed("Your database is copied first. Update now?"):
        say("Nothing was changed.")
        return

    settings.create_folders()
    lock = FolderLock(settings.update_lock)
    if not lock.acquire():
        raise Problem("update_running", "Another setup or update is running.", "Wait until it has finished.")
    try:
        stop(settings)
        previous = _PreviousVersion(settings, application, repository, old)
        with one_interruption() as ignore_interruptions:
            try:
                git("merge", "--ff-only", "--quiet", new, what="Changing to the new version")
                application.install_packages()
                if not repository.interface_is_included():
                    application.build_interface()
                running = _launch_version(after, settings, application)
            except (Exception, KeyboardInterrupt) as error:
                # Whatever went wrong, and also after Ctrl+C, the previous version must return.
                ignore_interruptions()
                previous.restore()
                raise Problem(
                    "update_failed",
                    f"The update did not work. Version {before} and your data are back.",
                    explain(error),
                ) from error
        say(f"Updated to version {after}.")
        open_in_browser(running, browser=browser)
    finally:
        lock.release()


def _launch_version(version: str, settings: Settings, application: Application) -> RunningServer:
    running = launch(settings, application)
    if running.version != version:
        raise Problem("wrong_version", f"Version {running.version} started instead of {version}.")
    return running


class _PreviousVersion:
    """Keeps what is needed to go back if the update fails."""

    def __init__(self, settings: Settings, application: Application, repository: Repository, commit: str) -> None:
        self.settings, self.application, self.repository, self.commit = settings, application, repository, commit
        copy = database_command(settings, application, "safety-copy")["copy"]
        say(f"Copied the database: {copy}" if copy else "There is no database yet.")
        self.database = Path(copy) if copy else None
        # An interface that was built on this computer is not in Git, so Git cannot bring it back.
        self.interface = settings.run / "previous-interface"
        remove_folder(self.interface)
        if application.interface.exists() and not repository.interface_is_included():
            shutil.copytree(application.interface.parent, self.interface)

    def restore(self) -> None:
        say("The update failed. Returning to the previous version ...")
        try:
            stop(self.settings)
            # There are no local changes to lose. That was checked before the update began.
            self.repository.git("reset", "--hard", "--quiet", self.commit, what="Returning to the previous version")
            self.application.install_packages()
            if self.interface.exists():
                remove_folder(self.application.interface.parent)
                shutil.copytree(self.interface, self.application.interface.parent)
            if self.database:
                return_database(self.settings, self.database)
            _launch_version(self.repository.version_at(self.commit), self.settings, self.application)
        except Exception as error:
            raise Problem(
                "return_failed",
                "The update failed, and the previous version could not be started.",
                f"{explain(error)}\nYour data is safe in {self.database or self.settings.data}\n"
                "BACKUP_RESTORE.md, section 7, explains what to do.",
            ) from error
