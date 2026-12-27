"""The program is killed in the middle of its work. Whatever it was doing, the next start must find all data."""

import os
import shutil
import signal
import sys
import uuid
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from household import Household, to_account, to_category
from pfm.backup.safety import list_safety_copies
from pfm.backup.service import Backups
from pfm.config import Environment, Settings
from pfm.db.checks import integrity_problems, read_identity
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import MIGRATIONS, newest_revision, prepare_database
from pfm.launcher.update import return_database
from pfm.ledger import accounting_problems
from pfm.register import drafts, entries, rows

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs signals that Windows does not have")

# One line in eleven is enough for every day. All of them take a few minutes: check.py --every-line
STEP = 1 if os.environ.get("PFM_TEST_EVERY_LINE") else 11
SOURCE = str(MIGRATIONS.parents[1])
NEWEST = newest_revision()
NEXT_VERSION = f"""from alembic import op
revision = "9999"
down_revision = "{NEWEST}"
def upgrade() -> None:
    op.execute("CREATE TABLE example (id INTEGER PRIMARY KEY) STRICT")
"""


def count_lines(work: Callable[[], object], kill_at: int = -1) -> int:
    """Do the work and count the executed lines of our own code. At the chosen line, the process ends at once."""
    count = 0

    def on_line(_frame: FrameType, event: str, _: Any) -> Any:
        nonlocal count
        if event == "line":
            if count == kill_at:
                os.kill(os.getpid(), signal.SIGKILL)
            count += 1
        return on_line

    sys.settrace(lambda frame, *_: on_line if frame.f_code.co_filename.startswith(SOURCE) else None)
    try:
        work()
    finally:
        sys.settrace(None)
    return count


def is_killed_at(line: int, work: Callable[[], object]) -> bool:
    child = os.fork()
    if child == 0:
        try:
            count_lines(work, line)
        finally:
            os._exit(1)
    result = os.waitpid(child, 0)[1]
    return os.WIFSIGNALED(result) and os.WTERMSIG(result) == signal.SIGKILL


def contents(database: Path) -> tuple[str, int]:
    with closing(connect_file(database)) as connection:
        assert integrity_problems(connection) == []
        entries = connection.execute("SELECT count(*) FROM app_settings").fetchone()[0]
    return read_identity(database).revision, entries


def try_every_moment(
    template: Path, work: Callable[[Settings], object], next_start: Callable[[Settings], object],
    expected: tuple[str, int],
) -> None:  # fmt: skip
    """Kill the work at one line after another, each time beginning from the same files."""

    def begin(name: str) -> Settings:
        folder = template.with_name(name)
        shutil.copytree(template, folder)
        return Settings(Environment.TEST, folder, folder, 0)

    complete = begin("complete")
    lines = count_lines(lambda: work(complete))
    assert lines > 40
    for line in sorted({*range(0, lines, STEP), lines - 1}):
        settings = begin(f"killed at {line}")
        assert is_killed_at(line, lambda settings=settings: work(settings)), f"line {line} of {lines}"
        next_start(settings)
        assert contents(settings.database) == expected, f"killed at line {line} of {lines}"
        assert [file.name for file in settings.data.glob("pfm.sqlite3.*")] == []
        assert list(settings.safety.glob("*.partial*")) == []
        shutil.rmtree(settings.data)


@pytest.fixture
def next_version(tmp_path: Path) -> Path:
    folder = tmp_path / "next version"
    shutil.copytree(MIGRATIONS, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "versions" / "9999_test.py").write_text(NEXT_VERSION, encoding="utf-8")
    return folder


def test_while_creating_the_database(tmp_path: Path) -> None:
    template = tmp_path / "template"
    template.mkdir()
    try_every_moment(template, prepare_database, prepare_database, (NEWEST, 0))


def test_while_updating_the_database(settings: Settings, next_version: Path, crash) -> None:
    """The hardest case: also the previous run ended with a crash."""

    def update(settings: Settings) -> None:
        prepare_database(settings, folder=next_version)

    def next_start(settings: Settings) -> None:
        update(settings)
        assert contents(list_safety_copies(settings.safety)[0].path) == (NEWEST, 700)

    prepare_database(settings)
    crash(settings, 700)
    try_every_moment(settings.data, update, next_start, ("9999", 700))


