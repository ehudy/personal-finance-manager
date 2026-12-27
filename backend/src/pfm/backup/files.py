"""Backup files: writing them, and reading them without trusting them.

Both kinds are ZIP files with a description, `backup.json`. A complete backup contains the database itself. A
portable one contains every table as JSON text, one record in each line, so that it can still be read without this
application. The tables are taken from the database, not from a list, so a new table can never be forgotten.
"""

import hashlib
import json
import logging
import shutil
import sqlite3
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path
from typing import IO, Literal

from pydantic import BaseModel, ValidationError

from pfm.db.checks import Contents, contents_of, read_identity, row_counts
from pfm.db.connection import connect_file
from pfm.db.migrate import MIGRATIONS, create_empty, known_revisions, remove_database
from pfm.errors import Problem
from pfm.system import flush_file, new_private_file
from pfm.version import APP_NAME, VERSION

log = logging.getLogger("pfm.backup")

Kind = Literal["full", "portable"]
FORMAT = 1
_DESCRIPTION, _DATABASE, _NOTE = "backup.json", "pfm.sqlite3", "READ ME.txt"
_LARGEST_DESCRIPTION = 5_000_000
_BLOCK = 1 << 20
_DAMAGE = (
    zipfile.BadZipFile, zlib.error, sqlite3.Error, ValueError, KeyError, EOFError, NotImplementedError, RuntimeError,
)  # fmt: skip
_WITHOUT = {"alembic_version"}  # its only record is in the description
_TEXT = f"""This is a backup of {APP_NAME}.

It contains your complete finances and is not encrypted. Keep it as safe as your bank papers.

To use it, open the application, choose Backup / Restore, and choose this file without unpacking it.

The file backup.json describes the backup. A portable backup has one file for each table in the folder "tables",
with one record in each line. Any text editor can open them. Amounts are whole numbers, and the end of the name says
where the decimal point belongs: 2 places for "_minor", 8 for "_e8", 10 for "_e10". In an amount_minor of 123450,
this means 1,234.50.
"""


class Part(BaseModel):
    size: int
    sha256: str


class Description(BaseModel):
    """What `backup.json` says. Newer versions may add something, but never change the meaning of what is here."""

    application: str = APP_NAME
    format_version: int = FORMAT
    kind: Kind
    created_at: str
    app_version: str
    schema_version: str
    environment: str
    database_uuid: str
    contents: Contents
    files: dict[str, Part]


def damaged_backup() -> Problem:
    return Problem(
        "backup_damaged", "This backup is damaged or incomplete.", "Nothing was changed. Choose another backup."
    )


@contextmanager
def _explained() -> Iterator[None]:
    """Whatever is wrong inside of a backup is the same for the user. The log has the kind of the error."""
    try:
        yield
    except _DAMAGE as error:
        log.warning("a backup was refused: %s", type(error).__name__)
        raise damaged_backup() from error
    except OSError as error:
        log.warning("a backup could not be read: %s", type(error).__name__)
        raise Problem(
            "backup_unreadable", "The backup cannot be read.", "Nothing was changed. Check that its drive is connected."
        ) from error


class _Counted:
    """Passes on what is written, and remembers its size and checksum."""

    def __init__(self, target: IO[bytes]) -> None:
        self._target, self._hash, self._size = target, hashlib.sha256(), 0

    def write(self, data: bytes) -> None:
        self._target.write(data)
        self._hash.update(data)
        self._size += len(data)

    @property
    def part(self) -> Part:
        return Part(size=self._size, sha256=self._hash.hexdigest())


def _columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """Without the few that SQLite calculates by itself. It leaves them out of this list."""
    return [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]


def _write_table(connection: sqlite3.Connection, name: str, target: _Counted) -> None:
    columns = _columns(connection, name)
    names = ", ".join(f'"{column}"' for column in columns)
    rows = connection.execute(f'SELECT {names} FROM "{name}"')  # noqa: S608
    separator = b"[\n"
    for row in rows:
        if any(not isinstance(value, str | int | None) for value in row):
            raise RuntimeError(f"{name} contains something that is neither text nor a whole number")
        record = json.dumps(dict(zip(columns, row, strict=True)), ensure_ascii=False)
        target.write(separator + record.encode())
        separator = b",\n"
    target.write(b"\n]\n" if separator == b",\n" else b"[\n]\n")


def write_backup(source: Path, target: Path, kind: Kind, created_at: str) -> Description:
    """Write a closed and checked copy of the database into a new backup file."""
    identity = read_identity(source)
    parts = {}
    with new_private_file(target) as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as archive:

        def add(name: str, write: Callable[[_Counted], None]) -> None:
            with archive.open(name, "w", force_zip64=True) as file:
                counted = _Counted(file)
                write(counted)
            parts[name] = counted.part

        with closing(connect_file(source)) as connection:
            contents = contents_of(connection)
            if kind == "portable":
                for name in sorted(row_counts(connection).keys() - _WITHOUT):
                    add(f"tables/{name}.json", partial(_write_table, connection, name))
        if kind == "full":
            with source.open("rb") as database:
                add(_DATABASE, lambda file: shutil.copyfileobj(database, file, _BLOCK))
        description = Description(
            kind=kind, created_at=created_at, app_version=VERSION, schema_version=identity.revision,
            environment=identity.environment, database_uuid=identity.uuid, contents=contents, files=parts,
        )  # fmt: skip
        archive.writestr(_DESCRIPTION, description.model_dump_json(indent=2))
        archive.writestr(_NOTE, _TEXT)
    flush_file(target)
    return description


