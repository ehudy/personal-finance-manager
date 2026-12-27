"""Creating the database, and bringing an older one up to date without risk.

A migration never runs on the original. A copy is migrated and checked, and then takes its place in
one step (decision A16). The caller must hold the lock on the data folder.
"""

import contextlib
import filecmp
import logging
import shutil
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine
from sqlalchemy.pool import StaticPool

from pfm.backup.safety import copy_database, make_safety_copy, remove_unfinished
from pfm.clock import now
from pfm.config import Environment, Settings
from pfm.db.checks import integrity_problems, read_identity, row_counts, schema_of
from pfm.db.connection import APPLICATION_ID, connect_file, damaged, require_sqlite
from pfm.errors import Problem
from pfm.ledger import accounting_problems
from pfm.system import flush_file, replace_file
from pfm.version import VERSION

log = logging.getLogger("pfm.db")

MIGRATIONS = Path(__file__).parent / "migrations"


@dataclass(frozen=True)
class Prepared:
    created: bool = False
    migrated_from: str | None = None
    safety_copy: Path | None = None


def _config(folder: Path, connection: Connection | None = None) -> Config:
    config = Config()
    # Alembic reads this value with a parser that gives % a special meaning.
    config.set_main_option("script_location", str(folder).replace("%", "%%"))
    config.attributes["connection"] = connection
    return config


def newest_revision(folder: Path = MIGRATIONS) -> str:
    head = ScriptDirectory.from_config(_config(folder)).get_current_head()
    if head is None:
        raise RuntimeError("there are no migrations")
    return head


def known_revisions(folder: Path) -> set[str]:
    return {script.revision for script in ScriptDirectory.from_config(_config(folder)).walk_revisions()}


def run_migrations(connection: sqlite3.Connection, folder: Path = MIGRATIONS, target: str = "head") -> None:
    """Run all missing migrations in one database transaction. Links must be switched off."""
    engine = create_engine("sqlite://", creator=lambda: connection, poolclass=StaticPool, hide_parameters=True)
    with engine.connect() as session:
        session.exec_driver_sql("BEGIN IMMEDIATE")
        command.upgrade(_config(folder, session), target)
        session.commit()


def expected_schema(folder: Path = MIGRATIONS) -> dict[str, str]:
    """What a database of this version must look like: the result of all migrations on an empty one."""
    connection = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    try:
        run_migrations(connection, folder)
        return schema_of(connection)
    finally:
        connection.close()


def _finish(connection: sqlite3.Connection, path: Path) -> None:
    """Close a prepared file so that everything is in this one file and on the disk."""
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA journal_mode = DELETE")
    finally:
        connection.close()
    flush_file(path)


def _unfinished(settings: Settings) -> Path:
    return settings.database.with_name("pfm.sqlite3.new")


def _working_copy(settings: Settings) -> Path:
    return settings.database.with_name("pfm.sqlite3.migrating")


def remove_database(path: Path) -> None:
    for name in (path.name, f"{path.name}-wal", f"{path.name}-shm", f"{path.name}-journal"):
        path.with_name(name).unlink(missing_ok=True)


def _try_to_remove(path: Path) -> None:
    """Windows does not delete a file that is still in use, for example by the error that is just being handled.
    Then the next start deletes it."""
    with contextlib.suppress(OSError):
        remove_database(path)


def _use_wal(path: Path) -> None:
    connection = connect_file(path)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
    finally:
        connection.close()


def create_empty(path: Path, folder: Path = MIGRATIONS, target: str = "head") -> sqlite3.Connection:
    """A new file with all tables of this version, but still without an identity. Links are switched off."""
    remove_database(path)
    connection = connect_file(path, create=True, foreign_keys=False)
    try:
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        run_migrations(connection, folder, target)
    except BaseException:
        connection.close()
        raise
    return connection


def build_database(settings: Settings, folder: Path = MIGRATIONS) -> Path:
    """A complete new database beside the present one, which stays as it is. Only the one for the demo has content."""
    new = _unfinished(settings)
    connection = create_empty(new, folder)
    try:
        connection.execute(
            "INSERT INTO database_info (id, database_uuid, environment, last_app_version, created_at)"
            " VALUES (1, ?, ?, ?, ?)",
            (str(uuid.uuid4()), settings.environment.value, VERSION, now()),
        )
        _finish(connection, new)
    finally:
        connection.close()
    if settings.environment is Environment.DEMO:
        # It uses nearly every other part of the application, and nobody else needs it.
        from pfm.demo import fill

        fill(new)
        _finish(connect_file(new), new)
    return new


def create_database(settings: Settings, folder: Path = MIGRATIONS) -> None:
    replace_file(build_database(settings, folder), settings.database)
    _use_wal(settings.database)


def _findings(connection: sqlite3.Connection, before: dict[str, int], folder: Path) -> list[str]:
    """What is wrong with a database after its migrations. The texts name tables and record numbers, never values."""
    after = row_counts(connection)
    found, expected = schema_of(connection), expected_schema(folder)
    return [
        *integrity_problems(connection),
        *accounting_problems(connection),
        *(f"rows of {name} are missing" for name, count in before.items() if after.get(name, count) < count),
        *(
            f"{name} is not as expected"
            for name in found.keys() | expected.keys()
            if found.get(name) != expected.get(name)
        ),
    ]