def test_while_returning_to_the_previous_version(settings: Settings, next_version: Path, crash) -> None:
    prepare_database(settings)
    prepare_database(settings, folder=next_version)
    crash(settings, 700)

    def return_to_it(settings: Settings) -> None:
        return_database(settings, list_safety_copies(settings.safety)[0].path)

    try_every_moment(settings.data, return_to_it, return_to_it, (NEWEST, 0))


def test_while_saving_an_account(settings: Settings) -> None:
    """Afterwards, there are both the account and its opening balance, or neither of them."""

    def save(settings: Settings) -> None:
        with closing(Database(settings.database)) as database:
            Household(database).open_account(opening_balance="5000.00")

    def next_start(settings: Settings) -> None:
        prepare_database(settings)
        with closing(connect_file(settings.database)) as connection:
            assert accounting_problems(connection) == []
            tables = ("accounts", "transactions", "postings", "ledger_accounts")
            counts = [connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in tables]
        assert counts in ([0, 0, 0, 8], [1, 1, 2, 9])  # with the internal accounts
        found.add(counts[0])

    found: set[int] = set()
    prepare_database(settings)
    try_every_moment(settings.data, save, next_start, (NEWEST, 0))
    assert found == {0, 1}


def empty_draft(account_id: int, transaction_id: int | None, version: int | None) -> drafts.DraftFields:
    content = drafts.DraftContent(date="", reference="", payee="", comment="", outgoing="", incoming="", lines=[])
    return drafts.DraftFields(account_id=account_id, transaction_id=transaction_id, version=version, content=content)


def test_during_the_life_of_an_entry(settings: Settings) -> None:
    """It is created together with a payee and instead of its draft, deleted, restored, and finally deleted for good.
    Each of these steps happens completely or not at all."""
    draft_id = uuid.uuid4()
    prepare_database(settings)
    with closing(Database(settings.database)) as database:
        household = Household(database)
        bank, savings, food = (
            household.open_account(),
            household.open_account("Savings"),
            household.add_category("Food"),
        )
        with database.write() as session:
            drafts.keep_draft(session, draft_id, empty_draft(bank, None, None))

    def live(settings: Settings) -> None:
        with closing(Database(settings.database)) as database:
            household = Household(database)
            lines = [to_category(food, "-20.00", "Bread"), to_account(savings, "-5.00")]
            entry = household.enter(bank, "-25.00", lines, payee_name="New shop", request_id=str(draft_id))
            household.delete_entry(entry)
            household.restore_entry(entry)
            household.delete_entry(entry)
            with database.write() as session:
                entries.empty_recycle_bin(session, rows.recycle_bin_now(session))

    def next_start(settings: Settings) -> None:
        prepare_database(settings)
        with closing(connect_file(settings.database)) as connection:
            assert accounting_problems(connection) == []
            state = connection.execute(f"""
                SELECT (SELECT count(*) FROM drafts), (SELECT count(*) FROM payees), count(*), max(version),
                  count(deleted_at), (SELECT count(*) FROM postings WHERE transaction_id = max(transactions.id)),
                  (SELECT coalesce(sum(p.amount_minor), 0) FROM active_postings p
                    JOIN accounts a USING (ledger_account_id) WHERE a.id = {bank})
                FROM transactions WHERE kind = 'ordinary'""").fetchone()
        found.add(steps.index(state))

    steps = [
        (1, 0, 0, None, 0, 0, 0),
        (0, 1, 1, 1, 0, 3, -2500),
        (0, 1, 1, 2, 1, 3, 0),
        (0, 1, 1, 3, 0, 3, -2500),
        (0, 1, 1, 4, 1, 3, 0),
        (0, 1, 0, None, 0, 0, 0),
    ]
    found: set[int] = set()
    try_every_moment(settings.data, live, next_start, (NEWEST, 0))
    assert found == set(range(len(steps)))


