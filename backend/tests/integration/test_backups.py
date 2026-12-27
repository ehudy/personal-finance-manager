"""Backups must be complete, and restoring one must never cost any data."""

import json
import shutil
import sys
import uuid
import zipfile
from collections.abc import Callable
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from conftest import serve
from household import Household, to_account, to_category
from pfm.accounts import SubtypeFields, create_subtype
from pfm.backup import files, folder, service
from pfm.backup.safety import list_safety_copies
from pfm.backup.service import Backups
from pfm.budgets.budgets import BudgetLineFields, create_line
from pfm.config import Environment, Settings
from pfm.db.checks import schema_of
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import MIGRATIONS, expected_schema, newest_revision, prepare_database
from pfm.errors import Problem
from pfm.preferences import save_preferences
from pfm.recurring.schedules import NewSchedule, create_schedule
from pfm.register import columns, drafts

KINDS = ["full", "portable"]
NEXT_VERSION = f"""
from alembic import op
revision, down_revision = "9999", "{newest_revision()}"
def upgrade() -> None:
    op.execute("ALTER TABLE app_settings ADD COLUMN note TEXT NOT NULL DEFAULT 'none'")
"""


def everything(path: Path) -> dict[str, list[Any]]:
    """Every record of every table, and the highest numbers ever given. Independent of the code for backups."""
    with closing(connect_file(path)) as connection:
        names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {name: sorted(connection.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr) for name in names}


@pytest.fixture
def full_household(household: Household) -> Household:
    """Something in every table. A new table needs something here too, or the first test fails."""
    bank = household.open_account("בנק א", opening_balance="1000.00", comments="שתי\nשורות 🙂")
    dollars = household.open_account("Dollars", currency_code="USD", opening_balance="50.00")
    food, salary = household.add_category("Food"), household.add_category("Salary", "income")
    groceries = household.add_category("Groceries", parent_id=food)
    household.store_rate("3.6512345678", "2026-01-30")
    household.enter(bank, "-30.00", [to_category(groceries, "-20.00"), to_category(food, "-10.00", 'A "quote", \\ ,')])
    household.enter(bank, "14200.00", [to_category(salary, "14200.00")], payee_name="Employer")
    household.enter(bank, "-365.00", [to_account(dollars, "-365.00", other_amount="-100.00")])
    household.pay(dollars, food, "7.00", payee_name="Shop")
    household.pay(bank, food, "5.00", in_recycle_bin=True)
    gone = household.pay(bank, food, "6.00", in_recycle_bin=True)
    household.erase_entry(gone)  # its number must never be used again
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="900.00")
    household.trade("buy", broker, household.add_security("Alpha"), quantity="2", price="10")
    fund = household.open_account("Fund", "Pension funds", opening_balance="7.00")
    household.state_value(fund, "9.00", "2026-03-31")
    january = household.enter(bank, "-9.00", [to_category(food, "-9.00")], "2026-01-09")
    household.reconcile(bank, "1000.00", "991.00", "2026-01-31", january)
    file = "תאריך,סכום,תיאור\n09/01/2026,-9.00,חנות".encode()
    household.accept_certain(household.import_file(bank, file, "הבנק שלי"))
    household.merge_payees(household.add_payee("Shop Ltd"), household.add_payee("The Shop"))
    rhythm: dict[str, Any] = {"unit": "month", "interval": 1, "end_date": None, "times": None, "remind_days": 3}
    rhythm |= {"is_variable": True, "is_automatic": False, "entered_until": None}
    rent = household.entry_fields(bank, "-8.00", [to_category(food, "-8.00")], "2026-05-31", **rhythm)
    with household.database.write() as session:
        create_schedule(session, NewSchedule(**rent), date(2026, 6, 1))
        create_line(
            session, 2026, BudgetLineFields(category_id=food, unit="year", carry_forward=False, amounts=["500.00"])
        )
        create_subtype(session, household.type_id("Bank accounts"), SubtypeFields(name="Checking", is_active=True))
        save_preferences(session, show_archived=True)
        columns.save_columns(session, bank, columns.Columns(order=["date"], hidden=[], widths={"date": 100}))
        content = drafts.DraftContent(date="1", reference="", payee="S", comment="", outgoing="", incoming="", lines=[])
        fields = drafts.DraftFields(account_id=bank, transaction_id=None, version=None, content=content)
        drafts.keep_draft(session, uuid.uuid4(), fields)
    return household


