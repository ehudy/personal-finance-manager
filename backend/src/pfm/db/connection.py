"""Opening the database with the settings that protect it."""

import logging
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, create_engine, event
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from pfm.errors import Problem

log = logging.getLogger("pfm.db")

# Older versions have a rare bug that can damage a database in WAL mode: https://sqlite.org/wal.html
MINIMUM_SQLITE = (3, 51, 3)
APPLICATION_ID = 0x50464D31  # "PFM1"
_SETTINGS = (
    "PRAGMA busy_timeout = 5000",
    "PRAGMA synchronous = FULL",
    "PRAGMA fullfsync = ON",  # these two matter only on macOS (decision A15)
    "PRAGMA checkpoint_fullfsync = ON",
    "PRAGMA cache_size = -65536",
    "PRAGMA trusted_schema = OFF",
    "PRAGMA cell_size_check = ON",
    # Without this, INSERT OR REPLACE would replace a line of a posted transaction without asking its trigger.
    "PRAGMA recursive_triggers = ON",
)


def require_sqlite(version: tuple[int, ...] = sqlite3.sqlite_version_info) -> None:
    if version < MINIMUM_SQLITE:
        found, needed = (".".join(map(str, v)) for v in (version, MINIMUM_SQLITE))
        raise Problem(
            "sqlite_too_old",
            f"This Python contains SQLite {found}, which has a known bug that can damage data.",
            f"Version {needed} or later is needed. Run the setup again. It installs the right Python.",
        )


def connect_file(path: Path, *, create: bool = False, foreign_keys: bool = True) -> sqlite3.Connection:
    """Open a database file. Without `create`, a missing file is an error and is not created."""
    require_sqlite()
    connection = sqlite3.connect(
        f"{path.absolute().as_uri()}?mode={'rwc' if create else 'rw'}",
        uri=True,
        isolation_level=None,  # transactions are always started explicitly
        check_same_thread=False,
        timeout=5,
    )
    try:
        for setting in _SETTINGS:
            connection.execute(setting)
        connection.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def connection_of(session: Session) -> sqlite3.Connection:
    """For what SQLAlchemy has no word for, within the same database transaction."""
    connection = session.connection().connection.driver_connection
    if not isinstance(connection, sqlite3.Connection):
        raise TypeError("not a connection to SQLite")
    return connection


def damaged() -> Problem:
    return Problem(
        "database_damaged",
        "The database is damaged.",
        "Nothing was changed. The document BACKUP_RESTORE.md, section 7, explains the recovery.",
        status=500,
    )


def _is_full(folder: Path) -> bool:
    try:
        return shutil.disk_usage(folder).free < 1_000_000
    except OSError:  # the disk is not there at all
        return False


def _explained(error: BaseException | None, path: Path) -> Problem | None:
    """Trouble with the disk or with another program. Everything else is a mistake of ours and stays an error."""
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    if code == sqlite3.SQLITE_IOERR and _is_full(path.parent):
        code = sqlite3.SQLITE_FULL  # some systems report a full disk like this
    if code == sqlite3.SQLITE_FULL:
        return Problem(
            "disk_full", "The disk is full.", "Nothing was saved. Free some space, then try again.", status=507
        )
    if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return Problem(
            "database_in_use",
            "Another program is using the database.",
            "Nothing was saved. Close that program, then try again.",
            status=503,
        )
    if code in {sqlite3.SQLITE_IOERR, sqlite3.SQLITE_READONLY, sqlite3.SQLITE_CANTOPEN}:
        return Problem(
            "database_unavailable",
            "The database cannot be used at the moment.",
            "Nothing was saved. Check that its disk is connected and that the files in the data folder may be changed.",
            status=503,
        )
    if code in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
        return damaged()
    return None


class Database:
    """The open database. Many can read at the same time, one can write."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._write_lock = threading.Lock()
        self._use = threading.Condition()
        self._users = 0
        self._is_closed = False
        self._engine = create_engine(
            "sqlite://",
            creator=lambda: connect_file(path),
            poolclass=QueuePool,
            # Each connection has its own cache of up to 64 MB. More of them are not faster, but need more memory.
            pool_size=3,
            max_overflow=0,
            hide_parameters=True,  # error messages and logs never contain amounts or names
        )
        self._writer = self._engine.execution_options(pfm_write=True)

        @event.listens_for(self._engine, "begin")
        def begin(connection: Connection) -> None:
            # A writer takes the lock at once. Taking it halfway could fail after work was done.
            write = connection.get_execution_options().get("pfm_write", False)
            connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")

    @contextmanager
    def _explain(self) -> Iterator[None]:
        try:
            yield
        except (DBAPIError, sqlite3.Error) as error:
            original = error.orig if isinstance(error, DBAPIError) else error
            problem = _explained(original, self.path)
            if problem is None:
                raise
            log.error("%s: %s", problem.code, getattr(original, "sqlite_errorname", "unknown"))
            raise problem from None

    @contextmanager
    def _in_use(self) -> Iterator[None]:
        with self._use:
            if self._is_closed:
                # It must not wait and go on afterwards, because its question belongs to the data that is replaced.
                raise Problem(
                    "data_replaced", "Your data is just being replaced by a backup.",
                    "Nothing was saved. Open the application from its shortcut.", status=503,
                )  # fmt: skip
            self._users += 1
        try:
            yield
        finally:
            with self._use:
                self._users -= 1
                self._use.notify_all()

    @property
    def is_in_use(self) -> bool:
        """Somebody reads, writes, or replaces the file at this moment."""
        with self._use:
            return self._users > 0 or self._is_closed

    @contextmanager
    def closed(self, wait: float = 30) -> Iterator[None]:
        """Nobody uses the file in the meantime, so it can be replaced. Afterwards it is opened again when needed."""
        with self._use:
            if self._is_closed:
                raise Problem("restore_running", "Another restore is running.", status=409)
            self._is_closed = True  # from now on, nobody can begin
            is_free = self._use.wait_for(lambda: self._users == 0, wait)
            if not is_free:
                self._is_closed = False
                raise Problem("database_busy", "The database is busy.", "Nothing was changed. Try again.", status=503)
        try:
            self._engine.dispose()
            yield
        finally:
            with self._use:
                self._is_closed = False

    @contextmanager
    def read(self) -> Iterator[Session]:
        """A consistent view of the data. Changes made here are thrown away."""
        with self._in_use(), self._explain(), Session(self._engine) as session:
            yield session

    @contextmanager
    def write(self) -> Iterator[Session]:
        """One complete change. It is saved as a whole, or not at all."""
        with self._in_use(), self._explain(), self._write_lock, Session(self._writer) as session, session.begin():
            yield session

    def close(self) -> None:
        self._engine.dispose()
