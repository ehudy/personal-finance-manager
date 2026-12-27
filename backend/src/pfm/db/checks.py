"""Questions about a database file: whose it is, whether it is healthy, what it contains."""

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from pfm.db.connection import APPLICATION_ID, connect_file, damaged
from pfm.errors import Problem


@dataclass(frozen=True)
class Identity:
    uuid: str
    environment: str
    revision: str
    last_app_version: str


def integrity_problems(connection: sqlite3.Connection) -> list[str]:
    """Damage and broken links. The texts name tables, never values."""
    problems = [str(row[0]) for row in connection.execute("PRAGMA integrity_check(20)") if row[0] != "ok"]
    problems += [
        f"broken link from {row[0]} to {row[2]}" for row in connection.execute("PRAGMA foreign_key_check").fetchmany(20)
    ]
    return problems


def _tables(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name"
    )
    return [row[0] for row in rows]


def row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    counts = {}
    for name in _tables(connection):
        counts[name] = connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]  # noqa: S608
    return counts


class Contents(BaseModel):
    """What two databases must have in common if one is a copy of the other. The sums include the recycle bin."""

    rows: dict[str, int]  # of every table
    sums: list[tuple[int, int, int]]  # of every internal account: its number, in its currency, in the base currency
    highest_numbers: dict[str, int]  # ever given to a record, so that no number is used twice

    @property
    def last_transaction(self) -> int:
        return self.highest_numbers.get("transactions", 0)


def contents_of(connection: sqlite3.Connection) -> Contents:
    sums = connection.execute("""
        SELECT ledger_account_id, sum(amount_minor), coalesce(sum(base_amount_minor), 0) FROM postings
        GROUP BY ledger_account_id ORDER BY ledger_account_id""").fetchall()
    numbers = dict(connection.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name").fetchall())
    return Contents(rows=row_counts(connection), sums=sums, highest_numbers=numbers)


def schema_of(connection: sqlite3.Connection) -> dict[str, str]:
    """Every table, index, trigger and view, written in one standard way so that two can be compared.

    Without the tables of SQLite itself. Another program may have added some, for example with ANALYZE.
    """
    result = {}
    own = "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'"
    for kind, name, sql in connection.execute(own):
        text = re.sub(r"--[^\n]*", " ", sql)
        text = re.sub(r'"(\w+)"', r"\1", text)
        text = re.sub(r"\s+", " ", text)
        result[f"{kind} {name}"] = re.sub(r"\s*([(),])\s*", r"\1", text).strip()
    return result


def read_identity(path: Path) -> Identity:
    """Whose database this is. Refuses files that are damaged or belong to another program."""
    try:
        connection = connect_file(path)
    except sqlite3.OperationalError:
        raise Problem("database_unreadable", "The database cannot be opened.", f"Check {path}") from None
    except sqlite3.DatabaseError:
        raise damaged() from None
    try:
        if connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise Problem(
                "foreign_database",
                "The database file belongs to another program.",
                f"Nothing was changed. In {path.parent}, move every file whose name begins with {path.name}"
                " to another folder, then start again.",
            )
        row = connection.execute("SELECT database_uuid, environment, last_app_version FROM database_info").fetchone()
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        if row is None or revision is None:
            raise sqlite3.DatabaseError("incomplete")
        return Identity(uuid=row[0], environment=row[1], last_app_version=row[2], revision=revision[0])
    except sqlite3.DatabaseError:
        raise damaged() from None
    finally:
        connection.close()
