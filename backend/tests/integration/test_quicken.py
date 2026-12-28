"""Importing from Quicken: what the files say arrives exactly once, and what is left out is always said."""

import base64
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from conftest import serve
from household import Household, to_account, to_category
from pfm import accounts
from pfm.backup.service import Backups
from pfm.config import Settings
from pfm.db.connection import Database
from pfm.errors import Problem
from pfm.quicken import service
from pfm.quicken.plan import AccountChoice, Choices
from pfm.quicken.report import QuickenReport
from pfm.quicken.values import Unreadable, find_decimal_sign, find_order, read_date, read_number

HOUSEHOLD_FILE = Path(__file__).parents[1] / "fixtures" / "fictional_quicken_household.qif"
HOUSEHOLD = HOUSEHOLD_FILE.read_bytes().replace(b"\n", b"\r\n")  # as Windows writes it


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


class Importer:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.database, self.backups = database, Backups(settings, database)

    @staticmethod
    def files(*contents: str | bytes) -> list[service.QuickenFile]:
        texts = [one.encode() if isinstance(one, str) else one for one in contents]
        return [
            service.QuickenFile(name=f"file {number}.qif", content=base64.b64encode(text).decode())
            for number, text in enumerate(texts, start=1)
        ]

    @staticmethod
    def choices(wanted: dict[str, Any]) -> Choices:
        """Most files of these tests are too short for finding out the order of the day and the month."""
        return Choices(**{"date_order": "month", **wanted})

    def look(self, *contents: str | bytes, **choices: Any) -> service.QuickenPreview:
        with self.database.read() as session:
            files = service.QuickenFiles(files=self.files(*contents), choices=self.choices(choices))
            return service.preview_files(session, files)

    def run(self, *contents: str | bytes, **choices: Any) -> QuickenReport:
        seen = self.look(*contents, **choices).seen
        wanted = service.QuickenWanted(files=self.files(*contents), choices=self.choices(choices), seen=seen)
        number = service.import_files(self.database, self.backups, wanted)
        with self.database.read() as session:
            return service.read_import(session, number).report


@pytest.fixture
def quicken(settings: Settings, database: Database) -> Importer:
    return Importer(settings, database)


def register(name: str, *records: str, kind: str = "Bank", opening: str | None = "1,000.00") -> str:
    """Every record is one line, with its fields divided by semicolons."""
    first = [f"D1/ 1'20;T{opening};POpening Balance;L[{name}]"] if opening is not None else []
    lines = [line for record in [*first, *records] for line in (*record.split(";"), "^")]
    return "\n".join(["!Account", f"N{name}", f"T{kind}", "^", f"!Type:{kind}", *lines, ""])


def details(household: Household) -> dict[str, accounts.AccountDetails]:
    with household.database.read() as session:
        return {one.name: one for one in accounts.list_accounts(session)}


def balances(household: Household) -> dict[str, str]:
    return {name: one.balance for name, one in details(household).items()}


def reasons(report: QuickenReport | service.QuickenPreview) -> list[str]:
    return [one.reason for one in report.review]


# --- A whole household --------------------------------------------------------------------------------------------


def test_a_whole_household(household: Household, quicken: Importer) -> None:
    preview = quicken.look(HOUSEHOLD, date_order=None)
    assert (preview.encoding, preview.date_order, preview.date_is_certain) == ("cp1255", "month", True)
    assert not preview.obstacles
    report = quicken.run(HOUSEHOLD)
    # Calculated by hand from the file.
    assert balances(household) == {
        "Checking": "9207.40", "Savings": "21512.40", "Visa": "0.00", "ארנק": "111.50", "Apartment": "825000.00",
        "Mortgage": "-397900.00", "Brokerage": "3698.75", "Holiday Fund": "300.00",
    }  # fmt: skip
    differences = {one.name: one.difference for one in report.accounts if one.difference != "0.00"}
    assert differences == {"Brokerage": "-15.00", "Holiday Fund": None}  # the return of capital is left out
    assert [(one.security, one.quantity, one.cost) for one in report.holdings if one.is_same] == [
        ("Example Industries", "120", "1447.20"),
        ("Fictional Fund", "102.5", "1036.25"),
    ]
    [year] = report.years
    assert (year.year, year.income, year.expenses, year.is_same) == (2000, "9590.00", "2294.10", True)
    assert (report.counts.transfers, report.counts.one_sided, report.counts.problems) == (6, 1, 2)
    assert (report.counts.records, report.counts.entries, report.counts.reconciled) == (37, 25, 6)
    with household.database.read() as session:
        shown = {one.id: one.name for one in __import__("pfm").categories.list_categories(session)}
    assert {"Groceries - Market", "ועד בית", "No category in Quicken"} <= set(shown.values())
    assert Path(report.backup).is_file()


