"""Updating a database that contains data, and everything that can go wrong with it."""

import gc
import shutil
from contextlib import closing
from pathlib import Path

import pytest

from pfm.backup.files import Kind, write_backup
from pfm.backup.safety import list_safety_copies
from pfm.backup.service import Backups
from pfm.config import Environment, Settings
from pfm.db.checks import integrity_problems, read_identity, row_counts, schema_of
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import MIGRATIONS, expected_schema, newest_revision, prepare_database
from pfm.errors import Problem
from pfm.ledger import accounting_problems

NEWEST = newest_revision()
HEADER = f'''"""Only for tests"""
from alembic import op
from pfm.db.rebuild import rebuild_table
revision = "9999"
down_revision = "{NEWEST}"
def upgrade() -> None:
'''
REBUILD = '''
    op.execute("CREATE INDEX ix_app_settings_updated ON app_settings (updated_at)")
    op.execute("""CREATE TRIGGER trg_app_settings_key BEFORE UPDATE OF key ON app_settings
                  BEGIN SELECT RAISE(ABORT, 'the name of a setting is fixed'); END""")
    rebuild_table(op.get_bind(), "app_settings", """
        CREATE TABLE {table} (
          key         TEXT PRIMARY KEY NOT NULL,
          value_json  TEXT NOT NULL,
          updated_at  TEXT NOT NULL,
          note        TEXT NOT NULL,
          CONSTRAINT ck_app_settings_json CHECK (json_valid(value_json)),
          CONSTRAINT ck_app_settings_key CHECK (key <> '')
        ) STRICT""", {"note": "'none'"})
'''


@pytest.fixture
def filled(settings: Settings) -> Settings:
    """A database of the current version that contains data."""
    prepare_database(settings)
    with closing(connect_file(settings.database)) as connection:
        rows = [(f"setting {n}", f'"{n}"', "2026-01-01T00:00:00Z") for n in range(500)]
        connection.execute("BEGIN")
        connection.executemany("INSERT INTO app_settings VALUES (?, ?, ?)", rows)
        connection.execute("COMMIT")
    return settings


def next_version(tmp_path: Path, body: str) -> Path:
    """The real migrations plus one more, as a future version of the application would have."""
    folder = tmp_path / "next version 100%"
    shutil.copytree(MIGRATIONS, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "versions" / "9999_test.py").write_text(HEADER + body, encoding="utf-8")
    return folder


def rows(settings: Settings) -> list[tuple[str, str]]:
    with closing(connect_file(settings.database)) as connection:
        return connection.execute("SELECT key, value_json FROM app_settings ORDER BY key").fetchall()


def test_an_update_keeps_all_data_and_rules(filled: Settings, tmp_path: Path) -> None:
    before, identity = rows(filled), read_identity(filled.database)
    folder = next_version(tmp_path, REBUILD)
    stages: list[str] = []
    result = prepare_database(filled, folder=folder, progress=stages.append)
    assert (result.migrated_from, stages) == (NEWEST, ["migrating"])
    after = read_identity(filled.database)
    assert (after.revision, after.uuid) == ("9999", identity.uuid)
    assert rows(filled) == before
    with closing(connect_file(filled.database)) as connection:
        schema = schema_of(connection)
        assert schema == expected_schema(folder)
        assert "ck_app_settings_key" in schema["table app_settings"]
        assert schema["table app_settings"].endswith("STRICT")
        assert {"index ix_app_settings_updated", "trigger trg_app_settings_key"} <= set(schema)
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"

    assert result.safety_copy is not None
    with closing(connect_file(result.safety_copy)) as copy:
        assert row_counts(copy)["app_settings"] == 500
        assert copy.execute("SELECT version_num FROM alembic_version").fetchone()[0] == NEWEST
    assert prepare_database(filled, folder=folder).migrated_from is None


def only_until(tmp_path: Path, revision: str) -> Path:
    """The migrations that an earlier version of the application had."""
    folder = tmp_path / f"version {revision}"
    shutil.copytree(MIGRATIONS, folder, ignore=shutil.ignore_patterns("__pycache__"))
    for file in (folder / "versions").glob("*.py"):
        if file.name[:4] > revision:
            file.unlink()
    return folder