@pytest.fixture
def backups(household: Household, settings: Settings) -> Backups:
    return Backups(settings, household.database)


def reminder(backups: Backups, household: Household) -> service.Reminder:
    with household.database.read() as session:
        return backups.reminder(session)


@pytest.mark.parametrize("kind", KINDS)
def test_a_restored_database_is_the_same_in_every_record(
    full_household: Household, backups: Backups, settings: Settings, kind: files.Kind
) -> None:
    """Acceptance points 3 and 6."""
    backups.make(kind)  # the history must be in the next backup too
    before = everything(settings.database)
    assert [name for name, records in before.items() if not records] == []
    path = backups.make(kind)
    made = everything(settings.database)["backup_history"][-1]
    with zipfile.ZipFile(path) as archive:
        description = json.loads(archive.read("backup.json"))
        parts = {name.removeprefix("tables/").removesuffix(".json") for name in description["files"]}
    if kind == "portable":
        assert parts | {"alembic_version", "sqlite_sequence"} == before.keys()

    bank = full_household.open_account("Later")
    full_household.pay(bank, full_household.add_category("Later"), "1.00")
    preview = backups.open(path)
    assert (preview.backup.accounts, preview.current.accounts) == (4, 5)
    assert (preview.backup.entries, preview.current.entries) == (11, 13)
    assert preview.new_entries == 2
    assert everything(settings.database) != before  # looking at a backup changes nothing yet
    backups.restore(preview.id)

    after = everything(settings.database)
    assert after.pop("backup_history") == [*before.pop("backup_history"), made]  # the reminder goes on from here
    for name in before.keys() - {"sqlite_sequence"}:
        assert after[name] == before[name], name
    assert dict(after["sqlite_sequence"]) == {**dict(before["sqlite_sequence"]), "backup_history": made[0]}
    with closing(connect_file(settings.database)) as connection:
        assert schema_of(connection) == expected_schema()
    assert reminder(backups, full_household).new_entries == 0
    copy = list_safety_copies(settings.safety)[0]
    assert copy.reason == "restore"
    assert len(everything(copy.path)["accounts"]) == 5
    assert list(settings.data.glob("pfm.sqlite3.*")) == []


@pytest.mark.parametrize("kind", KINDS)
def test_a_backup_of_an_earlier_version_is_brought_up_to_date(
    full_household: Household, backups: Backups, settings: Settings, tmp_path: Path, kind: files.Kind
) -> None:
    path = backups.make(kind)
    before = everything(settings.database)
    migrations = tmp_path / "next version"
    shutil.copytree(MIGRATIONS, migrations, ignore=shutil.ignore_patterns("__pycache__"))
    (migrations / "versions" / "9999_test.py").write_text(NEXT_VERSION, encoding="utf-8")
    newer = Backups(settings, full_household.database, migrations)
    newer.restore(newer.open(path).id)
    after = everything(settings.database)
    assert after["alembic_version"] == [("9999",)]
    assert after["postings"] == before["postings"]
    assert after["app_settings"] == [(*record, "none") for record in before["app_settings"]]
    # And the other way around: this version does not know what the newer one has changed.
    with pytest.raises(Problem, match="newer version"):
        newer_file = newer.make(kind)
        backups.open(newer_file)


def test_the_reminder(household: Household, backups: Backups) -> None:
    """Acceptance point 1. An entry counts once, whatever number of lines it has."""
    bank, food = household.open_account(), household.add_category("Food")  # the opening balance is an entry, too
    for _ in range(8):
        household.enter(bank, "-3.00", [to_category(food, "-1.00"), to_category(food, "-2.00")])
    assert reminder(backups, household) == service.Reminder(last=None, new_entries=9, is_due=False)
    changed = household.pay(bank, food, "1.00")
    assert reminder(backups, household).is_due
    household.change_entry(changed, bank, "-2.00", [to_category(food, "-2.00")])
    household.delete_entry(changed)
    assert reminder(backups, household).new_entries == 10  # changing and deleting are not new entries

    backups.remind_later()
    for _ in range(9):
        household.pay(bank, food, "1.00")
    assert not reminder(backups, household).is_due
    household.pay(bank, food, "1.00")
    assert reminder(backups, household).is_due
    backups.remind_later()
    assert Backups(backups._settings, household.database).reminder  # a new start knows nothing of "later"
    assert reminder(Backups(backups._settings, household.database), household).is_due

    path = backups.make("full")
    state = reminder(backups, household)
    assert (state.new_entries, state.is_due) == (0, False)
    assert state.last is not None
    assert (state.last.file_name, state.last.size_bytes) == (path.name, path.stat().st_size)
    for _ in range(10):
        household.pay(bank, food, "1.00")
    assert reminder(backups, household).is_due


