"""Safety copies must be complete, also while the database is in use."""

import shutil
import sqlite3
from contextlib import closing
from datetime import datetime

import pytest

from pfm.backup import safety
from pfm.backup.safety import KEEP, list_safety_copies, make_safety_copy
from pfm.config import Settings
from pfm.db.checks import row_counts
from pfm.db.connection import connect_file
from pfm.db.migrate import prepare_database
from pfm.errors import Problem


def add_settings(connection: sqlite3.Connection, start: int, count: int) -> None:
    connection.execute("BEGIN")
    values = [(f"setting {n}", "1", "2026-01-01T00:00:00Z") for n in range(start, start + count)]
    connection.executemany("INSERT INTO app_settings VALUES (?, ?, ?)", values)
    connection.execute("COMMIT")


def test_the_newest_entries_are_included(settings: Settings) -> None:
    prepare_database(settings)
    with closing(connect_file(settings.database)) as open_connection:
        open_connection.execute("PRAGMA wal_autocheckpoint = 0")
        add_settings(open_connection, 0, 100)
        path = make_safety_copy(settings.database, settings.safety, "update")
        # The danger this avoids: an ordinary copy of the file misses everything still in the side file.
        plain = settings.data / "plain.sqlite3"
        shutil.copyfile(settings.database, plain)
        with closing(connect_file(plain)) as copy:
            assert row_counts(copy)["app_settings"] == 0
    with closing(connect_file(path)) as copy:
        assert row_counts(copy)["app_settings"] == 100
    assert [file.name for file in settings.safety.iterdir()] == [path.name]


def test_only_the_newest_are_kept(settings: Settings) -> None:
    prepare_database(settings)
    settings.safety.mkdir()
    note = settings.safety / "pfm-my own file.sqlite3"
    note.write_text("not ours", encoding="utf-8")
    made = [make_safety_copy(settings.database, settings.safety, "update") for _ in range(KEEP + 3)]
    assert [copy.path for copy in list_safety_copies(settings.safety)] == made[:2:-1]
    assert note.exists()


def test_a_wrong_clock_does_not_change_the_order(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise a clock that was set back would make the newest copy look like the oldest, and delete it at once."""
    prepare_database(settings)

    class Clock(datetime):
        year_now = 2099

        @classmethod
        def now(cls, tz=None):
            return datetime(cls.year_now, 1, 1, tzinfo=tz)

    monkeypatch.setattr(safety, "datetime", Clock)
    for _ in range(KEEP):
        make_safety_copy(settings.database, settings.safety, "update")
    Clock.year_now = 2026
    before = make_safety_copy(settings.database, settings.safety, "update")
    after = make_safety_copy(settings.database, settings.safety, "migration")
    assert [copy.path for copy in list_safety_copies(settings.safety)][:2] == [after, before]
    assert before.exists()
    assert after.exists()


def test_an_incomplete_copy_is_not_accepted(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_database(settings)
    with closing(connect_file(settings.database)) as connection:
        add_settings(connection, 0, 10)
    real = safety.copy_database

    def lossy(source, target):
        real(source, target)
        with closing(sqlite3.connect(target)) as connection, connection:
            connection.execute("DELETE FROM app_settings WHERE key = 'setting 5'")

    monkeypatch.setattr(safety, "copy_database", lossy)
    with pytest.raises(Problem) as problem:
        make_safety_copy(settings.database, settings.safety, "update")
    assert problem.value.code == "safety_copy_failed"
    assert list(settings.safety.iterdir()) == []