def test_entries_keep_what_quicken_knows(household: Household, quicken: Importer) -> None:
    quicken.run(HOUSEHOLD)
    checking, visa = details(household)["Checking"].id, details(household)["Visa"].id
    rows = {(row.payee, row.amount): row for row in household.register(checking).rows}
    split = rows["Example Bank", "-3200.00"]
    assert [(line.amount, line.comment) for line in split.lines] == [
        ("-2100.00", "Principal"), ("-1050.50", None), ("-49.50", "ינואר"),
    ]  # fmt: skip
    assert (split.date, split.comment, split.clear_status) == (date(2000, 1, 20), "Monthly payment", "cleared")
    assert rows["סופר דוגמה", "-412.35"].comment == "קניות לשבת"
    assert rows["Transfer to savings", "-1500.00"].reference == "101"
    assert rows["Fictional Employer Ltd", "9500.00"].clear_status == "reconciled"
    assert sum(row.payee == "Parking" for row in household.register(checking).rows) == 2  # both of them are real
    [bistro] = [row for row in household.register(visa).rows if row.payee == "Fictional Bistro"]
    assert bistro.lines[0].comment == "Class: Summer"


def test_the_same_file_again_changes_nothing(household: Household, quicken: Importer) -> None:
    quicken.run(HOUSEHOLD)
    before = balances(household)
    household.change_account(details(household)["Checking"].id, name="My bank")  # it is still recognized
    preview = quicken.look(HOUSEHOLD)
    assert (preview.new, preview.known) == (0, 30)
    with pytest.raises(Problem) as caught:
        quicken.run(HOUSEHOLD)
    assert caught.value.code == "nothing_to_import"
    assert balances(household) == {("My bank" if name == "Checking" else name): one for name, one in before.items()}


def test_a_newer_file_adds_only_what_is_new(household: Household, quicken: Importer) -> None:
    parking = "D2/14'20;T-20.00;PParking;LCar"
    quicken.run(register("Bank", parking, parking))
    changed = "D2/14'20;T-20.00;CX;PParking lot;LCar"
    report = quicken.run(register("Bank", parking, changed, parking, "D2/15'20;T-7.00;PKiosk;LFood"))
    assert (report.counts.known, report.counts.entries) == (2, 2)
    assert balances(household) == {"Bank": "933.00"}
    # One of three was written differently in the meantime. It is not entered a second time.
    report = quicken.run(register("Bank", parking, changed, "D2/14'20;T-20.00;PNew words;LCar",
                                  "D2/15'20;T-7.00;PKiosk;LFood", "D2/16'20;T-1.00;PKiosk;LFood"))  # fmt: skip
    assert balances(household) == {"Bank": "932.00"}
    assert any("another payee" in one for one in reasons(report))


# --- Transfers ----------------------------------------------------------------------------------------------------


def test_a_transfer_is_one_entry(household: Household, quicken: Importer) -> None:
    one = register("One", "D2/ 1'20;T-100.00;L[Two]", "D2/ 1'20;T-100.00;L[Two]", "D2/ 1'20;T30.00;L[Two]")
    two = register("Two", "D2/ 1'20;T100.00;L[One]", "D2/ 1'20;T-30.00;L[One]", "D2/ 1'20;T100.00;L[One]")
    report = quicken.run(one, two)
    assert (report.counts.entries, report.counts.transfers, report.counts.one_sided) == (3, 3, 0)
    assert balances(household) == {"One": "830.00", "Two": "1170.00"}


