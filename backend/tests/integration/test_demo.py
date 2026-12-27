"""The demo: an invented household that fits together, and that never comes near real data."""

import shutil
from collections.abc import Iterator
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import get_args

import pytest

import pfm.demo
from conftest import ROOT, serve
from pfm.backup.files import Kind
from pfm.backup.service import Backups, reset_demo
from pfm.config import Environment, Settings, load_settings
from pfm.db.checks import integrity_problems
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import create_database, prepare_database
from pfm.demo.story import tell
from pfm.errors import Problem
from pfm.fields import to_minor
from pfm.investments.portfolio import read_portfolio
from pfm.ledger import accounting_problems
from pfm.reconciliation.statements import Ticks, list_states, read_statement, tick_entries
from pfm.recurring.schedules import read_recurring
from pfm.reports.catalog import Name, make_report
from pfm.reports.dashboard import read_dashboard
from pfm.reports.view import Wish
from pfm.system import loopback_socket


def installation(environment: Environment, home: Path) -> Settings:
    settings = Settings(environment, home, home, 0)
    settings.create_folders()
    return settings


@pytest.fixture(scope="module")
def original(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """Made once, in the way in which the application makes it."""
    settings = installation(Environment.DEMO, tmp_path_factory.mktemp("demo") / "PersonalFinanceManager-demo")
    prepare_database(settings)
    return settings


@pytest.fixture
def demo(original: Settings, tmp_path: Path) -> Settings:
    """A copy that a test may change."""
    settings = installation(Environment.DEMO, tmp_path / "PersonalFinanceManager-demo")
    shutil.copyfile(original.database, settings.database)
    return settings


@pytest.fixture
def quick(original: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """The story again, without waiting for it."""
    monkeypatch.setattr(pfm.demo, "fill", lambda path: shutil.copyfile(original.database, path))


def number(settings: Settings, question: str) -> int:
    with closing(connect_file(settings.database)) as connection:
        return int(connection.execute(question).fetchone()[0])


def values(settings: Settings, question: str) -> set[str]:
    with closing(connect_file(settings.database)) as connection:
        return {row[0] for row in connection.execute(question)}


def assert_it_fits_together(settings: Settings, today: date) -> None:
    with closing(connect_file(settings.database)) as connection:
        assert integrity_problems(connection) + accounting_problems(connection) == []
        lowest = connection.execute("""
            SELECT name, min(balance) FROM (
              SELECT accounts.name, sum(amount_minor) OVER (PARTITION BY accounts.id ORDER BY txn_date
                RANGE UNBOUNDED PRECEDING) AS balance
              FROM accounts JOIN active_postings AS postings USING (ledger_account_id)
              JOIN ledger_accounts ON ledger_accounts.id = ledger_account_id WHERE ledger_class = 'asset'
            ) GROUP BY name""").fetchall()
    assert [name for name, balance in lowest if balance < 0] == [], "nobody has less than no money"
    with closing(Database(settings.database)) as database, database.read() as session:
        for name in get_args(Name):
            report = make_report(session, name, Wish(date_to=today))
            assert report.missing == [], name
            assert all(one.text is not None for one in report.figures), name
            assert report.tables, name
            assert all(table.rows for table in report.tables), name
        worth = make_report(session, "net-worth", Wish(date_from=today - timedelta(days=365), date_to=today))
        steps = [row.cells[1].text for row in next(one for one in worth.tables if one.title == "What changed it").rows]
        amounts = [to_minor(text) for text in steps if text is not None]
        assert sum(amounts[:-1]) == amounts[-1]
        assert to_minor(read_dashboard(session, today).net_worth) == amounts[-1]
        portfolio = read_portfolio(session, today)
        growth = make_report(session, "investments", Wish(date_from=today - timedelta(days=365), date_to=today))
        together = next(row for table in growth.tables for row in table.rows if row.cells[0].text == "Together")
        assert to_minor(together.cells[4].text or "") == sum(to_minor(one.total or "") for one in portfolio.accounts)


def test_the_household_fits_together(original: Settings) -> None:
    assert_it_fits_together(original, date.today())  # noqa: DTZ011 - as on the clock of the user


def test_also_at_the_end_of_a_month(tmp_path: Path) -> None:
    """Many things happen on a certain day of the month, so what is future differs from day to day."""
    settings, today = installation(Environment.TEST, tmp_path / "other day"), date(2026, 3, 31)
    create_database(settings)
    tell(settings.database, today)
    assert_it_fits_together(settings, today)


def test_there_is_something_of_everything(original: Settings) -> None:
    used = "SELECT account_types.name FROM accounts JOIN account_types ON account_types.id = account_type_id"
    assert values(original, "SELECT name FROM account_types") == values(original, used)
    assert values(original, "SELECT currency_code FROM accounts") == {"ILS", "USD", "EUR", "GBP"}
    kinds = values(original, "SELECT DISTINCT kind FROM transactions WHERE deleted_at IS NULL")
    assert {"opening_balance", "valuation", "buy", "sell", "dividend", "reinvest", "split", "shares_in"} <= kinds
    assert values(original, "SELECT status FROM reconciliations") == {"completed", "in_progress"}
    assert values(original, "SELECT status FROM schedules") == {"active", "paused"}
    assert values(original, "SELECT is_automatic || is_variable FROM schedules") >= {"10", "00", "01"}
    assert number(original, "SELECT count(*) FROM transactions WHERE deleted_at IS NULL") > 1000
    assert number(original, "SELECT count(*) FROM transactions WHERE deleted_at IS NOT NULL") == 2
    today = date.today()  # noqa: DTZ011 - as on the clock of the user
    assert number(original, f"SELECT count(*) FROM transactions WHERE txn_date > '{today}'") >= 4
    first = values(original, "SELECT min(txn_date) FROM transactions WHERE kind = 'opening_balance'").pop()
    assert 700 < (today - date.fromisoformat(first)).days < 760
    with closing(Database(original.database)) as database, database.read() as session:
        assert read_recurring(session, today).waiting
        budget = make_report(session, "budget", Wish(date_from=date(today.year - 1, 1, 1), date_to=today))
        texts = [cell.text or "" for table in budget.tables for row in table.rows for cell in row.cells]
        assert any(text.startswith("-") for text in texts), "something was more expensive than planned"


def test_it_shows_differences_commissions_and_other_years(original: Settings, demo: Settings) -> None:
    completed = "FROM reconciliations JOIN accounts ON accounts.id = account_id WHERE status = 'completed'"
    assert values(original, f"SELECT name {completed} AND adjustment_id IS NOT NULL") == {"Rainy Day Savings"}
    assert values(original, f"SELECT name {completed} AND difference_note IS NOT NULL") == {"Harbor Bank Dollars"}
    paid_by = "SELECT name FROM security_transactions JOIN accounts ON accounts.id = fee_account_id"
    assert values(original, paid_by) == {"Harbor Bank", "Harbor Bank Dollars"}
    today = date.today()  # noqa: DTZ011 - as on the clock of the user
    with closing(Database(original.database)) as database, database.read() as session:
        wish = Wish(date_from=today - timedelta(days=364), date_to=today, compare="year")
        rows = [row for table in make_report(session, "categories", wish).tables for row in table.rows]
        change = {row.cells[0].text: to_minor(row.cells[5].text or "") for row in rows if len(row.cells) == 7}
        assert change["Supermarket"] > 0 > change["Restaurants"]
        payees = [row for table in make_report(session, "payees", wish).tables for row in table.rows]
        assert len(payees) > 30
    with closing(Database(demo.database)) as database, database.write() as session:
        [open_one] = [one.in_progress for one in list_states(session) if one.in_progress is not None]
        tick_entries(session, open_one, Ticks(is_cleared=True, posting_ids=None))
        assert read_statement(session, open_one).difference == "-3.20", "as the guide says"


@pytest.mark.parametrize("environment", [Environment.PRODUCTION, Environment.DEVELOPMENT, Environment.TEST])
def test_no_other_version_ever_gets_demo_data(environment: Environment, tmp_path: Path, demo: Settings) -> None:
    settings = installation(environment, tmp_path / "real")
    prepare_database(settings)
    assert number(settings, "SELECT count(*) FROM accounts") == 0
    before = settings.database.read_bytes()
    with pytest.raises(Problem) as problem:
        reset_demo(settings)
    assert problem.value.code == "no_demo"
    with closing(Database(settings.database)) as database, pytest.raises(Problem) as problem:
        Backups(settings, database).reset_demo()
    assert problem.value.code == "no_demo"
    wrong = Settings(Environment.DEMO, settings.home, settings.home, 0)  # PFM_HOME leads to real data
    with pytest.raises(Problem) as problem:
        reset_demo(wrong)
    assert problem.value.code == "no_demo"
    with pytest.raises(Problem) as problem:
        prepare_database(wrong)
    assert problem.value.code == "wrong_environment"
    assert settings.database.read_bytes() == before


def test_backups_of_the_demo_and_of_real_data_stay_apart(demo: Settings, tmp_path: Path) -> None:
    real = installation(Environment.PRODUCTION, tmp_path / "real")
    prepare_database(real)
    with closing(Database(demo.database)) as one, closing(Database(real.database)) as other:
        of_demo, of_real = Backups(demo, one), Backups(real, other)
        invented, genuine = of_demo.make("full"), of_real.make("portable")
        assert invented.name.startswith("PFM-DEMO-")
        assert not genuine.name.startswith("PFM-DEMO-")
        assert invented.parent != genuine.parent
        with pytest.raises(Problem, match="belongs to the demo version"):
            of_real.open(invented)
        with pytest.raises(Problem, match="belongs to the production version"):
            of_demo.open(genuine)
        of_demo.restore(of_demo.open(invented).id)  # within the demo, everything can be tried


@pytest.mark.parametrize("kind", ["full", "portable"])
def test_a_new_computer_gets_exactly_the_same_household(
    original: Settings, tmp_path: Path, kind: Kind, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both kinds of backup bring back every record and every number of every report."""
    new, today = installation(Environment.DEMO, tmp_path / "new computer"), date(2026, 12, 1)
    monkeypatch.setattr(pfm.demo, "fill", lambda path: None)  # its own demo data is not needed here
    create_database(new)
    with closing(Database(original.database)) as here, closing(Database(new.database)) as there:
        drive = tmp_path / "drive"
        shutil.copytree(Backups(original, here).make(kind).parent, drive)
        on_new = Backups(new, there)
        on_new.restore(on_new.open(next(drive.glob(f"PFM-DEMO-*-{kind}.zip"))).id)
        reports = []
        for database in (here, there):
            with database.read() as session:
                reports.append([make_report(session, name, Wish(date_to=today)) for name in get_args(Name)])
        assert reports[0] == reports[1]
    records = []
    for settings in (original, new):
        with closing(connect_file(settings.database)) as connection:
            assert integrity_problems(connection) + accounting_problems(connection) == []
            tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")]
            own = {"backup_history", "sqlite_sequence", "sqlite_stat1"}  # the backup itself is recorded after it
            records.append({name: connection.execute(f'SELECT * FROM "{name}"').fetchall() for name in {*tables} - own})
    assert records[0] == records[1]


@pytest.mark.usefixtures("quick")
def test_the_reset_on_the_page(demo: Settings) -> None:
    with serve(demo.home, Environment.DEMO) as running:
        before = number(demo, "SELECT count(*) FROM payees")
        call, old = running.as_page(), running.session()
        assert call("GET", "status")["environment"] == "demo"
        call("POST", "payees", {"name": "Somebody new", "is_active": True})
        assert number(demo, "SELECT count(*) FROM payees") == before + 1
        answer = running.page("POST", "/api/demo/reset", session=old)
        assert answer.status == 200
        assert number(demo, "SELECT count(*) FROM payees") == before
        # Numbers of records may now mean something else, so every other open page must begin again.
        assert running.page("GET", "/api/payees", session=old).status == 401
        assert running.page("GET", "/api/payees", session=answer.json["session"]).status == 200


@pytest.fixture
def port() -> Iterator[int]:
    """The usual one may be in use by the demo of the person who runs the tests."""
    with closing(loopback_socket(0)) as found:
        number = found.getsockname()[1]
    yield number


def test_starting_and_resetting_with_the_launcher(make_launcher, demo: Settings, port: int) -> None:
    launcher = make_launcher(PFM_HOME=str(demo.home), PFM_ENV="production")
    (demo.home / "config.toml").write_text(f"port = {port}\n", encoding="utf-8")
    question = "SELECT count(*) FROM payees WHERE name = 'Somebody new'"
    with closing(connect_file(demo.database)) as connection:
        connection.execute("""INSERT INTO payees (name, normalized_name, is_active, created_at, updated_at)
                              VALUES ('Somebody new', 'somebody new', 1, '', '')""")
    try:
        assert f"127.0.0.1:{port}" in launcher.ok("demo", "--no-browser")
        assert number(demo, question) == 1
        assert f"127.0.0.1:{port}" in launcher.ok("demo", "--reset", "--no-browser")
        assert number(demo, question) == 0
        assert number(demo, "SELECT count(*) FROM transactions") > 1000
    finally:
        said = launcher.ok("demo", "--stop")
    assert "The demo was stopped." in said
    assert load_settings(launcher.env).environment is Environment.PRODUCTION, "the usual commands still mean real data"
    assert "This is a demo database" in launcher.run("start", "--no-browser").stderr
    assert (ROOT / "scripts" / "macos" / "demo.command").exists()