NOW = "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'"
# Data that a user of each version could have. A new table needs data here in the version after it.
DATA = {
    "0001": ["INSERT INTO app_settings VALUES ('example', '\"דוגמה\"', '2026-01-01T00:00:00Z')"],
    "0002": [
        """INSERT INTO ledger_accounts (id, ledger_class, role, currency_code, created_at) VALUES
           (2, 'asset', 'account', 'ILS', ''), (3, 'liability', 'account', 'USD', ''),
           (4, 'asset', 'account', 'ILS', ''), (5, 'asset', 'holdings', NULL, ''),
           (6, 'expense', 'category', NULL, ''), (7, 'expense', 'category', NULL, '')""",
        f"""INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at) VALUES
           (1, 'opening_balance', '2026-01-01', 'opening-1', {NOW}),
           (2, 'opening_balance', '2026-01-05', 'opening-2', {NOW}),
           (3, 'opening_balance', '2026-01-05', 'opening-3', {NOW})""",
        """INSERT INTO postings
           (transaction_id, line_no, ledger_account_id, currency_code, amount_minor, base_amount_minor) VALUES
           (1, 1, 2, 'ILS', 500000, 500000), (1, 2, 1, 'ILS', -500000, -500000),
           (2, 1, 3, 'USD', -4200, NULL), (2, 2, 1, 'USD', 4200, NULL),
           (3, 1, 4, 'ILS', 0, 0), (3, 2, 1, 'ILS', 0, 0)""",
        "UPDATE transactions SET is_posted = 1",
        f"INSERT INTO account_subtypes VALUES (1, 1, 'Checking', 1, 1, {NOW})",
        f"""INSERT INTO accounts (id, name, account_type_id, account_subtype_id, currency_code, comments, is_archived,
           ledger_account_id, opening_transaction_id, holdings_ledger_id, cash_mode, created_at, updated_at) VALUES
           (1, 'Bank A', 1, 1, 'ILS', 'שורה', 0, 2, 1, NULL, NULL, {NOW}),
           (2, 'Card', 5, NULL, 'USD', NULL, 1, 3, 2, NULL, NULL, {NOW}),
           (3, 'Broker', 6, NULL, 'ILS', NULL, 0, 4, 3, 5, 'internal', {NOW})""",
        f"""INSERT INTO categories (id, level, parent_id, kind, name, ledger_account_id, created_at, updated_at) VALUES
           (1, 1, NULL, 'expense', 'Food', 6, {NOW}), (2, 2, 1, 'expense', 'Groceries', 7, {NOW})""",
        f"INSERT INTO payees VALUES (1, 'Corner Shop', 'corner shop', 1, 2, {NOW})",
        "INSERT INTO payee_aliases VALUES (1, 1, 'Corner Shop Ltd', 'corner shop ltd', '2026-01-01T00:00:00Z')",
        "INSERT INTO app_settings VALUES ('show_archived', 'true', '2026-01-01T00:00:00Z')",
    ],
}
DATA["0003"] = [
    *DATA["0002"],
    "INSERT INTO register_preferences VALUES (1, '{\"order\": []}', '2026-01-01T00:00:00Z')",
    f"INSERT INTO drafts VALUES ('1', 1, NULL, '{{}}', {NOW})",
]
DATA["0004"] = [
    "UPDATE ledger_accounts SET id = id + 100 WHERE id > 1",  # makes room for the others
    *DATA["0003"],
    "INSERT INTO exchange_rates VALUES (1, 'USD', 'ILS', '2026-01-01', 36500000000, 'manual', '2026-01-01T00:00:00Z')",
    "INSERT INTO transaction_rates VALUES (2, 'USD', 'ILS', 36500000000, '2026-01-01', 'manual')",
]
DATA["0005"] = [
    *DATA["0004"],
    f"INSERT INTO backup_history VALUES (1, 'full', 'a.zip', 9, '{'0' * 64}', '0.5', '0005', 3, '2026-01-01')",
]
DATA["0006"] = [
    *DATA["0005"],
    f"""INSERT INTO securities (id, name, symbol, currency_code, security_type, quote_divisor, created_at, updated_at)
       VALUES (1, 'Alpha', 'ALF', 'ILS', 'stock', 100, {NOW})""",
    f"""INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at) VALUES
       (4, 'buy', '2026-02-01', 'buy-1', {NOW})""",
    """INSERT INTO postings
       (transaction_id, line_no, ledger_account_id, currency_code, amount_minor, base_amount_minor) VALUES
       (4, 1, 4, 'ILS', -1000, -1000), (4, 2, 5, 'ILS', 1000, 1000)""",
    "UPDATE transactions SET is_posted = 1 WHERE id = 4",
    """INSERT INTO security_transactions (transaction_id, account_id, security_id, quantity_e8, price_e8, gross_minor)
       VALUES (4, 3, 1, 1000000000, 10000000000, 1000)""",
    "INSERT INTO security_lots VALUES (1, 3, 1, '2026-02-01', 4, NULL)",
    "INSERT INTO lot_movements VALUES (1, 1, 4, 'open', 1000000000, 1000, NULL)",
    "INSERT INTO security_prices VALUES (1, 1, '2026-02-01', 10000000000, 'trade', '2026-02-01T00:00:00Z')",
]
DATA["0007"] = [
    *DATA["0006"],
    """INSERT INTO ledger_accounts (id, ledger_class, role, currency_code, created_at)
       VALUES (20, 'asset', 'account', 'ILS', '')""",
    f"""INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at) VALUES
       (5, 'opening_balance', '2026-01-01', 'opening-5', {NOW}), (6, 'valuation', '2026-02-01', 'value-1', {NOW})""",
    """INSERT INTO postings
       (transaction_id, line_no, ledger_account_id, currency_code, amount_minor, base_amount_minor)
       SELECT 5, 1, 20, 'ILS', 700, 700 UNION ALL SELECT 5, 2, 1, 'ILS', -700, -700
       UNION ALL SELECT 6, 1, 20, 'ILS', 200, 200
       UNION ALL SELECT 6, 2, id, 'ILS', -200, -200 FROM ledger_accounts WHERE system_code = 'valuation_changes'""",
    "UPDATE transactions SET is_posted = 1 WHERE id > 4",
    f"""INSERT INTO accounts (id, name, account_type_id, currency_code, ledger_account_id, opening_transaction_id,
       created_at, updated_at) VALUES (4, 'Fund', 7, 'ILS', 20, 5, {NOW})""",
    "INSERT INTO asset_valuations VALUES (6, 4, 900)",
]
DATA["0008"] = [
    *DATA["0007"],
    """INSERT INTO reconciliations (id, account_id, statement_start, statement_end, opening_balance_minor,
       closing_balance_minor, status, created_at, updated_at)
       VALUES (1, 1, '2026-01-01', '2026-01-31', 500000, 500000, 'in_progress', '', '')""",
    "INSERT INTO import_mappings (id, name, config_json, created_at, updated_at) VALUES (1, 'Bank', '{}', '', '')",
]
DATA["0009"] = [
    *DATA["0008"],
    """INSERT INTO schedules (id, account_id, amount_minor, is_variable, is_automatic, frequency_unit,
       frequency_interval, start_date, processed_until, created_at, updated_at)
       VALUES (1, 1, -450000, 0, 1, 'month', 1, '2026-01-31', '2026-02-28', '', '')""",
    "INSERT INTO schedule_lines (schedule_id, line_no, category_id, amount_minor) VALUES (1, 1, 1, -450000)",
    "INSERT INTO schedule_occurrences (schedule_id, due_date, status) VALUES (1, '2026-01-31', 'skipped')",
]
DATA["0010"] = [
    *DATA["0009"],
    "INSERT INTO budgets (id, budget_year, currency_code, created_at, updated_at) VALUES (1, 2026, 'ILS', '', '')",
    """INSERT INTO budget_lines (id, budget_id, category_id, period_unit, created_at, updated_at)
       VALUES (1, 1, 1, 'month', '', '')""",
    "INSERT INTO budget_amounts VALUES (1, 1, 150000)",
]
DATA["0011"] = DATA["0010"]
DATA["0012"] = DATA["0011"]
DATA["0013"] = DATA["0012"]
EARLIER = sorted(file.name[:4] for file in (MIGRATIONS / "versions").glob("*.py"))[:-1]


