"""Trouble with the disk while the application is running."""

import shutil
import sqlite3
import sys
from contextlib import closing

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from conftest import serve
from household import Household
from pfm.accounts import AccountChange
from pfm.db.connection import Database, _explained, connect_file
from pfm.errors import Problem


def test_nothing_is_half_saved_when_the_disk_is_full(household, monkeypatch: pytest.MonkeyPatch) -> None:
    """SQLite itself reports that there is no more room, at a different moment each time."""
    household.open_account("Before", opening_balance="1.00")
    pages = household.rows("PRAGMA page_count")[0][0]
    household.database.close()  # the next connections begin with the limit
    real_connect, limit = connect_file, [0]

    def with_limit(*arguments, **options):
        connection = real_connect(*arguments, **options)
        connection.execute(f"PRAGMA max_page_count = {limit[0]}")
        return connection

    monkeypatch.setattr("pfm.db.connection.connect_file", with_limit)
    refused = 0
    for limit[0] in range(pages, pages + 3):
        household.database.close()
        for number in range(200):
            before = household.rows("SELECT count(*) FROM accounts")
            try:
                household.open_account(f"Account {limit[0]}-{number}", comments="x" * 3000, opening_balance="5.00")
            except Problem as problem:
                assert (problem.code, problem.status) == ("disk_full", 507)
                assert "Nothing was saved" in problem.advice
                assert household.rows("SELECT count(*) FROM accounts") == before
                assert household.problems() == []
                refused += 1
                break
    assert refused == 3
    limit[0] = 10**6
    household.database.close()
    household.open_account("Afterwards", opening_balance="2.00")


@pytest.mark.parametrize(
    ("name", "free", "code"),
    [
        ("SQLITE_FULL", 10**9, "disk_full"),
        ("SQLITE_IOERR_WRITE", 1000, "disk_full"),
        ("SQLITE_IOERR_FSYNC", 10**9, "database_unavailable"),
        ("SQLITE_BUSY", 10**9, "database_in_use"),
        ("SQLITE_BUSY_SNAPSHOT", 10**9, "database_in_use"),
        ("SQLITE_READONLY_DBMOVED", 10**9, "database_unavailable"),
        ("SQLITE_CANTOPEN", 10**9, "database_unavailable"),
        ("SQLITE_IOERR_WRITE", None, "database_unavailable"),  # the disk is not there at all
        ("SQLITE_CORRUPT", 10**9, "database_damaged"),
        ("SQLITE_NOTADB", 10**9, "database_damaged"),
        ("SQLITE_CONSTRAINT_UNIQUE", 10**9, None),
        ("SQLITE_ERROR", 10**9, None),
    ],
)
def test_every_kind_of_trouble_is_explained(tmp_path, monkeypatch, name: str, free: int | None, code: str) -> None:
    if free is not None:
        monkeypatch.setattr(shutil, "disk_usage", lambda _: type("Usage", (), {"free": free}))
    error = sqlite3.OperationalError("fictional")
    error.sqlite_errorcode, error.sqlite_errorname = getattr(sqlite3, name), name
    problem = _explained(error, tmp_path / "disconnected disk" / "pfm.sqlite3")
    assert (problem.code if problem else None) == code


def test_another_program_that_writes_is_noticed(household, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pfm.db.connection._SETTINGS", ("PRAGMA busy_timeout = 50",))
    with closing(connect_file(household.database.path)) as other:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(Problem) as problem:
            household.open_account()
        assert (problem.value.code, problem.value.status) == ("database_in_use", 503)
        other.execute("ROLLBACK")
    household.open_account()


@pytest.mark.skipif(sys.platform == "win32", reason="needs file permissions that Windows does not have")
def test_a_data_folder_that_became_read_only(database: Database) -> None:
    database.path.chmod(0o400)
    try:
        with pytest.raises(Problem) as problem, database.write() as session:
            session.execute(text("DELETE FROM app_settings"))
        assert problem.value.code == "database_unavailable"
    finally:
        database.path.chmod(0o600)


@pytest.mark.parametrize("table", ["accounts", "transactions", "postings", "sqlite_schema"])
def test_damage_is_explained_and_nothing_is_saved(home, table: str) -> None:
    """A failing disk overwrote one page of the file while the application is running."""
    with serve(home) as running:
        household, session = Household(running.database), running.session()
        bank = household.account(household.open_account(opening_balance="100.00"))
        with closing(connect_file(running.database.path)) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            pages = dict(connection.execute("SELECT name, rootpage FROM sqlite_schema WHERE type = 'table'"))
            size = connection.execute("PRAGMA page_size").fetchone()[0]
        running.database.close()  # the next request reads the file again
        with running.database.path.open("r+b") as file:
            file.seek((pages.get(table, 1) - 1) * size + (0 if table in pages else 100))
            file.write(b"\xff" * 500)

        change = bank.model_dump(mode="json", include=set(AccountChange.model_fields)) | {"opening_balance": "5.00"}
        for method, path, body in (("POST", "check", None), ("PUT", f"accounts/{bank.id}", change)):
            answer = running.page(method, f"/api/{path}", body, session=session)
            assert (answer.status, answer.code) == (500, "database_damaged"), answer.body
            assert "explains the recovery" in answer.json["advice"]


def test_a_mistake_of_ours_is_not_blamed_on_the_disk(database: Database) -> None:
    with pytest.raises(OperationalError), database.read() as session:
        session.execute(text("SELECT * FROM missing"))
