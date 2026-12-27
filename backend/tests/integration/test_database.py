"""Creating, opening, reading and writing the database."""

import shutil
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError

from pfm.backup.safety import make_safety_copy
from pfm.config import Environment, Settings
from pfm.db.checks import integrity_problems, read_identity, schema_of
from pfm.db.connection import MINIMUM_SQLITE, Database, connect_file, require_sqlite
from pfm.db.migrate import expected_schema, newest_revision, prepare_database
from pfm.db.models import AppSetting, Base
from pfm.errors import Problem

PLANNED = Path(__file__).parents[3] / "docs" / "schema" / "proposed_schema.sql"


def test_a_new_database_is_complete_and_empty(settings: Settings) -> None:
    assert prepare_database(settings).created
    assert not prepare_database(settings).created
    identity = read_identity(settings.database)
    assert (identity.environment, identity.revision) == ("test", newest_revision())
    with closing(connect_file(settings.database)) as connection:
        assert integrity_problems(connection) == []
        assert schema_of(connection) == expected_schema()
        assert connection.execute("SELECT count(*) FROM app_settings").fetchone()[0] == 0


def test_the_real_tables_equal_the_planned_ones() -> None:
    """docs/schema/proposed_schema.sql is the design. A change to one must also be made in the other."""
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(PLANNED.read_text(encoding="utf-8"))
        planned = schema_of(connection)
    real = {name: sql for name, sql in expected_schema().items() if name != "table alembic_version"}
    assert len(real) >= 29
    assert real == {name: planned.get(name) for name in real}


def test_every_table_is_strict_and_every_rule_has_a_name(settings: Settings) -> None:
    prepare_database(settings)
    with closing(connect_file(settings.database)) as connection:
        tables = [row for row in connection.execute("PRAGMA table_list") if row[2] == "table" and row[0] == "main"]
        ours = [row for row in tables if not row[1].startswith("sqlite_") and row[1] != "alembic_version"]
        assert {row[1] for row in ours} == set(Base.metadata.tables)
        assert all(row[5] == 1 for row in ours)
        for name, sql in schema_of(connection).items():
            if name.startswith("table ") and name != "table alembic_version":
                assert sql.count("CHECK") == sql.count("CONSTRAINT ck_")


def test_the_protective_settings_are_active(database: Database) -> None:
    expected = {
        "foreign_keys": 1, "journal_mode": "wal", "synchronous": 2, "fullfsync": 1, "checkpoint_fullfsync": 1,
        "busy_timeout": 5000, "cache_size": -65536, "trusted_schema": 0,
    }  # fmt: skip
    with database.read() as session:
        found = {name: session.execute(text(f"PRAGMA {name}")).scalar() for name in expected}
    assert found == expected


# It cannot compare unique names that depend on something else. The tests of categories and securities do that.
@pytest.mark.filterwarnings("ignore:Skipped unsupported reflection of expression-based index uq_")
def test_the_classes_match_the_tables(settings: Settings) -> None:
    prepare_database(settings)
    engine = create_engine("sqlite://", creator=lambda: connect_file(settings.database))
    with engine.connect() as connection:
        ignore = {"include_name": lambda name, kind, _: not (kind == "table" and name == "alembic_version")}
        differences = compare_metadata(MigrationContext.configure(connection, opts=ignore), Base.metadata)
    engine.dispose()
    assert differences == []


def test_a_change_is_saved_as_a_whole_or_not_at_all(database: Database) -> None:
    with pytest.raises(RuntimeError), database.write() as session:
        session.add(AppSetting(key="a", value_json="1", updated_at="2026-01-01T00:00:00Z"))
        session.flush()
        raise RuntimeError
    with database.read() as session:
        assert session.get(AppSetting, "a") is None
    with database.write() as session:
        session.add(AppSetting(key="a", value_json="1", updated_at="2026-01-01T00:00:00Z"))
    with database.read() as session:
        assert session.get(AppSetting, "a") is not None