@pytest.mark.parametrize("revision", EARLIER)
def test_a_database_of_every_earlier_version_can_be_updated(settings: Settings, tmp_path: Path, revision: str) -> None:
    prepare_database(settings, folder=only_until(tmp_path, revision))
    identity = read_identity(settings.database)
    assert identity.revision == revision
    with closing(connect_file(settings.database)) as connection:
        for statement in DATA[revision]:
            connection.execute(statement)
        filled = [name for name, count in row_counts(connection).items() if count]
        assert integrity_problems(connection) == []
        before = {name: connection.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() for name in filled}
    assert prepare_database(settings).migrated_from == revision
    after = read_identity(settings.database)
    assert (after.uuid, after.environment, after.revision) == (identity.uuid, "test", NEWEST)
    with closing(connect_file(settings.database)) as connection:
        assert schema_of(connection) == expected_schema()
        assert integrity_problems(connection) + accounting_problems(connection) == []
        for name in set(filled) - {"alembic_version", "database_info"}:
            now = connection.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
            if name == "ledger_accounts":  # later versions add internal ones
                known = {row[0] for row in before[name]}
                now = [row for row in now if row[0] in known or "system" not in row]
            earlier_columns = len(before[name][0])  # later versions add some at the end
            assert [row[:earlier_columns] for row in now] == before[name]