def test_a_transfer_that_only_one_account_knows(household: Household, quicken: Importer) -> None:
    one = register("One", "D2/ 1'20;T-100.00;L[Two]", "D2/ 5'20;T-3.00;L[Two]")
    two = register("Two", "D2/ 1'20;T100.00;L[One]")
    report = quicken.run(one, two)
    assert (report.counts.transfers, report.counts.one_sided) == (1, 1)
    [item] = report.review
    assert (item.kind, item.account, item.amount) == ("one_sided", "One", "-3.00")
    assert [(check.name, check.difference) for check in report.accounts] == [("One", "0.00"), ("Two", "3.00")]
    assert report.accounts[1].reasons == ["Only in the other account: 1 transfer"]


def test_transfers_in_splits(household: Household, quicken: Importer) -> None:
    both = "D2/ 1'20;T-100.00;PBank;S[Two];$-60.00;S[Two];$-30.00;SFees;$-10.00"
    split_there = "D2/ 2'20;T-50.00;S[Two];$-40.00;SFees;$-10.00"
    one = register("One", both, split_there)
    two = register("Two", "D2/ 1'20;T90.00;L[One]", "D2/ 2'20;T45.00;S[One];$40.00;SGifts;$5.00")
    report = quicken.run(one, two)
    assert balances(household) == {"One": "850.00", "Two": "1135.00"}
    assert all(check.difference == "0.00" for check in report.accounts)
    assert report.years[0].is_same


def test_the_second_account_comes_later(household: Household, quicken: Importer) -> None:
    quicken.run(register("One", "D2/ 1'20;T-100.00;L[Two]", "D2/ 3'20;T-100.00;L[Two]"))
    assert balances(household) == {"One": "800.00", "Two": "200.00"}
    records = "D2/ 1'20;T100.00;C*;L[One]", "D2/ 3'20;T100.00;L[One]", "D3/ 1'20;T-5.00;LFees"
    report = quicken.run(register("Two", *records, opening="70.00"))
    assert balances(household) == {"One": "800.00", "Two": "265.00"}
    assert report.counts.entries == 1
    rows = household.register(details(household)["Two"].id).rows
    assert [row.clear_status for row in rows if row.amount == "100.00"] == ["cleared", "none"]


def test_currencies(household: Household, quicken: Importer) -> None:
    household.store_rate("3.5", "2020-01-31")
    one = register(
        "Shekels", "D2/ 1'20;T-350.00;L[Dollars]", "D2/ 1'20;T-70.00;L[Dollars]", "D2/ 9'20;T-35.00;L[Dollars]"
    )
    two = register("Dollars", "D2/ 1'20;T19.90;L[Shekels]", "D2/ 1'20;T100.00;L[Shekels]")
    choice = AccountChoice(name="Dollars", account_id=None, account_type_id=1, currency_code="USD")
    report = quicken.run(one, two, accounts=[choice])
    assert balances(household) == {"Shekels": "580.00", "Dollars": "1119.90"}
    [reason] = reasons(report)
    assert "that amount is missing" in reason
    assert [(check.name, check.difference) for check in report.accounts] == [("Shekels", "35.00"), ("Dollars", "0.00")]


# --- What is there already ----------------------------------------------------------------------------------------


def test_what_the_user_has_typed_is_not_doubled(household: Household, quicken: Importer) -> None:
    bank = household.open_account("Bank", opening_date="2020-01-01", opening_balance="1000.00")
    other = household.open_account("Other", opening_date="2020-01-01")
    food = household.add_category("Food")
    household.enter(bank, "-50.00", [to_category(food, "-50.00")], "2020-02-01")
    household.enter(bank, "-25.00", [to_account(other, "-25.00")], "2020-02-02")
    file = register("Bank", "D2/ 1'20;T-50.00;LFood", "D2/ 1'20;T-50.00;LFood", "D2/ 2'20;T-25.00;L[Other]")
    preview = quicken.look(file)
    assert (preview.similar, preview.left_out, preview.new) == (1, 1, 1)
    report = quicken.run(file)
    assert balances(household) == {"Bank": "875.00", "Other": "25.00"}
    assert reasons(report) == ['"\u2068Bank\u2069" already has an entry of this day with the same amount.']
    assert report.accounts[0].difference == "0.00"


def test_typed_entries_can_be_imported_anyway(household: Household, quicken: Importer) -> None:
    bank = household.open_account("Bank", opening_date="2020-01-01", opening_balance="1000.00")
    household.enter(bank, "-50.00", [to_category(household.add_category("Food"), "-50.00")], "2020-02-01")
    quicken.run(register("Bank", "D2/ 1'20;T-50.00;LFood"), with_similar=True)
    assert balances(household) == {"Bank": "900.00"}