def drive_is_pulled_out(*_: Any, **__: Any) -> None:
    raise OSError(6, "Device not configured")


def test_a_download_counts_when_it_has_arrived(full_household: Household, backups: Backups, settings: Settings) -> None:
    made = backups.download()
    assert reminder(backups, full_household).last is None  # the browser could have been closed in the meantime
    with pytest.raises(Problem, match="did not arrive"):
        backups.confirm_download("0" * 64)
    made = backups.download()
    backups.confirm_download(made.checksum)
    state = reminder(backups, full_household)
    assert state.last is not None
    assert (state.last.file_name, state.new_entries) == (made.name, 0)
    assert not settings.download_folder.exists()
    assert not settings.default_backup_folder.exists()

    saved = settings.home.parent / "from the browser.zip"
    saved.write_bytes(made.content)
    full_household.open_account("Later")
    backups.restore(backups.open(saved).id)
    assert len(everything(settings.database)["accounts"]) == 4


def test_a_failed_download_leaves_nothing(
    full_household: Household, backups: Backups, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "write_backup", drive_is_pulled_out)
    with pytest.raises(Problem, match="could not be written to the disk of this computer"):
        backups.download()
    assert not settings.download_folder.exists()
    assert reminder(backups, full_household).last is None


def something_is_lost(real: Callable[..., Any]) -> Callable[..., Any]:
    def write(source: Path, target: Path, *others: Any) -> Any:
        with closing(connect_file(source)) as connection:
            connection.execute("DELETE FROM drafts")
        return real(source, target, *others)

    return write


@pytest.mark.parametrize("problem", ["no folder", "while writing", "while checking", "lost record", "full disk"])
def test_a_failed_backup_does_not_count(
    full_household: Household, backups: Backups, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    problem: str,
) -> None:  # fmt: skip
    """Acceptance point 2."""
    drive = tmp_path / "USB drive"
    drive.mkdir()
    folder.choose_folder(settings, drive)
    before = everything(settings.database)
    if problem == "no folder":
        drive.rmdir()
    elif problem == "while writing":
        monkeypatch.setattr(service, "write_backup", drive_is_pulled_out)
    elif problem == "while checking":
        monkeypatch.setattr(service, "read_backup", drive_is_pulled_out)
    elif problem == "lost record":
        monkeypatch.setattr(service, "_same", lambda *_: False)
    else:
        monkeypatch.setattr(files, "flush_file", drive_is_pulled_out)
    with pytest.raises(Problem) as refused:
        backups.make("full")
    assert refused.value.code == ("backup_folder_missing" if problem == "no folder" else "backup_failed")
    assert everything(settings.database) == before
    assert reminder(backups, full_household).last is None
    assert not drive.exists() or list(drive.iterdir()) == []
    assert list(settings.data.glob("pfm.sqlite3.*")) == []
    assert not settings.default_backup_folder.exists()  # it must not quietly go somewhere else


def test_two_databases_that_differ_in_one_record_are_not_the_same(
    full_household: Household, settings: Settings
) -> None:
    copy, other = settings.data / "one", settings.data / "other"
    for path in (copy, other):
        service.copy_database(settings.database, path)
    assert service._same(copy, other)
    with closing(connect_file(other)) as connection:
        connection.execute("UPDATE drafts SET created_at = '2026-01-01T00:00:00Z'")
    assert not service._same(copy, other)


def rewrite(path: Path, change: Callable[[dict[str, bytes]], None]) -> None:
    """Change what is in a backup, as someone could do by mistake with another program."""
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    change(contents)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in contents.items():
            archive.writestr(name, content)