@pytest.mark.parametrize("kind", ["full", "portable"])
@pytest.mark.parametrize("revision", [one for one in EARLIER if one >= "0005"])
def test_a_backup_of_every_earlier_version_can_be_restored(
    settings: Settings, tmp_path: Path, revision: str, kind: Kind
) -> None:
    """Backups exist since 0005. The file is written with the database of that version."""
    old = Settings(Environment.TEST, tmp_path / "old", tmp_path / "old", 0)
    old.create_folders()
    prepare_database(old, folder=only_until(tmp_path, revision))
    with closing(connect_file(old.database)) as connection:
        for statement in DATA[revision]:
            connection.execute(statement)
        names = ("transactions", "postings", "accounts", "categories", "payees", "exchange_rates")
        before = {name: connection.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in names}
    file = tmp_path / f"PFM-2026-01-01-1200-{kind}.zip"
    write_backup(old.database, file, kind, "2026-01-01T12:00:00Z")
    prepare_database(settings)
    with closing(Database(settings.database)) as database:
        backups = Backups(settings, database)
        backups.restore(backups.open(file).id)
    with closing(connect_file(settings.database)) as connection:
        assert integrity_problems(connection) + accounting_problems(connection) == []
        for name, records in before.items():
            assert connection.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() == records


def test_a_migration_that_breaks_an_accounting_rule_is_undone(filled: Settings, tmp_path: Path) -> None:
    body = """
    op.execute("INSERT INTO ledger_accounts (ledger_class, role, created_at) VALUES ('expense', 'category', '')")
"""
    with pytest.raises(Problem) as problem:
        prepare_database(filled, folder=next_version(tmp_path, body))
    assert problem.value.code == "migration_failed"
    assert "belongs to nothing" in str(problem.value.__cause__)