def test_reading_cannot_change_anything(database: Database) -> None:
    with database.read() as session:
        session.add(AppSetting(key="a", value_json="1", updated_at="2026-01-01T00:00:00Z"))
        session.flush()
    with database.read() as session:
        assert session.get(AppSetting, "a") is None


def test_many_writers_at_once_lose_nothing(database: Database) -> None:
    def add(number: int) -> None:
        for step in range(5):
            with database.write() as session:
                session.add(AppSetting(key=f"{number}-{step}", value_json="1", updated_at="2026-01-01T00:00:00Z"))

    threads = [threading.Thread(target=add, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with database.read() as session:
        assert session.execute(text("SELECT count(*) FROM app_settings")).scalar() == 40


def test_errors_never_repeat_values(database: Database) -> None:
    with pytest.raises(IntegrityError) as error, database.write() as session:
        session.add(AppSetting(key="fictional payee", value_json="not json", updated_at="x"))
    assert "fictional payee" not in str(error.value)
    assert "not json" not in str(error.value)


@pytest.mark.parametrize(
    "sql", ["UPDATE database_info SET environment = 'production'", "UPDATE database_info SET database_uuid = 'x'",
            "DELETE FROM database_info", "INSERT INTO database_info VALUES (2, 'x', 'test', 'x', 'x')"],
)  # fmt: skip
def test_the_identity_is_permanent(database: Database, sql: str) -> None:
    with pytest.raises((IntegrityError, OperationalError)), database.write() as session:
        session.execute(text(sql))


def test_an_old_sqlite_is_refused() -> None:
    require_sqlite(MINIMUM_SQLITE)
    with pytest.raises(Problem) as problem:
        require_sqlite((3, 51, 2))
    assert problem.value.code == "sqlite_too_old"


def test_a_database_of_another_environment_is_refused(settings: Settings) -> None:
    prepare_database(settings)
    before = settings.database.read_bytes()
    production = Settings(Environment.PRODUCTION, settings.home, settings.data, 8080)
    with pytest.raises(Problem) as problem:
        prepare_database(production)
    assert problem.value.code == "wrong_environment"
    assert settings.database.read_bytes() == before


def test_a_file_of_another_program_is_never_touched(settings: Settings) -> None:
    with closing(sqlite3.connect(settings.database)) as connection:
        connection.execute("CREATE TABLE theirs (x)")
    before = settings.database.read_bytes()
    with pytest.raises(Problem) as problem:
        prepare_database(settings)
    assert problem.value.code == "foreign_database"
    assert settings.database.read_bytes() == before


@pytest.mark.parametrize("damage", ["header", "middle", "empty"])
def test_a_damaged_database_is_refused_and_not_changed(settings: Settings, damage: str) -> None:
    prepare_database(settings)
    content = bytearray(settings.database.read_bytes())
    if damage == "header":
        content[:100] = b"\xff" * 100
    elif damage == "middle":
        content[4096:] = b"\xff" * (len(content) - 4096)
    else:
        content.clear()
    settings.database.write_bytes(content)
    with pytest.raises(Problem) as problem:
        prepare_database(settings)
    assert problem.value.code in {"database_damaged", "foreign_database"}
    assert settings.database.read_bytes() == bytes(content)


def test_a_missing_database_is_not_replaced_by_an_empty_one(settings: Settings) -> None:
    prepare_database(settings)
    settings.database.unlink()
    with pytest.raises(Problem) as problem:
        prepare_database(settings)
    assert problem.value.code == "database_missing"
    assert not settings.database.exists()
    settings.known_database.unlink()
    assert prepare_database(settings).created


def test_a_new_data_folder_does_not_silently_begin_with_an_empty_database(home: Path, settings: Settings) -> None:
    prepare_database(settings)
    moved = Settings(settings.environment, settings.home, home / "other disk", 0)
    with pytest.raises(Problem) as problem:
        prepare_database(moved)
    assert problem.value.code == "database_missing"
    assert str(settings.data) in problem.value.advice
    assert not moved.data.exists()

    # After moving the database, the new place is the known one.
    moved.data.mkdir()
    settings.database.rename(moved.database)
    assert not prepare_database(moved).created
    moved.database.unlink()
    with pytest.raises(Problem) as problem:
        prepare_database(moved)
    assert problem.value.title == f"The database is not in its place: {moved.database}"


def entries(settings: Settings) -> int:
    with closing(connect_file(settings.database)) as connection:
        return connection.execute("SELECT count(*) FROM app_settings").fetchone()[0]


def test_after_a_crash_the_newest_entries_are_there(settings: Settings, crash) -> None:
    prepare_database(settings)
    crash(settings)
    prepare_database(settings)
    assert entries(settings) == 300


def test_a_forgotten_side_file_is_not_mixed_into_a_new_database(home: Path, settings: Settings, crash) -> None:
    """SQLite would add it to any database it finds next to it, without a warning."""
    prepare_database(settings)
    side_file = crash(settings)
    content = side_file.read_bytes()
    elsewhere = home / "elsewhere"
    elsewhere.mkdir()
    settings.database.rename(elsewhere / "pfm.sqlite3")
    settings.known_database.unlink()
    with pytest.raises(Problem) as problem:
        prepare_database(settings)
    assert problem.value.code == "foreign_side_file"
    assert str(side_file) in problem.value.title
    assert side_file.read_bytes() == content
    assert not settings.database.exists()

    # As advised, the file goes back to its database. Both are complete then.
    side_file.rename(elsewhere / side_file.name)
    assert prepare_database(settings).created
    assert entries(settings) == 0
    assert entries(Settings(settings.environment, settings.home, elsewhere, 0)) == 300


def test_a_safety_copy_put_next_to_an_old_side_file_is_refused(settings: Settings, crash) -> None:
    """An easy mistake when returning to a safety copy by hand."""
    prepare_database(settings)
    copy = make_safety_copy(settings.database, settings.safety, "update")
    side_file = crash(settings)
    shutil.copyfile(copy, settings.database)
    with pytest.raises(Problem) as problem:
        prepare_database(settings)
    assert problem.value.code == "foreign_side_file"
    assert settings.database.read_bytes() == copy.read_bytes()
    side_file.unlink()
    prepare_database(settings)
    assert entries(settings) == 0


@pytest.mark.parametrize("move", [shutil.move, shutil.copyfile], ids=["moved", "copied"])
def test_a_side_file_forgotten_when_moving_the_data_is_noticed(home: Path, settings: Settings, move, crash) -> None:
    prepare_database(settings)
    side_file = crash(settings)
    new = Settings(settings.environment, settings.home, home / "other disk", 0)
    new.data.mkdir()
    move(settings.database, new.database)
    with pytest.raises(Problem) as problem:
        prepare_database(new)
    assert problem.value.code == "side_file_forgotten"
    assert str(side_file) in problem.value.title
    move(side_file, new.data / side_file.name)
    assert not prepare_database(new).created
    assert entries(new) == 300


def test_an_unusable_data_folder_is_explained(home: Path, settings: Settings) -> None:
    (home / "a file").write_text("", encoding="utf-8")
    with pytest.raises(Problem) as problem:
        prepare_database(Settings(settings.environment, home, home / "a file" / "data", 0))
    assert problem.value.code == "folder_unusable"
    assert str(settings.config_file) in problem.value.advice


def test_a_full_disk_is_explained(home: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = type("Usage", (), {"free": 1_000_000})
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
    with pytest.raises(Problem) as problem:
        prepare_database(Settings(settings.environment, home, home / "new" / "folder", 0))
    assert problem.value.code == "disk_full"
    assert not (home / "new").exists()


def test_a_synchronized_folder_is_refused(home, settings: Settings) -> None:
    data = home / "Dropbox" / "Finance"
    with pytest.raises(Problem) as problem:
        prepare_database(Settings(Environment.TEST, home, data, 0))
    assert problem.value.code == "unsafe_folder"
    assert not data.exists()


def test_an_interrupted_creation_is_repeated(settings: Settings) -> None:
    settings.database.with_name("pfm.sqlite3.new").write_bytes(b"unfinished")
    assert prepare_database(settings).created
    assert [file.name for file in settings.data.glob("*.new")] == []