def test_an_account_that_begins_later(household: Household, quicken: Importer) -> None:
    """Its opening balance contains everything that happened before, also transfers from other accounts."""
    household.open_account("Savings", opening_date="2020-06-01", opening_balance="500.00")
    bank = register("Bank", "D2/ 1'20;T-100.00;L[Savings]", "D7/ 1'20;T-10.00;L[Savings]")
    savings = register("Savings", "D2/ 1'20;T100.00;L[Bank]", "D7/ 1'20;T10.00;L[Bank]", opening="400.00")
    report = quicken.run(bank, savings)
    assert balances(household) == {"Bank": "890.00", "Savings": "510.00"}
    assert any("before 01/06/2020" in one for one in reasons(report))
    [first, *_] = household.register(details(household)["Bank"].id).rows[-1:] or [None]
    assert first is not None
    texts = [line.comment for row in household.register(details(household)["Bank"].id).rows for line in row.lines]
    assert "[Savings]" in texts


# --- Investments --------------------------------------------------------------------------------------------------


def invest(*records: str) -> str:
    return register("Broker", "D1/ 1'20;NXIn;T10,000.00;L[Bank]", *records, kind="Invst", opening=None)


def test_shares_move_between_accounts(household: Household, quicken: Importer) -> None:
    first = invest(
        "D1/ 2'20;NBuy;YAlpha;I10;Q60;T600.00", "D1/ 3'20;NBuy;YAlpha;I20;Q40;T800.00",
        "D2/ 1'20;NShrsOut;YAlpha;Q100", "D3/ 1'20;NStkSplit;YAlpha;Q5",
    )  # fmt: skip
    second = register(
        "New broker", "D2/ 1'20;NShrsIn;YAlpha;I10;Q60;T600.00", "D2/ 1'20;NShrsIn;YAlpha;I20;Q40;T800.00",
        "D3/ 1'20;NStkSplit;YAlpha;Q5", kind="Invst", opening=None,
    )  # fmt: skip
    report = quicken.run(first, second)
    [holding] = [one for one in report.holdings if one.quantity != "0"]
    assert (holding.account, holding.quantity, holding.quicken_quantity) == ("New broker", "50", "50")
    assert holding.cost == "1400.00"
    assert report.counts.problems == 0


# --- As Quicken 2004 writes it ------------------------------------------------------------------------------------


FUND = register(
    "Example Fund", "D3/31'20;T500.00;CX;PBalance Adjustment;LMisc", "D5/ 1'20;T200.00;PDeposit;L[Bank]",
    "D6/30'20;T-150.00;CX;PBalance Adjustment;LMisc", kind="Oth A",
)  # fmt: skip


def stated(household: Household, name: str) -> list[tuple[str, str, str, str | None]]:
    with household.database.read() as session:
        found = accounts.list_valuations(session, details(household)[name].id).valuations
    return [(f"{one.date:%d/%m}", one.value, one.growth, one.comment) for one in reversed(found)]


def test_an_updated_balance_is_a_stated_value(household: Household, quicken: Importer) -> None:
    """Quicken asks for a category when the balance is updated, but the growth of a fund is no income."""
    bank = register("Bank", "D5/ 1'20;T-200.00;PDeposit;L[Example Fund]")
    lists = "!Type:Cat\nNMisc\nE\n^\n"
    preview = quicken.look(lists + bank + FUND)
    assert [one.text for one in preview.entries] == ["Stated value", "[Example Fund]", "[Bank]", "Stated value"]
    assert any("2 updates of its balance" in note for note in preview.notes)
    report = quicken.run(lists + bank + FUND)
    assert balances(household) == {"Bank": "800.00", "Example Fund": "1550.00"}
    assert stated(household, "Example Fund") == [
        ("31/03", "1500.00", "500.00", "Balance Adjustment - Misc"),
        ("30/06", "1550.00", "-150.00", "Balance Adjustment - Misc"),
    ]
    assert (report.years, report.review) == ([], [])
    # A newer file adds the next value, also to the account that is there by now.
    later = "D9/30'20;T1,000.00;CX;PBalance Adjustment;LMisc\n^\n".replace(";", "\n")
    report = quicken.run(lists + bank + FUND + later)
    assert stated(household, "Example Fund")[2:] == [("30/09", "2550.00", "1000.00", "Balance Adjustment - Misc")]
    assert (report.counts.entries, report.counts.known) == (1, 4)
    assert {one.difference for one in report.accounts} == {"0.00"}


