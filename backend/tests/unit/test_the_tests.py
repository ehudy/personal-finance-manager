"""The protections of the tests themselves."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest


def test_open_files_cannot_be_deleted_or_replaced(tmp_path: Path) -> None:
    database, other = tmp_path / "database", tmp_path / "other"
    other.write_text("x", encoding="utf-8")
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE t (x)")
        for action in (database.unlink, lambda: other.replace(database), lambda: database.rename(tmp_path / "new")):
            with pytest.raises(PermissionError):
                action()
    other.replace(database)
    database.unlink()
