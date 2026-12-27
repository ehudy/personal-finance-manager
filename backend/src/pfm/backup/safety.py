"""Copies of the database that the application makes by itself before anything risky."""

import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pfm.db.checks import integrity_problems, row_counts
from pfm.db.connection import connect_file, damaged
from pfm.errors import Problem
from pfm.system import flush_file, private_folder, replace_file

KEEP = 10
_NAME = re.compile(r"^pfm-(\d{6})-(\d{8}T\d{6})Z-([a-z]+)\.sqlite3$")


@dataclass(frozen=True)
class SafetyCopy:
    path: Path
    number: int  # Gives the order. The time cannot, because the clock may have been wrong or set back.
    created_at: datetime
    reason: str


def copy_database(source: Path, target: Path) -> None:
    """Copy with SQLite's own function. A plain file copy can lose the newest entries without an error."""
    reader = connect_file(source)
    writer = sqlite3.connect(target, isolation_level=None)
    try:
        reader.backup(writer)
        # Everything in one file, with nothing left in a side file.
        writer.execute("PRAGMA journal_mode = DELETE")
    finally:
        writer.close()
        reader.close()
    flush_file(target)


def _contents(path: Path) -> tuple[list[str], dict[str, int], str]:
    connection = connect_file(path)
    try:
        identity = connection.execute("SELECT database_uuid FROM database_info").fetchone()[0]
        return integrity_problems(connection), row_counts(connection), identity
    finally:
        connection.close()


def list_safety_copies(folder: Path) -> list[SafetyCopy]:
    """Newest first. Other files in the folder are ignored."""
    copies = []
    for path in folder.glob("pfm-*.sqlite3") if folder.exists() else ():
        match = _NAME.match(path.name)
        if match:
            created = datetime.strptime(match[2], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
            copies.append(SafetyCopy(path, int(match[1]), created, match[3]))
    return sorted(copies, key=lambda copy: copy.number, reverse=True)


def remove_unfinished(folder: Path) -> None:
    """What is left of a copy that was interrupted."""
    for leftover in folder.glob("pfm-*.partial*"):
        leftover.unlink(missing_ok=True)


def make_safety_copy(database: Path, folder: Path, reason: str) -> Path:
    """Copy the database, prove that the copy is complete, and only then give it its final name."""
    private_folder(folder)
    remove_unfinished(folder)
    earlier = list_safety_copies(folder)
    number = earlier[0].number + 1 if earlier else 1
    path = folder / f"pfm-{number:06}-{datetime.now(UTC):%Y%m%dT%H%M%S}Z-{reason}.sqlite3"
    unfinished = path.with_suffix(".partial")
    try:
        copy_database(database, unfinished)
        problems, counts, identity = _contents(unfinished)
        original_problems, original_counts, original_identity = _contents(database)
        if original_problems:
            raise damaged()
        if problems or counts != original_counts or identity != original_identity:
            raise Problem(
                "safety_copy_failed",
                "The safety copy of the database is not complete.",
                "Nothing was changed.",
            )
        replace_file(unfinished, path)
    except (OSError, sqlite3.Error) as error:
        raise Problem(
            "safety_copy_failed", "A safety copy of the database could not be made.", "Nothing was changed."
        ) from error
    finally:
        unfinished.unlink(missing_ok=True)
    for old in list_safety_copies(folder)[KEEP:]:
        old.path.unlink(missing_ok=True)
    return path
