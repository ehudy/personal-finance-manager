"""Making a backup, reminding of it, and going back to one. See docs/BACKUP_RESTORE.md.

A backup counts only after it was read back and turned into a database again. A restored database is prepared and
checked in a file of its own, and then takes the place of the current one in a single step.
"""

import contextlib
import logging
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfm import accounts
from pfm.backup.files import Description, Kind, checksum, damaged_backup, read_backup, write_backup
from pfm.backup.folder import new_file, require_folder
from pfm.backup.safety import copy_database, make_safety_copy
from pfm.clock import standard
from pfm.config import Environment, Settings
from pfm.db.checks import contents_of, integrity_problems, read_identity
from pfm.db.connection import Database, connect_file, connection_of, damaged
from pfm.db.migrate import (
    MIGRATIONS,
    bring_up_to_date,
    build_database,
    create_database,
    put_in_place,
    remove_database,
)  # fmt: skip
from pfm.db.models import Account, Backup, Transaction
from pfm.errors import Problem
from pfm.ledger import accounting_problems
from pfm.preferences import read_preferences
from pfm.system import FolderLock, flush_file, private_folder, replace_file

log = logging.getLogger("pfm.backup")

REMINDER = 10


class LastBackup(BaseModel):
    created_at: str
    kind: Kind
    file_name: str
    size_bytes: int


class Reminder(BaseModel):
    last: LastBackup | None
    new_entries: int  # since then. Each counts once, whatever number of lines it has.
    is_due: bool


class Household(BaseModel):
    """What is in a database, so that the user recognizes it."""

    accounts: int
    entries: int
    last_date: str | None
    net_worth: str | None  # None if there is no rate for some of it
    base_currency: str
    without_rate: list[str]


class Preview(BaseModel):
    id: str  # of exactly this file
    file_name: str
    kind: Kind
    created_at: str
    app_version: str
    backup: Household
    current: Household
    new_entries: int  # in the current data since its last backup


@dataclass(frozen=True)
class Download:
    name: str
    checksum: str
    content: bytes


@dataclass(frozen=True)
class _Waiting:
    id: str
    database_uuid: str


def _describe(database: Database) -> Household:
    with database.read() as session:
        shown = accounts.list_accounts(session)
        amounts = [Decimal(one.base_balance) for one in shown if one.base_balance is not None]
        missing = sorted({one.currency_code for one in shown if one.base_balance is None})
        last = session.scalar(select(func.max(Transaction.txn_date)).where(Transaction.deleted_at.is_(None)))
        entries = select(func.count()).select_from(Transaction).where(Transaction.deleted_at.is_(None))
        return Household(
            accounts=session.scalar(select(func.count()).select_from(Account)) or 0,
            entries=session.scalar(entries) or 0,
            last_date=last.isoformat() if last else None,
            net_worth=f"{sum(amounts, Decimal('0.00')):.2f}" if not missing else None,
            base_currency=read_preferences(session).base_currency,
            without_rate=missing,
        )


def _record(file_name: str, size: int, digest: str, description: Description) -> Backup:
    return Backup(
        kind=description.kind, file_name=file_name, size_bytes=size, sha256=digest,
        app_version=description.app_version, schema_version=description.schema_version,
        last_transaction_id=description.contents.last_transaction, created_at=description.created_at,
    )  # fmt: skip