def described(**changes: Any) -> Callable[[dict[str, bytes]], None]:
    def change(contents: dict[str, bytes]) -> None:
        contents["backup.json"] = json.dumps(json.loads(contents["backup.json"]) | changes).encode()

    return change


def without(name: str) -> Callable[[dict[str, bytes]], None]:
    return lambda contents: contents.pop(name) and None


def replaced(name: str, old: bytes, new: bytes) -> Callable[[dict[str, bytes]], None]:
    def change(contents: dict[str, bytes]) -> None:
        assert old in contents[name]
        contents[name] = contents[name].replace(old, new)

    return change


REFUSED = {
    "no backup": ("full", without("backup.json"), "not_a_backup"),
    "no database": ("full", without("pfm.sqlite3"), "backup_damaged"),
    "changed database": ("full", replaced("pfm.sqlite3", b"Employer", b"Employee"), "backup_damaged"),
    "no table": ("portable", without("tables/postings.json"), "backup_damaged"),
    "changed table": ("portable", replaced("tables/payees.json", b"Employer", b"Employee"), "backup_damaged"),
    "newer format": ("full", described(format_version=2, something="new"), "newer_backup"),
    "newer database": ("portable", described(schema_version="9999"), "newer_backup"),
    "production data": ("full", described(environment="production"), "backup_damaged"),
    "other database": ("full", described(database_uuid="other"), "backup_damaged"),
}


@pytest.mark.parametrize("name", REFUSED)
def test_a_changed_or_unknown_backup_is_refused(
    full_household: Household, backups: Backups, settings: Settings, name: str
) -> None:
    """Acceptance point 4."""
    kind, change, code = REFUSED[name]
    path = backups.make(kind)
    before = everything(settings.database)
    rewrite(path, change)
    with pytest.raises(Problem) as refused:
        backups.open(path)
    assert refused.value.code == code
    assert everything(settings.database) == before
    assert list(settings.data.glob("pfm.sqlite3.*")) == []
    with pytest.raises(Problem, match="Open the backup again"):
        backups.restore("0" * 64)


