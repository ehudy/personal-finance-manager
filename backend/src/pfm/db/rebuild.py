"""Changing the rules of an existing table.

SQLite can change most rules of a table only by building a new one and copying the rows. That
silently drops the table's indexes and triggers, and forgets the highest identifier ever used, so
that the identifier of a deleted row could be given out again. This function keeps all of them.
Procedure: https://sqlite.org/lang_altertable.html#otheralter
"""

from collections.abc import Mapping

from sqlalchemy import Connection, text


def rebuild_table(connection: Connection, table: str, create_sql: str, values: Mapping[str, str] | None = None) -> None:
    """Replace `table` by a new definition.

    `create_sql` uses `{table}` wherever the name belongs. Columns with the same name are copied.
    `values` gives an SQL expression for new or changed columns.
    """
    run = connection.exec_driver_sql
    if run("PRAGMA foreign_keys").scalar():
        raise RuntimeError("rebuild_table needs foreign_keys = OFF, as in a migration")
    dependents = [
        row[0]
        for row in run(
            "SELECT sql FROM sqlite_master WHERE tbl_name = ? AND type IN ('index', 'trigger') AND sql IS NOT NULL",
            (table,),
        )
    ]
    has_counter = run("SELECT count(*) FROM sqlite_master WHERE name = 'sqlite_sequence'").scalar()
    highest = run("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).scalar() if has_counter else None
    temporary = f"{table}__new"
    # Only the new table itself has the temporary name. Its links to itself already need the final one.
    beginning, _, definition = create_sql.partition("{table}")
    run(beginning + temporary + definition.replace("{table}", table))

    def columns(name: str) -> list[str]:
        return [row[0] for row in connection.execute(text("SELECT name FROM pragma_table_info(:t)"), {"t": name})]

    expressions = {name: f'"{name}"' for name in columns(table)} | dict(values or {})
    target = [name for name in columns(temporary) if name in expressions]
    names = ", ".join(f'"{name}"' for name in target)
    sources = ", ".join(expressions[name] for name in target)
    run(f'INSERT INTO "{temporary}" ({names}) SELECT {sources} FROM "{table}"')  # noqa: S608

    # Without this setting, SQLite checks views and triggers while the table is briefly missing, and fails.
    run("PRAGMA legacy_alter_table = ON")
    try:
        run(f'DROP TABLE "{table}"')
        run(f'ALTER TABLE "{temporary}" RENAME TO "{table}"')
    finally:
        run("PRAGMA legacy_alter_table = OFF")
    for sql in dependents:
        run(sql)
    if highest is not None:
        run("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
        run("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (table, highest))