def checksum(file: Path) -> str:
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def _describe(archive: zipfile.ZipFile, folder: Path) -> Description:
    try:
        entry = archive.getinfo(_DESCRIPTION)
    except KeyError:
        raise Problem(
            "not_a_backup", "This file is not a backup of this application.", "Choose another file."
        ) from None
    if entry.file_size > _LARGEST_DESCRIPTION:
        raise damaged_backup()
    fields = json.loads(archive.read(entry))
    newer = Problem(
        "newer_backup",
        "This backup was made by a newer version of the application.",
        "Nothing was changed. Update the application, then try again.",
    )
    if isinstance(fields, dict) and isinstance(version := fields.get("format_version"), int) and version > FORMAT:
        raise newer
    try:
        description = Description.model_validate(fields)
    except ValidationError:
        raise damaged_backup() from None
    if description.application != APP_NAME or description.format_version != FORMAT:
        raise damaged_backup()
    if description.schema_version not in known_revisions(folder):
        raise newer
    return description


def _read_part(archive: zipfile.ZipFile, description: Description, name: str, *, lines: bool) -> Iterator[bytes]:
    """One file, in lines or blocks. At the end, an error follows if it is not exactly what was written."""
    expected, found, size = description.files[name], hashlib.sha256(), 0
    with archive.open(name) as file:
        while block := file.readline(_BLOCK) if lines else file.read(_BLOCK):
            size += len(block)
            if size > expected.size:
                raise damaged_backup()
            found.update(block)
            yield block
    if size != expected.size or found.hexdigest() != expected.sha256:
        raise damaged_backup()


def _records(lines: Iterator[bytes]) -> Iterator[dict[str, object]]:
    """One record in each line. A very long one arrives in several pieces."""
    if next(lines, b"") != b"[\n":
        raise ValueError("no list")
    line = b""
    for piece in lines:
        line += piece
        if not line.endswith(b"\n"):
            continue
        if line == b"]\n":
            break
        yield json.loads(line.removesuffix(b"\n").removesuffix(b","))
        line = b""
    if next(lines, None) is not None:  # also lets the reader compare the checksum
        raise ValueError("something after the end")


def _load_tables(archive: zipfile.ZipFile, description: Description, target: Path, folder: Path) -> None:
    """Fill the tables as this version of the database had them. Newer changes follow afterwards, as in an update."""
    with closing(create_empty(target, folder, description.schema_version)) as connection:
        expected = {f"tables/{name}.json": name for name in row_counts(connection).keys() - _WITHOUT}
        if expected.keys() != description.files.keys():
            raise damaged_backup()
        # The rules in the triggers are for changes by the user. Here, the result as a whole is checked instead.
        triggers = connection.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
        connection.execute("BEGIN IMMEDIATE")
        for name, _ in triggers:
            connection.execute(f'DROP TRIGGER "{name}"')
        for file, table in expected.items():
            columns = _columns(connection, table)
            places = ", ".join("?" for _ in columns)
            names = ", ".join(f'"{column}"' for column in columns)
            connection.execute(f'DELETE FROM "{table}"')  # noqa: S608

            def values(file: str = file, columns: list[str] = columns) -> Iterator[list[object]]:
                for record in _records(_read_part(archive, description, file, lines=True)):
                    if record.keys() != set(columns):
                        raise ValueError("other columns")
                    yield [record[column] for column in columns]

            connection.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({places})', values())  # noqa: S608
        connection.execute("DELETE FROM sqlite_sequence")
        connection.executemany(
            "INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", description.contents.highest_numbers.items()
        )
        for _, sql in triggers:
            connection.execute(sql)
        connection.execute("COMMIT")
    flush_file(target)


def read_backup(file: Path, target: Path, folder: Path = MIGRATIONS) -> Description:
    """Check a backup completely, and turn it into a database at `target`, with the structure that it had."""
    remove_database(target)
    if not file.is_file():
        raise Problem("backup_missing", "The backup is not there.", "Check that its drive is connected.")
    with _explained():
        if not zipfile.is_zipfile(file):
            raise damaged_backup()
        with zipfile.ZipFile(file) as archive:
            description = _describe(archive, folder)
            needed = sum(part.size for part in description.files.values())
            if shutil.disk_usage(target.parent).free < 2 * needed + 50_000_000:
                raise Problem("disk_full", "There is not enough free disk space.", "Free some space, then try again.")
            if description.kind == "portable":
                _load_tables(archive, description, target, folder)
            else:
                if description.files.keys() != {_DATABASE}:
                    raise damaged_backup()
                with new_private_file(target) as database:
                    for block in _read_part(archive, description, _DATABASE, lines=False):
                        database.write(block)
        try:
            identity = read_identity(target)
        except Problem as problem:
            raise damaged_backup() from problem
        same = (identity.uuid, identity.environment, identity.revision) == (
            description.database_uuid, description.environment, description.schema_version,
        )  # fmt: skip
        with closing(connect_file(target)) as connection:
            if not same or contents_of(connection) != description.contents:
                raise damaged_backup()
    return description