def test_while_changing_an_entry(settings: Settings) -> None:
    """The entry gets more lines and a payee that did not exist, and its draft is no longer needed. Afterwards,
    either all of this has happened or nothing."""
    draft_id = uuid.uuid4()
    prepare_database(settings)
    with closing(Database(settings.database)) as database:
        household = Household(database)
        bank, food = household.open_account(), household.add_category("Food")
        entry = household.pay(bank, food, "10.00")
        with database.write() as session:
            drafts.keep_draft(session, draft_id, empty_draft(bank, entry, 1))

    def change(settings: Settings) -> None:
        with closing(Database(settings.database)) as database:
            lines = [to_category(food, amount) for amount in ("-20.00", "-5.00", "1.00")]
            Household(database).change_entry(
                entry, bank, "-24.00", lines, "2026-02-05", payee_name="New shop", draft_id=draft_id
            )

    def next_start(settings: Settings) -> None:
        prepare_database(settings)
        with closing(connect_file(settings.database)) as connection:
            assert accounting_problems(connection) == []
            state = connection.execute(f"""
                SELECT version, txn_date, payee_id, is_posted,
                  (SELECT count(*) FROM postings WHERE transaction_id = {entry}),
                  (SELECT sum(p.amount_minor) FROM active_postings p
                    JOIN accounts a USING (ledger_account_id) WHERE a.id = {bank}),
                  (SELECT count(*) FROM drafts), (SELECT count(*) FROM payees)
                FROM transactions WHERE id = {entry}""").fetchone()
        assert state in {(1, "2026-02-01", None, 1, 2, -1000, 1, 0), (2, "2026-02-05", 1, 1, 4, -2400, 0, 1)}
        found.add(state[0])

    found: set[int] = set()
    try_every_moment(settings.data, change, next_start, (NEWEST, 0))
    assert found == {1, 2}


@pytest.fixture
def with_two_accounts(settings: Settings) -> Path:
    """A database with two accounts, and a backup from the time when there was only one."""
    prepare_database(settings)
    with closing(Database(settings.database)) as database:
        household = Household(database)
        household.open_account("In the backup", opening_balance="100.00")
        path = Backups(settings, database).make("portable")
        household.open_account("Later", opening_balance="5.00")
    return path


def names_of_accounts(settings: Settings) -> list[str]:
    with closing(connect_file(settings.database)) as connection:
        assert accounting_problems(connection) == []
        return [row[0] for row in connection.execute("SELECT name FROM accounts ORDER BY id")]


def test_while_restoring_a_backup(settings: Settings, with_two_accounts: Path) -> None:
    """Afterwards, there is all of the present data or all of the backup. Nothing in between, and nothing lost."""

    def restore(settings: Settings) -> None:
        with closing(Database(settings.database)) as database:
            backups = Backups(settings, database)
            backups.restore(backups.open(with_two_accounts).id)

    def next_start(settings: Settings) -> None:
        prepare_database(settings)
        names = names_of_accounts(settings)
        assert names in (["In the backup"], ["In the backup", "Later"])
        found.add(len(names))
        if len(names) == 1:
            with closing(connect_file(list_safety_copies(settings.safety)[0].path)) as connection:
                assert connection.execute("SELECT count(*) FROM accounts").fetchone() == (2,)

    found: set[int] = set()
    try_every_moment(settings.data, restore, next_start, (NEWEST, 0))
    assert found == {1, 2}


def test_while_making_a_backup(settings: Settings, with_two_accounts: Path) -> None:
    """Only a complete backup gets a name and counts. What is left of another one disappears with the next."""

    def make(settings: Settings) -> None:
        with closing(Database(settings.database)) as database:
            Backups(settings, database).make("full")

    def next_start(settings: Settings) -> None:
        prepare_database(settings)
        assert names_of_accounts(settings) == ["In the backup", "Later"]
        folder = settings.default_backup_folder
        finished = [path for path in folder.glob("*.zip") if path != with_two_accounts and path not in known]
        known.update(finished)
        with closing(connect_file(settings.database)) as connection:
            counted = connection.execute("SELECT count(*) FROM backup_history").fetchone()[0] - 1
        assert counted <= len(finished) <= 1
        with closing(Database(settings.database)) as database:
            for path in finished:
                assert Backups(settings, database).open(path).backup.accounts == 2
            Backups(settings, database).cancel()

    known: set[Path] = set()
    try_every_moment(settings.data, make, next_start, (NEWEST, 0))
    make(settings)
    assert list(settings.default_backup_folder.glob(".*")) == []
