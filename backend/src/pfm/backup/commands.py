"""Backup and restore without the interface, for a terminal. The launcher calls them.

They also work when the application does not open any more, for example because the database is damaged.
"""

import contextlib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pfm.backup.files import Kind
from pfm.backup.folder import list_backups
from pfm.backup.service import Backups, Household, Preview
from pfm.config import Settings
from pfm.db.connection import Database
from pfm.db.migrate import create_database, prepare_database, remove_database
from pfm.errors import Problem
from pfm.logs import start_logging
from pfm.system import FolderLock, ask_in_terminal, private_folder

KINDS = {"full": "complete", "portable": "portable", None: "unknown kind"}


def back_up(settings: Settings, kind: Kind) -> None:
    """This also works while the application is running."""
    settings.create_folders()
    lock = FolderLock(settings.instance_lock)
    try:
        if lock.acquire():
            start_logging(settings.logs)  # a running server writes to the same file
            prepare_database(settings)
        with closing(Database(settings.database)) as database:
            path = Backups(settings, database).make(kind)
        print(f"The backup is complete and was checked: {path}")
        print("It contains your complete finances and is not encrypted. Keep it as safe as your bank papers.")
    finally:
        lock.release()


def _local(moment: str) -> str:
    return f"{datetime.fromisoformat(moment).astimezone():%d/%m/%Y %H:%M}"


def _ask(question: str) -> str:
    answer = ask_in_terminal(question)
    if answer is None:
        raise Problem("no_answer", "Restoring needs your agreement.", "Run it in a terminal, or add --yes.")
    return answer


def _choose(settings: Settings) -> Path:
    folder = settings.backup_folder
    files = list_backups(folder)[:9] if folder.is_dir() else []
    if not files:
        raise Problem(
            "no_backups", f"There are no backups in {folder}", "Add the complete path of a backup to the command."
        )
    print(f"The newest backups in {folder}:")
    for number, file in enumerate(files, 1):
        print(f"  {number}  {_local(file.changed_at)}  {KINDS[file.kind]:<9} {file.name}")
    answer = _ask("Which one? ")
    if answer not in {str(number) for number in range(1, len(files) + 1)}:
        raise Problem("nothing_chosen", "Nothing was chosen.", "Nothing was changed.")
    return Path(files[int(answer) - 1].path)


def _show(preview: Preview) -> None:
    def worth(household: Household) -> str:
        return "unknown, a rate is missing" if household.net_worth is None else household.net_worth

    def day(household: Household) -> str:
        return f"{datetime.fromisoformat(household.last_date):%d/%m/%Y}" if household.last_date else "none"

    backup, current = preview.backup, preview.current
    print(f"\n{preview.file_name}")
    print(f"A {KINDS[preview.kind]} backup of {_local(preview.created_at)}, made with version {preview.app_version}\n")
    for name, first, second in (
        ("", "Backup", "Your data now"),
        ("Accounts", backup.accounts, current.accounts),
        ("Entries", backup.entries, current.entries),
        ("Last entry", day(backup), day(current)),
        ("Net worth", f"{worth(backup)} {backup.base_currency}", f"{worth(current)} {current.base_currency}"),
    ):
        print(f"{name:<12}{first:<32}{second}")
    print()


@contextmanager
def _usable_database(settings: Settings) -> Iterator[None]:
    """If the database is damaged, it is put aside, and comes back if nothing was restored."""
    try:
        prepare_database(settings)
    except Problem as problem:
        if problem.code != "database_damaged":
            raise
    else:
        yield
        return
    names = [f"{settings.database.name}{suffix}" for suffix in ("", "-wal", "-shm", "-journal")]
    aside = private_folder(settings.safety / f"damaged-{datetime.now(UTC):%Y%m%dT%H%M%SZ}")
    moved = [name for name in names if (settings.data / name).exists()]
    for name in moved:
        (settings.data / name).replace(aside / name)
    print("Your database is damaged and cannot be opened. A backup can take its place.")
    try:
        create_database(settings)
        yield
    except BaseException:
        remove_database(settings.database)
        for name in moved:
            (aside / name).replace(settings.data / name)
        with contextlib.suppress(OSError):
            aside.rmdir()
        raise
    print(f"The damaged database was kept in {aside}")


def restore(settings: Settings, file: Path | None, *, yes: bool) -> None:
    """The application must be stopped."""
    settings.create_folders()
    lock = FolderLock(settings.instance_lock)
    if not lock.acquire(wait=2):
        raise Problem("already_running", "The application is running.", "Stop it first.")
    try:
        start_logging(settings.logs)
        file = file or _choose(settings)
        with _usable_database(settings), closing(Database(settings.database)) as database:
            backups = Backups(settings, database)
            print("Checking the backup ...")
            preview = backups.open(file)
            _show(preview)
            question = "Everything you have now is replaced. A safety copy is made first. Restore? [y/N] "
            if not yes and _ask(question).casefold() not in {"y", "yes"}:
                backups.cancel()
                raise Problem("cancelled", "Nothing was changed.")
            backups.restore(preview.id)
        print("The backup was restored.")
    finally:
        lock.release()