def test_an_updated_balance_of_an_ordinary_account_keeps_its_category(household: Household, quicken: Importer) -> None:
    report = quicken.run(register("Wallet", "D2/ 1'20;T-30.00;PBalance Adjustment;LMisc", kind="Cash"))
    assert balances(household) == {"Wallet": "970.00"}
    assert [(one.expenses, one.is_same) for one in report.years] == [("30.00", True)]


def test_an_investment_account_that_begins_with_nothing(household: Household, quicken: Importer) -> None:
    """Its opening balance has no amount at all."""
    records = "D1/ 2'20;NCash;L[Broker]", "D3/ 1'20;NBuyX;YExample Ltd;I2;Q10;T25.00;O5.00;L[Bank];$25.00"
    bank = register("Bank", "D3/ 1'20;T-25.00;PExample Ltd;L[Broker]")
    report = quicken.run(bank + register("Broker", *records, kind="Invst", opening=None))
    assert (report.review, report.counts.problems, report.counts.transfers) == ([], 0, 1)
    assert balances(household) == {"Bank": "975.00", "Broker": "0.00"}
    assert details(household)["Broker"].opening_date == date(2020, 1, 2)
    assert [(one.security, one.quantity, one.cost, one.is_same) for one in report.holdings] == [
        ("Example Ltd", "10", "25.00", True)
    ]


def test_another_record_without_an_amount_is_listed(household: Household, quicken: Importer) -> None:
    records = "D1/ 2'20;NCash;L[Broker]", "D3/ 1'20;NCash;PSomething;LMisc"
    report = quicken.run(register("Broker", *records, kind="Invst", opening=None))
    assert reasons(report) == ["A number is missing."]


def test_a_file_with_only_an_opening_balance(household: Household, quicken: Importer) -> None:
    """Quicken writes the list of all accounts into the file of every single account."""
    accounts_list = "!Account\nNBank\nTBank\n^\nNPounds\nTCash\n^\n"
    quicken.run(accounts_list + register("Bank", "D2/ 1'20;T-1.00;PShop;LFood"))
    assert balances(household) == {"Bank": "999.00", "Pounds": "0.00"}
    only_opening = accounts_list + register("Pounds", kind="Cash", opening="70.00")
    quicken.run(only_opening)
    assert balances(household) == {"Bank": "999.00", "Pounds": "70.00"}
    with pytest.raises(Problem) as caught:
        quicken.run(only_opening)
    assert caught.value.code == "nothing_to_import"


def test_prices_in_agorot(household: Household, quicken: Importer) -> None:
    report = quicken.run(
        invest("D1/ 2'20;NBuy;YAlpha;I3,512;Q100;T3,512.00", "D1/ 5'20;NSell;YAlpha;I3,600;Q50;T1,800.00")
    )
    assert report.counts.problems == 0
    with household.database.read() as session:
        [security] = __import__("pfm.investments.securities", fromlist=["x"]).list_securities(session)
    assert security.is_in_hundredths


def test_actions_that_are_not_possible(household: Household, quicken: Importer) -> None:
    file = invest(
        "D1/ 2'20;NBuy;YAlpha;I10;Q10;T100.00", "D1/ 3'20;NSell;YAlpha;I10;Q50;T500.00",
        "D1/ 4'20;NShtSell;YAlpha;I10;Q5;T50.00", "D1/ 5'20;NTeleport;YAlpha;T5.00",
        "D1/ 6'20;NShrsIn;YAlpha;Q7",
    )  # fmt: skip
    report = quicken.run(file)
    found = " ".join(reasons(report))
    assert report.counts.problems == 4
    assert "only 10 shares" in found
    assert "short selling" in found
    assert "Teleport is unknown" in found
    assert "what these shares cost" in found
    [broker] = [one for one in report.accounts if one.name == "Broker"]
    assert (broker.balance, broker.quicken_balance) == ("9900.00", "10450.00")
    assert any("not certain" in one for one in broker.reasons)