def test_the_log_says_why_an_update_was_refused(
    filled: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Without the reason, nobody could repair it, and every further attempt would fail in the same way."""
    body = """
    op.execute("DELETE FROM app_settings WHERE key = 'setting 3'")
    if op.get_bind().exec_driver_sql("SELECT count(*) FROM app_settings").scalar():
        op.execute("CREATE TABLE unexpected (x INTEGER) STRICT")
"""
    with pytest.raises(Problem):
        prepare_database(filled, folder=next_version(tmp_path, body))
    assert caplog.messages == [
        "the migrated copy did not pass the checks:"
        " rows of app_settings are missing; table unexpected is not as expected"
    ]


def test_the_statistics_of_another_program_do_not_prevent_an_update(filled: Settings, tmp_path: Path) -> None:
    with closing(connect_file(filled.database)) as connection:
        connection.execute("ANALYZE")
        assert connection.execute("SELECT count(*) FROM sqlite_stat1").fetchone()[0] > 0
    assert prepare_database(filled, folder=next_version(tmp_path, REBUILD)).migrated_from == NEWEST


@pytest.mark.parametrize(
    "body",
    [
        "    op.execute('CREATE TABLE half (x INTEGER) STRICT')\n    raise RuntimeError('fictional failure')\n",
        "    op.execute('DELETE FROM app_settings WHERE key > \"setting 3\"')\n",
        "    op.execute('CREATE TABLE a (x INTEGER) STRICT')\n    op.execute('THIS IS NOT SQL')\n",
        "    if op.get_bind().exec_driver_sql('SELECT count(*) FROM app_settings').scalar():\n"
        "        op.execute('CREATE TABLE only_sometimes (x INTEGER) STRICT')\n",
        "    rows = op.get_bind().exec_driver_sql('SELECT key FROM app_settings')\n"
        "    raise RuntimeError(f'fictional failure after {rows.fetchone()}')\n",
    ],
    ids=["stops halfway", "loses rows", "wrong SQL", "unexpected result", "fails while reading"],
)
def test_a_failed_update_never_touches_the_original(filled: Settings, tmp_path: Path, body: str) -> None:
    original = filled.database.read_bytes()
    with pytest.raises(Problem) as problem:
        prepare_database(filled, folder=next_version(tmp_path, body))
    assert problem.value.code == "migration_failed"
    assert filled.database.read_bytes() == original
    assert len(list_safety_copies(filled.safety)) == 1
    # The error may still hold the unfinished copy. A new start is a new process, and deletes it.
    del problem
    gc.collect()
    prepare_database(filled)
    assert sorted(file.name for file in filled.data.glob("pfm.sqlite3*")) == ["pfm.sqlite3"]
    assert len(rows(filled)) == 500


def test_a_leftover_of_an_interrupted_update_does_no_harm(filled: Settings, tmp_path: Path) -> None:
    for name in ("pfm.sqlite3.migrating", "pfm.sqlite3.migrating-wal", "pfm.sqlite3.migrating-journal"):
        filled.database.with_name(name).write_bytes(b"unfinished" * 1000)
    filled.safety.mkdir()
    for name in (
        "pfm-000001-20260101T000000Z-migration.partial",
        "pfm-000001-20260101T000000Z-migration.partial-journal",
    ):
        (filled.safety / name).write_bytes(b"unfinished" * 1000)
    prepare_database(filled, folder=next_version(tmp_path, REBUILD))
    assert len(rows(filled)) == 500
    assert not list(filled.data.glob("*.migrating*"))
    assert not list(filled.safety.glob("*.partial*"))


def test_a_newer_database_is_refused(filled: Settings, tmp_path: Path) -> None:
    prepare_database(filled, folder=next_version(tmp_path, REBUILD))
    before = filled.database.read_bytes()
    with pytest.raises(Problem) as problem:
        prepare_database(filled)
    assert problem.value.code == "newer_database"
    assert filled.database.read_bytes() == before


def test_a_database_open_in_another_program_is_not_replaced(filled: Settings, tmp_path: Path) -> None:
    with closing(connect_file(filled.database)) as other:
        other.execute("PRAGMA busy_timeout = 0")
        other.execute("BEGIN")
        other.execute("SELECT count(*) FROM app_settings").fetchone()
        with pytest.raises(Problem) as problem:
            prepare_database(filled, folder=next_version(tmp_path, REBUILD))
        assert problem.value.code == "database_in_use"
        assert other.execute("SELECT count(*) FROM app_settings").fetchone()[0] == 500
    assert read_identity(filled.database).revision == NEWEST
    assert not list(filled.data.glob("*.migrating*"))
    assert prepare_database(filled, folder=next_version(tmp_path / "again", REBUILD)).migrated_from == NEWEST


def test_a_full_disk_is_noticed_first(filled: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = type("Usage", (), {"free": 30_000_000})
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
    with pytest.raises(Problem) as problem:
        prepare_database(filled, folder=next_version(tmp_path, REBUILD))
    assert problem.value.code == "disk_full"
    assert list_safety_copies(filled.safety) == []