@pytest.mark.parametrize("kind", KINDS)
def test_a_damaged_file_is_refused(
    full_household: Household, backups: Backups, settings: Settings, kind: files.Kind
) -> None:
    """Cut off, or with one wrong byte, wherever it is. Bytes that ZIP itself does not use make no difference."""
    path = backups.make(kind)
    original, before = path.read_bytes(), everything(settings.database)
    compared = before.keys() - {"backup_history", "sqlite_sequence"}  # opening adds the backup itself to these
    refused = 0
    for place in range(0, len(original), len(original) // 25):
        path.write_bytes(original[:place])
        with pytest.raises(Problem):
            backups.open(path)
        path.write_bytes(original[:place] + bytes([original[place] ^ 0xFF]) + original[place + 1 :])
        try:
            backups.open(path)
        except Problem:
            refused += 1
        else:
            found = everything(settings.backup_work[2])
            assert {name: found[name] for name in compared} == {name: before[name] for name in compared}
    assert refused >= 15
    path.write_text("no backup at all")
    with pytest.raises(Problem, match="damaged"):
        backups.open(path)
    backups.cancel()
    assert everything(settings.database) == before
    assert list(settings.data.glob("pfm.sqlite3.*")) == []


def test_test_data_cannot_be_restored_into_the_real_version(
    full_household: Household, backups: Backups, tmp_path: Path
) -> None:
    path = backups.make("full")
    home = tmp_path / "real"
    real = Settings(Environment.PRODUCTION, home, home, 0)
    prepare_database(real)
    with closing(Database(real.database)) as database, pytest.raises(Problem, match="belongs to the test version"):
        Backups(real, database).open(path)


def test_a_failed_restore_leaves_everything(
    full_household: Household, backups: Backups, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = backups.make("full")
    full_household.open_account("Later")
    preview, before = backups.open(path), everything(settings.database)
    with monkeypatch.context() as patch:
        patch.setattr(service, "put_in_place", drive_is_pulled_out)
        with pytest.raises(OSError, match="not configured"):
            backups.restore(preview.id)
    assert everything(settings.database) == before
    full_household.open_account("The application still works")
    backups.restore(preview.id)  # and trying again, too
    assert len(everything(settings.database)["accounts"]) == 4


def test_nobody_can_save_into_the_wrong_data_during_a_restore(full_household: Household) -> None:
    database = full_household.database
    with database.closed():
        for use in (database.read, database.write):
            with pytest.raises(Problem, match="being replaced"), use():
                pass
    with database.read(), pytest.raises(Problem, match="busy"), database.closed(wait=0.1):
        pass
    full_household.open_account("Later")


@pytest.mark.parametrize("kind", KINDS)
def test_a_backup_says_nothing_about_the_computer(
    full_household: Household, backups: Backups, settings: Settings, kind: files.Kind
) -> None:
    """Acceptance point 7, as far as one system can show it: no folders, and the same bytes everywhere."""
    backups.make(kind)
    path = backups.make(kind)
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            content = archive.read(name)
            assert name.isascii()
            assert "\\" not in name
            for private in (str(settings.home), settings.home.name, str(Path.home()), Path.home().name):
                assert private.encode() not in content, name
            if name.endswith((".json", ".txt")):
                assert b"\r" not in content
    if sys.platform != "win32":  # there, the folder protects it
        assert path.stat().st_mode & 0o077 == 0


def test_the_folder(household: Household, backups: Backups, settings: Settings, tmp_path: Path) -> None:
    usual = settings.default_backup_folder
    assert settings.backup_folder == usual
    assert not usual.exists()
    names = [backups.make("full").name, backups.make("full").name]
    assert names[1] in {names[0].replace("-full", "-2-full")} or names[0] != names[1]
    (usual / "PFM notes.txt").write_text("not a backup")
    assert {one.name for one in folder.list_backups(usual)} == set(names)
    assert any("same disk" in warning for warning in folder.warnings_about(settings))
    for unsafe in (settings.data, settings.data / "logs", Path(folder.__file__).parent):
        with pytest.raises(Problem, match="inside the folder"):
            folder.choose_folder(settings, unsafe)
    drive = tmp_path / "Dropbox" / "כונן"
    drive.mkdir(parents=True)
    folder.choose_folder(settings, drive)
    assert backups.make("portable").parent == drive.resolve()
    assert any("synchronized by Dropbox" in warning for warning in folder.warnings_about(settings))
    folder.choose_folder(settings, None)
    assert settings.backup_folder == usual


def test_the_page(running_household, full_household: Household, settings: Settings) -> None:
    """The addresses, as the page uses them. Every other open page is disconnected by a restore."""
    running = running_household
    first, other = running.session(), running.session()

    def ask(method: str, path: str, body: Any = None, session: str = first) -> Any:
        return running.page(method, f"/api/{path}", body, session=session)

    state = ask("GET", "backups").json
    assert (state["is_there"], state["is_usual_folder"], state["files"], state["reminder"]["last"]) == (
        False, True, [], None,
    )  # fmt: skip
    assert ask("GET", "status").json["backup"]["new_entries"] == 12  # with the one in the recycle bin
    drive = settings.home.parent / "drive"
    drive.mkdir()
    shown = ask("GET", "folders").json
    assert shown["path"] == str(settings.home.parent.resolve())
    assert "drive" in [one["name"] for one in shown["folders"]]
    created = ask("POST", "folders", {"parent": str(drive), "name": "Backups"})
    assert created.status == 201
    assert ask("POST", "folders", {"parent": str(drive), "name": "Backups"}).code == "name_taken"
    assert ask("POST", "folders", {"parent": str(drive), "name": "../x"}).code == "name_unusable"
    assert ask("GET", "folders?path=relative").code == "path_incomplete"
    assert ask("PUT", "backups/folder", {"folder": created.json["path"]}).status == 204
    made = ask("POST", "backups", {"kind": "portable"})
    assert made.status == 201
    assert [one["name"] for one in ask("GET", "backups").json["files"]] == [made.json["name"]]
    assert ask("GET", f"backups/files/{made.json['name']}").body == Path(made.json["path"]).read_bytes()
    (drive / "secret.zip").write_bytes(b"in another folder")
    for wrong in ("PFM-unknown.zip", "..%2Fsecret.zip", "..%2F..%2Fpfm.sqlite3", "%2Fetc%2Fhosts"):
        assert ask("GET", f"backups/files/{wrong}").status == 404
    full_household.open_account("Later")
    checked = ask("POST", "restore/check", {"path": made.json["path"]})
    assert (checked.status, checked.json["new_entries"]) == (200, 1)
    assert ask("DELETE", "restore").status == 204
    assert ask("POST", "restore", {"id": checked.json["id"]}).code == "nothing_to_restore"
    checked = ask("POST", "restore/check", {"path": made.json["path"]})
    # While another program has the database open, here the one of the test itself, it is not replaced.
    assert ask("POST", "restore", {"id": checked.json["id"]}).code == "database_in_use"
    full_household.database.close()
    restored = ask("POST", "restore", {"id": checked.json["id"]})
    assert restored.status == 200
    assert ask("GET", "accounts").code == ask("GET", "accounts", session=other).code == "no_session"
    accounts = ask("GET", "accounts", session=restored.json["session"]).json
    assert {one["name"] for one in accounts} == {"בנק א", "Dollars", "Broker", "Fund"}
    log = running.log_after("restored a backup")
    assert str(drive) not in log
    assert made.json["name"] not in log


# --- Beginning again ----------------------------------------------------------------------------------------------


def test_a_reset_gives_a_new_database_and_keeps_everything_in_a_backup(
    full_household: Household, backups: Backups, settings: Settings, new_database: Path
) -> None:
    earlier, before = backups.make("full"), everything(settings.database)
    backup = backups.reset()
    after, new = everything(settings.database), everything(new_database)
    changing = {"database_info", "sqlite_sequence"}  # the identity, and the moment of the creation
    moments = {"account_types", "ledger_accounts"}
    assert {name: rows for name, rows in after.items() if name not in changing | moments} == {
        name: rows for name, rows in new.items() if name not in changing | moments
    }
    assert {name: len(after[name]) for name in moments} == {name: len(new[name]) for name in moments}
    assert after["database_info"] != before["database_info"]
    assert earlier.exists()
    [copy] = list_safety_copies(settings.safety)
    assert copy.reason == "reset"
    with full_household.database.read() as session:
        assert not backups.reminder(session).is_due
    # A mistake costs nothing.
    backups.restore(backups.open(backup).id)
    restored = everything(settings.database)
    assert {name: rows for name, rows in restored.items() if name not in {"backup_history", "sqlite_sequence"}} == {
        name: rows for name, rows in before.items() if name not in {"backup_history", "sqlite_sequence"}
    }


def test_without_a_backup_nothing_is_reset(
    full_household: Household, backups: Backups, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = everything(settings.database)
    settings.chosen_backup_folder.write_text(str(tmp_path / "drive that is not connected"), encoding="utf-8")
    with pytest.raises(Problem) as refused:
        backups.reset()
    assert refused.value.code == "backup_folder_missing"
    settings.chosen_backup_folder.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(service, "read_backup", lambda *_: None)  # what was written cannot be read again
        with pytest.raises(Problem, match="could not be written"):
            backups.reset()
    assert everything(settings.database) == before


def test_the_reset_on_the_page(tmp_path: Path) -> None:
    with serve(tmp_path / "home") as running:
        call, old = running.as_page(), running.session()
        call("POST", "payees", {"name": "Somebody", "is_active": True})
        call("PUT", "settings", {"stop_after_minutes": 60})
        for wrong in ("", "reset", "RESET "):
            assert running.page("POST", "/api/reset", {"typed": wrong}, session=old).code == "not_confirmed"
        assert len(call("GET", "payees")) == 1
        answer = running.page("POST", "/api/reset", {"typed": "RESET"}, session=old)
        assert answer.status == 200, answer.body
        assert Path(answer.json["backup"]).exists()
        assert running.page("GET", "/api/payees", session=old).status == 401, "every other page has to begin again"
        session = answer.json["session"]
        assert running.page("GET", "/api/payees", session=session).json == []
        assert running.page("GET", "/api/settings", session=session).json["stop_after_minutes"] == 20
        assert len(running.page("GET", "/api/account-types", session=session).json) == 10


def test_the_demo_has_a_reset_of_its_own(tmp_path: Path, household: Household) -> None:
    demo = Settings(Environment.DEMO, tmp_path, tmp_path, 0)
    with pytest.raises(Problem, match="button for the demo"):
        Backups(demo, household.database).reset()