def test_shares_without_cost_only_if_the_user_wants_them(household: Household, quicken: Importer) -> None:
    file = invest("D1/ 2'20;NShrsIn;YAlpha;Q7")
    assert quicken.look(file).shares_without_cost == 1
    [holding] = quicken.run(file, shares_without_cost=True).holdings
    assert (holding.quantity, holding.cost, holding.is_same) == ("7", "0.00", True)


# --- Together with the rest of the application --------------------------------------------------------------------


def test_a_bank_statement_finds_the_entries_from_quicken(household: Household, quicken: Importer) -> None:
    quicken.run(register("Bank", "D2/ 1'20;T-50.00;PShop;LFood"))
    bank = details(household)["Bank"].id
    number = household.import_file(bank, b"Date,Amount,Description\n01/02/2020,-50.00,SHOP 123\n")
    [row] = household.imported(number).rows
    assert row.suggestion
    assert (row.suggestion.description, row.is_certain) == ("Shop", True)


def test_after_a_reset_the_same_file_can_be_imported(household: Household, quicken: Importer) -> None:
    quicken.run(HOUSEHOLD)
    before = balances(household)
    quicken.backups.reset()
    assert balances(household) == {}
    assert quicken.run(HOUSEHOLD).counts.entries == 25
    assert balances(household) == before


def test_the_backup_from_before_the_import(household: Household, quicken: Importer) -> None:
    household.open_account("Typed", opening_balance="5.00")
    report = quicken.run(HOUSEHOLD)
    quicken.backups.restore(quicken.backups.open(Path(report.backup)).id)
    assert balances(household) == {"Typed": "5.00"}


def test_the_addresses(tmp_path: Path) -> None:
    with serve(tmp_path / "home") as running:
        call = running.as_page()
        body = {
            "files": [{"name": "all.qif", "content": base64.b64encode(HOUSEHOLD).decode()}],
            "choices": Choices().model_dump(),
        }
        preview = call("POST", "quicken/preview", body, status=200)
        assert call("GET", "quicken") == []
        number = call("POST", "quicken/import", {**body, "seen": preview["seen"]})["id"]
        [one] = call("GET", "quicken")
        assert (one["id"], one["files"], one["entries"], one["review"]) == (number, ["all.qif"], 25, 2)
        assert call("GET", f"quicken/{number}")["report"]["counts"]["entries"] == 25
        assert call("GET", f"quicken/{number + 1}", status=404)["code"] == "not_found"
        log = running.log_after("imported from Quicken")
        assert not any(word in log for word in ("Checking", "Fictional", "412.35", "all.qif"))


# --- What the user has to say -------------------------------------------------------------------------------------


def test_the_order_of_day_and_month(household: Household, quicken: Importer) -> None:
    file = register("Bank", "D2/ 3'20;T-1.00;LFood")
    preview = quicken.look(file, date_order=None)
    assert not preview.date_is_certain
    assert preview.obstacles
    with pytest.raises(Problem) as caught:
        quicken.run(file, date_order=None)
    assert caught.value.code == "not_ready"
    quicken.run(file, date_order="day")
    assert [row.date for row in household.register(details(household)["Bank"].id).rows if row.lines] == [
        date(2020, 3, 2)
    ]


def test_only_what_was_seen_is_imported(household: Household, quicken: Importer) -> None:
    file = register("Bank", "D2/13'20;T-1.00;LFood")
    seen = quicken.look(file).seen
    household.open_account("Bank", opening_date="2020-01-01", opening_balance="5.00")
    wanted = service.QuickenWanted(files=quicken.files(file), choices=quicken.choices({}), seen=seen)
    with pytest.raises(Problem) as caught:
        service.import_files(quicken.database, quicken.backups, wanted)
    assert caught.value.code == "changed_meanwhile"
    assert balances(household) == {"Bank": "5.00"}


def test_a_failure_leaves_nothing(
    household: Household, quicken: Importer, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    def fail(*_: object) -> None:
        raise RuntimeError("in the middle")

    monkeypatch.setattr(service, "keep_records", fail)
    with pytest.raises(RuntimeError):
        quicken.run(HOUSEHOLD)
    assert balances(household) == {}
    monkeypatch.undo()
    assert quicken.run(HOUSEHOLD).counts.entries == 25


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"\x00\x01\x02", "no_qif"),
        (b"Date,Amount\n1,2\n", "no_qif"),
        (b"!Type:Cat\nNFood\nE\n^\n", "nothing_to_import"),
    ],
)
def test_other_files_are_refused(quicken: Importer, content: bytes, code: str) -> None:
    with pytest.raises(Problem) as caught:
        quicken.look(content)
    assert caught.value.code == code


