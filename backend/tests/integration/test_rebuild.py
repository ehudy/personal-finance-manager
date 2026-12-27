"""rebuild_table on the complete planned schema: 34 tables with their links, triggers, indexes and view."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from pfm.db.checks import integrity_problems, row_counts, schema_of
from pfm.db.connection import connect_file
from pfm.db.rebuild import rebuild_table

PLANNED = Path(__file__).parents[3] / "docs" / "schema" / "proposed_schema.sql"
AT = "2026-01-01T00:00:00Z"


@pytest.fixture
def planned(home: Path):
    with closing(connect_file(home / "planned.sqlite3", create=True)) as connection:
        connection.executescript(f"BEGIN; {PLANNED.read_text(encoding='utf-8')}; COMMIT;")
        connection.execute("INSERT INTO currencies (code, name, symbol, minor_digits) VALUES ('ILS', 'Shekel', '₪', 2)")
        for _ in range(2):
            new_ledger_account(connection)
        for number in range(1, 11):
            save(connection, number, 100 * number)
        yield connection


def new_ledger_account(connection: sqlite3.Connection) -> int | None:
    return connection.execute(
        "INSERT INTO ledger_accounts (ledger_class, role, currency_code, created_at)"
        " VALUES ('asset', 'account', 'ILS', ?)",
        (AT,),
    ).lastrowid


def save(connection: sqlite3.Connection, number: int, amount: int, other: int | None = None) -> None:
    connection.execute(
        "INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at)"
        " VALUES (?, 'ordinary', '2026-01-05', ?, ?, ?)",
        (number, f"request {number}", AT, AT),
    )
    for line, (ledger, value) in enumerate([(1, amount), (2, -amount if other is None else other)], 1):
        connection.execute(
            "INSERT INTO postings (transaction_id, line_no, ledger_account_id, currency_code, amount_minor)"
            " VALUES (?, ?, ?, 'ILS', ?)",
            (number, line, ledger, value),
        )
    connection.execute("UPDATE transactions SET is_posted = 1 WHERE id = ?", (number,))


def balance(connection: sqlite3.Connection) -> tuple[int, int]:
    return connection.execute(
        "SELECT count(*), sum(amount_minor) FROM active_postings WHERE ledger_account_id = 1"
    ).fetchone()


def add_rule(planned: sqlite3.Connection, table: str) -> None:
    """Rebuild a table with its present definition plus one more rule, as a migration would."""
    sql = planned.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
    head = sql.rpartition(") STRICT")[0].replace(f"CREATE TABLE {table}", "CREATE TABLE {table}", 1)
    planned.execute("PRAGMA foreign_keys = OFF")
    engine = create_engine("sqlite://", creator=lambda: planned, poolclass=StaticPool)
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        rebuild_table(connection, table, head + ",\n CONSTRAINT ck_new CHECK (id > 0)) STRICT")
        connection.commit()
    planned.execute("PRAGMA foreign_keys = ON")


@pytest.mark.parametrize("table", ["transactions", "postings", "ledger_accounts"])
def test_nothing_is_lost(planned: sqlite3.Connection, table: str) -> None:
    schema, counts = schema_of(planned), row_counts(planned)
    assert (len(counts), balance(planned)) == (34, (10, 5500))
    add_rule(planned, table)

    after = schema_of(planned)
    assert "ck_new" in after[f"table {table}"]
    assert after[f"table {table}"].endswith("STRICT")
    after[f"table {table}"] = after[f"table {table}"].replace(",CONSTRAINT ck_new CHECK(id > 0)", "")
    assert after == schema
    assert (row_counts(planned), balance(planned)) == (counts, (10, 5500))
    assert integrity_problems(planned) == []

    # The rules still work, they are not only written down.
    with pytest.raises(sqlite3.IntegrityError, match="does not balance"):
        save(planned, 50, 100, other=-99)
    with pytest.raises(sqlite3.IntegrityError, match="is posted"):
        planned.execute("UPDATE postings SET amount_minor = 1 WHERE transaction_id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="cannot store REAL"):
        planned.execute("INSERT INTO postings VALUES (99, 50, 3, 1, 'ILS', 1.5, NULL, NULL, 'none')")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        planned.execute("INSERT INTO postings VALUES (99, 12345, 1, 1, 'ILS', 1, NULL, NULL, 'none')")


def test_identifiers_of_deleted_rows_are_not_used_again(planned: sqlite3.Connection) -> None:
    assert new_ledger_account(planned) == 3
    planned.execute("DELETE FROM ledger_accounts WHERE id = 3")
    add_rule(planned, "ledger_accounts")
    assert new_ledger_account(planned) == 4


def test_a_table_may_refer_to_itself(home: Path) -> None:
    """As categories, accounts and lots do."""
    create = """CREATE TABLE {table} (
        id INTEGER PRIMARY KEY, parent_id INTEGER, note TEXT NOT NULL,
        CONSTRAINT fk_tree_parent FOREIGN KEY (parent_id) REFERENCES {table} (id)) STRICT"""
    with closing(connect_file(home / "tree.sqlite3", create=True, foreign_keys=False)) as tree:
        tree.execute(create.replace("{table}", "tree").replace(" note TEXT NOT NULL,", ""))
        tree.execute("INSERT INTO tree VALUES (1, NULL), (2, 1)")
        engine = create_engine("sqlite://", creator=lambda: tree, poolclass=StaticPool)
        with engine.connect() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            rebuild_table(connection, "tree", create, {"note": "'none'"})
            connection.commit()
        tree.execute("PRAGMA foreign_keys = ON")
        assert schema_of(tree).keys() == {"table tree"}
        assert "REFERENCES tree(id)" in schema_of(tree)["table tree"]
        tree.execute("INSERT INTO tree VALUES (3, 2, 'new')")
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            tree.execute("INSERT INTO tree VALUES (4, 99, 'new')")
        assert integrity_problems(tree) == []


def test_it_refuses_to_run_with_links_switched_on(planned: sqlite3.Connection) -> None:
    engine = create_engine("sqlite://", creator=lambda: planned, poolclass=StaticPool)
    with engine.connect() as connection, pytest.raises(RuntimeError):
        rebuild_table(connection, "postings", "CREATE TABLE {table} (id INTEGER) STRICT")