def bring_up_to_date(working: Path, folder: Path = MIGRATIONS) -> None:
    """Run the missing migrations on a copy and check the result. The caller deletes the copy if this fails."""
    connection = connect_file(working, foreign_keys=False)
    try:
        before = row_counts(connection)
        run_migrations(connection, folder)
        connection.execute("UPDATE database_info SET last_app_version = ?", (VERSION,))
        if findings := sorted(_findings(connection, before, folder)):
            # The text of an error is never written to the log, because it could contain private data.
            log.error("the migrated copy did not pass the checks: %s", "; ".join(findings))
            raise RuntimeError(f"the migrated copy did not pass the checks: {findings}")
        _finish(connection, working)
    finally:
        connection.close()


def put_in_place(working: Path, database: Path) -> None:
    """Replace the database by a finished one in a single step. Nobody else may be using it."""
    # Close the original completely. A leftover side file would damage the new one.
    try:
        _finish(connect_file(database), database)
        in_use = database.with_name(f"{database.name}-wal").exists()
    except sqlite3.OperationalError:
        in_use = True
    if in_use:
        raise Problem("database_in_use", "Another program is using the database.", "Close it, then try again.")
    replace_file(working, database)
    _use_wal(database)


def _migrate(settings: Settings, folder: Path) -> Path:
    size = settings.database.stat().st_size
    if shutil.disk_usage(settings.data).free < 3 * size + 50_000_000:
        raise Problem(
            "disk_full",
            "There is not enough free disk space to update the database.",
            "Free some space, try again.",
        )
    safety_copy = make_safety_copy(settings.database, settings.safety, "migration")
    working = _working_copy(settings)
    remove_database(working)
    copy_database(settings.database, working)
    try:
        bring_up_to_date(working, folder)
    except Exception as error:
        _try_to_remove(working)
        raise Problem(
            "migration_failed",
            "The database could not be updated for this version.",
            "Your data was not changed. Go back to the previous version. The log has the details.",
        ) from error

    try:
        put_in_place(working, settings.database)
    finally:
        _try_to_remove(working)
    return safety_copy


def _has_content(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except OSError:
        return False


def _uses_side_file(database: Path) -> bool:
    """Whether the file itself says so, in byte 18: https://sqlite.org/fileformat2.html"""
    try:
        with database.open("rb") as file:
            return file.read(19)[18:] == b"\x02"
    except FileNotFoundError:
        return False


def _refuse_foreign_side_file(database: Path) -> None:
    """After a crash, the newest entries are in a side file. SQLite adds it to any database it finds next to it."""
    side_file, journal = (database.with_name(database.name + suffix) for suffix in ("-wal", "-journal"))
    if _has_content(side_file) and not _uses_side_file(database):
        foreign = side_file
    elif _has_content(journal) and not database.exists():
        foreign = journal
    else:
        return
    raise Problem(
        "foreign_side_file",
        f"This file belongs to another database: {foreign}",
        "It can contain the newest entries of a database that was moved or replaced. Put it next to that database,"
        " or into another folder. Then start again.",
    )


def _refuse_forgotten_side_file(settings: Settings) -> None:
    """The same file is easily forgotten when the data is moved to another folder, and its entries would be missing."""
    database, last = settings.database, settings.last_database()
    if last is None or last == database or _has_content(database.with_name(database.name + "-wal")):
        return
    forgotten = last.with_name(last.name + "-wal")
    if _has_content(forgotten) and (not last.exists() or filecmp.cmp(last, database, shallow=False)):
        raise Problem(
            "side_file_forgotten",
            f"The newest entries were left behind in {forgotten}",
            f"Move this file to {settings.data} too. Then start again.",
        )


def prepare_database(
    settings: Settings, *, folder: Path = MIGRATIONS, progress: Callable[[str], None] = lambda _: None
) -> Prepared:
    """Make sure there is a database that fits this version of the application."""
    require_sqlite()
    settings.create_folders()
    _refuse_foreign_side_file(settings.database)
    for leftover in (_unfinished(settings), _working_copy(settings), *settings.backup_work):
        _try_to_remove(leftover)
    with contextlib.suppress(OSError):
        remove_unfinished(settings.safety)
    shutil.rmtree(settings.download_folder, ignore_errors=True)
    if not settings.database.exists():
        progress("creating")
        create_database(settings, folder)
        settings.remember_database()
        return Prepared(created=True)
    _refuse_forgotten_side_file(settings)
    settings.remember_database()

    identity = read_identity(settings.database)
    if identity.environment != settings.environment:
        raise Problem(
            "wrong_environment",
            f"This is a {identity.environment} database, but the application runs as {settings.environment}.",
            "Nothing was changed.",
        )
    if identity.revision not in known_revisions(folder):
        raise Problem(
            "newer_database",
            "The database was created by a newer version of the application.",
            f"It was last used with version {identity.last_app_version}. Update the application.",
        )
    if identity.revision != newest_revision(folder):
        progress("migrating")
        return Prepared(migrated_from=identity.revision, safety_copy=_migrate(settings, folder))

    connection = connect_file(settings.database)
    try:
        if any(row[0] != "ok" for row in connection.execute("PRAGMA quick_check(1)")):
            raise damaged()
        if identity.last_app_version != VERSION:
            connection.execute("UPDATE database_info SET last_app_version = ?", (VERSION,))
        connection.execute("PRAGMA journal_mode = WAL")
    finally:
        connection.close()
    return Prepared()