def test_records_that_cannot_be_read_are_listed(household: Household, quicken: Importer) -> None:
    file = register("Bank", "D2/30'20;T-1.00;LFood", "D2/13'20;T-1.005;LFood", "D2/14'20;T-10.00;SFood;$-4.00",
                    "D2/15'20;T-3.00;LFood")  # fmt: skip
    report = quicken.run(file)
    assert report.counts.problems == 3
    assert balances(household) == {"Bank": "997.00"}
    [check] = report.accounts
    assert (check.records, check.imported, check.difference) == (4, 1, "10.00")
    with household.database.read() as session:
        kept = session.connection().exec_driver_sql("SELECT count(*) FROM import_rows WHERE status = 'error'").scalar()
    assert kept == 3


# --- Dates and numbers --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "order", "new_years", "expected"),
    [
        ("1/ 5'04", "month", True, date(2004, 1, 5)), ("1/ 5' 4", "month", True, date(2004, 1, 5)),
        ("12/31/99", "month", True, date(1999, 12, 31)), ("5.1.2004", "day", False, date(2004, 1, 5)),
        ("5/1/04", "day", False, date(2004, 1, 5)), ("5/1/04", "day", True, date(1904, 1, 5)),
        ("2004-01-05", "day", False, date(2004, 1, 5)), ("1/5’10", "month", True, date(2010, 1, 5)),
    ],
)  # fmt: skip
def test_dates(text: str, order: Any, new_years: bool, expected: date) -> None:
    assert read_date(text, order, new_years=new_years) == expected


@pytest.mark.parametrize("text", ["", "31/31/04", "tomorrow", "1/5", "0/5/04"])
def test_wrong_dates(text: str) -> None:
    with pytest.raises(Unreadable):
        read_date(text, "month", new_years=False)


def test_the_order_follows_from_the_dates() -> None:
    assert find_order(["1/ 5'04", "1/13'04"]) == ("month", True)
    assert find_order(["1/ 5'04", "13/ 1'04"]) == ("day", True)
    assert find_order(["1/ 5'04"]) == ("month", False)
    assert find_order(["1/13'04", "13/ 1'04"])[1] is False


@pytest.mark.parametrize(
    ("text", "places", "sign", "expected"),
    [
        ("1,234.56", 2, ".", 123456), ("-1.234,56", 2, ",", -123456), ("12 3/4", 8, ".", 1275000000),
        ("5/8", 8, ".", 62500000), ("+7", 2, ".", 700), (".5", 2, ".", 50), ("1.10000", 2, ".", 110),
    ],
)  # fmt: skip
def test_numbers(text: str, places: int, sign: Any, expected: int) -> None:
    assert read_number(text, places, sign) == expected


@pytest.mark.parametrize("text", ["", "1.005", "abc", "1/0", "1e5", "--1", "9" * 20])
def test_wrong_numbers(text: str) -> None:
    with pytest.raises(Unreadable):
        read_number(text, 2, ".")


def test_the_decimal_sign() -> None:
    assert find_decimal_sign(["1,234.50", "3.10"]) == "."
    assert find_decimal_sign(["1.234,50", "3,10"]) == ","


def test_letters(quicken: Importer) -> None:
    """Files of old Windows versions, of new ones, and with other letters."""
    text = register("עו״ש", "D2/13'20;T-1.00;Pמכולת;LFood")

    def names(content: bytes) -> list[str]:
        return [one.name for one in quicken.look(content).accounts]

    assert names(text.replace("״", '"').encode("cp1255")) == ['עו"ש']
    assert names(text.encode("utf-8")) == names(text.encode("utf-16")) == ["עו״ש"]
    preview = quicken.look(text.replace("״", '"').encode("cp1255"), encoding="cp1252")
    assert preview.accounts[0].name != 'עו"ש'
    assert {one.encoding for one in preview.letters} == {"utf-8", "cp1255", "cp1252"}