class Backups:
    """One for the running application. Its lock is a file, so that a script and the application never collide."""

    def __init__(self, settings: Settings, database: Database, migrations: Path = MIGRATIONS) -> None:
        self._settings, self._database, self._migrations = settings, database, migrations
        self._hidden_until = 0
        self._waiting: _Waiting | None = None
        self._offered: Backup | None = None

    @contextmanager
    def _alone(self) -> Iterator[None]:
        lock = FolderLock(self._settings.backup_lock)
        if not lock.acquire(wait=1):
            raise Problem("backup_running", "Another backup or restore is running.", "Wait a moment.", status=409)
        try:
            yield
        finally:
            lock.release()

    def reminder(self, session: Session) -> Reminder:
        last = session.scalar(select(Backup).order_by(Backup.id.desc()).limit(1))
        new = select(func.count()).select_from(Transaction).where(Transaction.is_posted)
        count = session.scalar(new.where(Transaction.id > (last.last_transaction_id if last else 0))) or 0
        shown = LastBackup.model_validate(last, from_attributes=True) if last else None
        return Reminder(last=shown, new_entries=count, is_due=count >= max(REMINDER, self._hidden_until))

    def remind_later(self) -> None:
        """Until there are as many new entries again, or until the application is started again."""
        with self._database.read() as session:
            self._hidden_until = self.reminder(session).new_entries + REMINDER

    def make(self, kind: Kind) -> Path:
        with self._alone():
            return self._make(kind)

    def _make(self, kind: Kind) -> Path:
        folder = require_folder(self._settings)
        path, record = self._write(folder, kind, str(folder))
        self._count(record)
        log.info("made a backup, kind=%s", kind)
        return path

    def download(self) -> Download:
        """A complete backup for the browser. It counts when the page confirms that it has arrived."""
        with self._alone():
            folder = private_folder(self._settings.download_folder)
            try:
                path, record = self._write(folder, "full", "the disk of this computer")
                content = path.read_bytes()
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            self._offered = record
            return Download(path.name, record.sha256, content)

    def confirm_download(self, digest: str) -> None:
        """The page has compared the checksum of what it received."""
        with self._alone():
            record, self._offered = self._offered, None
            if record is None or record.sha256 != digest:
                raise Problem("download_unknown", "The backup did not arrive.", "Download it again.", status=409)
            self._count(record)
            log.info("a backup was downloaded")

    def _count(self, record: Backup) -> None:
        with self._database.write() as session:
            session.add(record)
        self._hidden_until = 0

    def _write(self, folder: Path, kind: Kind, place: str) -> tuple[Path, Backup]:
        """Write a backup and check it completely. It does not count yet."""
        moment = datetime.now(UTC)
        target = new_file(folder, kind, moment, is_demo=self._settings.environment is Environment.DEMO)
        unfinished = target.with_name(f".{target.name}.partial")
        copy, trial, _ = self._settings.backup_work
        try:
            self._copy(copy)
            for leftover in folder.glob(".PFM-*.partial"):  # of a backup that was interrupted
                leftover.unlink(missing_ok=True)
            description = write_backup(copy, unfinished, kind, standard(moment))
            size, digest = unfinished.stat().st_size, checksum(unfinished)
            if read_backup(unfinished, trial, self._migrations) != description or not _same(copy, trial):
                raise damaged_backup()
            replace_file(unfinished, target)
            if (target.stat().st_size, checksum(target)) != (size, digest):
                raise damaged_backup()
        except (OSError, sqlite3.Error, Problem) as error:
            with contextlib.suppress(OSError):
                unfinished.unlink(missing_ok=True)
            log.warning("a backup failed: %s", getattr(error, "code", type(error).__name__))
            if isinstance(error, Problem) and error.code not in {"backup_damaged", "backup_unreadable"}:
                raise
            raise Problem(
                "backup_failed",
                f"The backup could not be written to {place}",
                "Check that its drive is connected and has enough space. Your data and the reminder are unchanged.",
            ) from error
        finally:
            remove_database(copy)
            remove_database(trial)
        return target, _record(target.name, size, digest, description)

    def _copy(self, copy: Path) -> None:
        """Saving pauses for this moment, so the copy can be compared with exactly what it should contain."""
        remove_database(copy)
        with self._database.write() as session:
            copy_database(self._database.path, copy)
            original = contents_of(connection_of(session))
        with closing(connect_file(copy)) as connection:
            if integrity_problems(connection) or accounting_problems(connection):
                raise damaged()
            if contents_of(connection) != original:
                raise damaged_backup()

    def open(self, file: Path) -> Preview:
        """Check a backup completely, and prepare its data for taking the place of the current data."""
        with self._alone():
            self._forget()
            working = self._settings.backup_work[2]
            try:
                size, digest = file.stat().st_size, checksum(file)
                description = read_backup(file, working, self._migrations)
                if description.environment != self._settings.environment:
                    raise Problem(
                        "wrong_environment",
                        f"This backup belongs to the {description.environment} version of the application.",
                        f"This is the {self._settings.environment} version. Nothing was changed.",
                    )
                with closing(connect_file(working)) as connection:
                    if integrity_problems(connection):
                        raise damaged_backup()
                # This also checks the accounting rules. Before it, an older backup lacks the newer tables they ask for.
                bring_up_to_date(working, self._migrations)
                with closing(Database(working)) as prepared:
                    with prepared.write() as session:
                        # So that the reminder counts from this backup on, and not from the one before it.
                        session.add(_record(file.name, size, digest, description))
                    household = _describe(prepared)
                flush_file(working)
                with self._database.read() as session:
                    new = self.reminder(session).new_entries
                self._waiting = _Waiting(digest, description.database_uuid)
                return Preview(
                    id=digest, file_name=file.name, kind=description.kind, created_at=description.created_at,
                    app_version=description.app_version, backup=household, current=_describe(self._database),
                    new_entries=new,
                )  # fmt: skip
            except OSError as error:
                self._forget()
                raise Problem(
                    "backup_unreadable", "The backup cannot be read.", "Check that its drive is connected."
                ) from error
            except RuntimeError, sqlite3.Error:
                self._forget()
                log.warning("a backup could not be brought up to date")
                raise damaged_backup() from None
            except BaseException:
                self._forget()
                raise

    def _forget(self) -> None:
        self._waiting = None
        remove_database(self._settings.backup_work[2])

    def cancel(self) -> None:
        with self._alone():
            self._forget()

    def restore(self, wanted: str) -> None:
        """Replace the current data by the backup that was opened before, after a safety copy."""
        working, database = self._settings.backup_work[2], self._settings.database
        with self._alone():
            if self._waiting is None or self._waiting.id != wanted or not working.exists():
                raise Problem("nothing_to_restore", "Open the backup again.", "Nothing was changed.", status=409)
            with self._database.closed():
                make_safety_copy(database, self._settings.safety, "restore")
                put_in_place(working, database)
            self._waiting = self._offered = None
            self._hidden_until = 0
            log.info("restored a backup")

    def reset_demo(self) -> None:
        """While the application is running. There is no safety copy, because this data can be made at any time."""
        if self._settings.environment is not Environment.DEMO:
            raise _no_demo()
        with self._alone():
            self._forget()
            new = build_database(self._settings)
            with self._database.closed():
                put_in_place(new, self._settings.database)
            self._offered = None
            self._hidden_until = 0
            log.info("reset the demo data")

    def reset(self) -> Path:
        """Begin again as after the installation. Returns the backup of everything that was there before.

        If the backup fails, nothing is changed. The safety copy also has what another page saves in the meantime.
        """
        if self._settings.environment is Environment.DEMO:
            raise Problem("demo_resets_itself", "Use the button for the demo.", "Nothing was changed.", status=409)
        with self._alone():
            backup = self._make("full")
            self._forget()
            new = build_database(self._settings)
            with self._database.closed():
                make_safety_copy(self._settings.database, self._settings.safety, "reset")
                put_in_place(new, self._settings.database)
            self._offered = None
            self._hidden_until = 0
            log.info("reset all data")
            return backup


def reset_demo(settings: Settings) -> None:
    """Put the original demo data in the place of the present one. The application must be stopped."""
    if settings.environment is not Environment.DEMO:
        raise _no_demo()
    if not settings.database.exists():
        create_database(settings)
    elif read_identity(settings.database).environment == Environment.DEMO:
        put_in_place(build_database(settings), settings.database)
    else:  # PFM_HOME leads to other data
        raise _no_demo()
    settings.remember_database()


def _no_demo() -> Problem:
    return Problem("no_demo", "Only demo data can be reset.", "Nothing was changed.", status=409)


def _same(one: Path, other: Path) -> bool:
    """Whether two databases contain exactly the same records in every table."""
    with closing(connect_file(one)) as connection:
        connection.execute("ATTACH DATABASE ? AS other", (str(other),))
        for name in contents_of(connection).rows:
            for first, second in (("main", "other"), ("other", "main")):
                only = f'SELECT * FROM {first}."{name}" EXCEPT SELECT * FROM {second}."{name}" LIMIT 1'  # noqa: S608
                if connection.execute(only).fetchone() is not None:
                    return False
    return True
