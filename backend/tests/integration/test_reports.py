"""The reports for a fictional household. Every expected number was calculated separately, and is written down here."""

import csv
import io
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

import pytest
from openpyxl import load_workbook

from conftest import RunningApplication
from household import Household, to_account, to_category
from pfm.errors import Problem
from pfm.fields import to_minor
from pfm.preferences import save_preferences
from pfm.reports.catalog import Name, list_reports, make_report
from pfm.reports.dashboard import Dashboard, read_dashboard
from pfm.reports.files import make_file
from pfm.reports.lines import read_lines
from pfm.reports.periods import compared
from pfm.reports.report import Cell, Report, ReportTable
from pfm.reports.view import Wish

MADE_AT = datetime(2026, 7, 1, 8, 30)  # noqa: DTZ001 - as on the clock of the user


class Reports:
    """Short ways to read the reports of a household."""

    def __init__(self, household: Household) -> None:
        self.household = household

    def read(
        self, name: Name, first: str | None = "2026-01-01", last: str = "2026-06-30", today: str = "2026-07-01",
        **wish: Any,
    ) -> Report:  # fmt: skip
        with self.household.database.read() as session:
            wanted = Wish.model_validate({"date_from": first, "date_to": last} | wish)
            return make_report(session, name, wanted, date.fromisoformat(today))

    def dashboard(self, today: str) -> Dashboard:
        with self.household.database.read() as session:
            return read_dashboard(session, date.fromisoformat(today))

    def behind(self, cell: Cell) -> str:
        """The sum of the entries that a number opens."""
        assert cell.lines is not None
        with self.household.database.read() as session:
            found = read_lines(session, cell.lines)
        assert to_minor(found.total) == sum(to_minor(one.value) for one in found.lines if one.value is not None)
        return found.total


def table(report: Report, title: str) -> ReportTable:
    return next(one for one in report.tables if one.title == title)


def rows(report: Report, title: str) -> dict[str, list[str | None]]:
    """The other cells of each row by its first one."""
    return {row.cells[0].text or "": [cell.text for cell in row.cells[1:]] for row in table(report, title).rows}


def listed(report: Report, title: str) -> list[list[str | None]]:
    return [[cell.text for cell in row.cells] for row in table(report, title).rows]


def figures(report: Report) -> dict[str, str | None]:
    return {one.name: one.text for one in report.figures}


@pytest.fixture
def reports(household: Household) -> Reports:
    return Reports(household)


class Family(Reports):
    """Half a year of a household with accounts of every kind.

    Rates of the dollar: 3.50 on 01/01, 3.60 on 01/03, 3.70 on 30/06.
    """

    def __init__(self, household: Household) -> None:
        super().__init__(household)
        self.household = home = household
        for day, rate in (("2025-12-31", "3.50"), ("2026-03-01", "3.60"), ("2026-06-30", "3.70")):
            home.store_rate(rate, day)
        self.bank = home.open_account("Bank A", opening_date="2025-12-01", opening_balance="20000.00")
        self.dollars = home.open_account(
            "Dollars", opening_date="2025-12-31", opening_balance="1000.00", currency_code="USD"
        )
        self.card = home.open_account("Card", "Credit cards", opening_date="2025-12-31")
        self.deposit = home.open_account("Deposit", "Deposits", opening_date="2025-12-31")
        self.pension = home.open_account(
            "Pension", "Pension funds", opening_date="2025-12-31", opening_balance="50000.00"
        )
        self.broker = home.open_account("Broker", "Investment accounts", opening_date="2025-12-31", currency_code="USD")
        self.salary = home.add_category("Salary", "income")
        self.food = home.add_category("Food")
        self.groceries = home.add_category("Groceries", parent_id=self.food)
        self.car = home.add_category("Car")
        self.travel = home.add_category("Travel")
        for month in range(1, 7):
            home.enter(self.bank, "9000.00", [to_category(self.salary, "9000.00")], f"2026-{month:02}-01")
            home.pay(self.card, self.groceries, "1200.00", f"2026-{month:02}-10")
            home.enter(self.bank, "-1000.00", [to_account(self.card, "-1000.00")], f"2026-{month:02}-28")
        home.pay(self.bank, self.food, "300.00", "2026-02-14")
        home.pay(self.bank, self.food, "-50.00", "2026-03-14")  # a refund
        home.enter(  # one receipt with two categories
            self.bank,
            "-500.00",
            [to_category(self.car, "-400.00"), to_category(self.groceries, "-100.00")],
            "2026-04-05",
        )
        home.pay(self.bank, self.car, "77.00", "2026-04-06", in_recycle_bin=True)
        home.pay(self.dollars, self.travel, "100.00", "2026-03-20", rate="3.60")  # 360.00 ILS
        home.enter(self.bank, "-5000.00", [to_account(self.deposit, "-5000.00")], "2026-05-02")
        home.enter(self.bank, "-2000.00", [to_account(self.pension, "-2000.00")], "2026-05-03")
        home.state_value(self.pension, "53500.00", "2026-06-15")  # has grown by 1,500.00
        # 700 USD at 3.60 = 2,520.00 ILS into the account of the broker
        home.enter(self.dollars, "-700.00", [to_account(self.broker, "-700.00")], "2026-03-02")
        self.share = home.add_security("Alpha")
        home.trade("buy", self.broker, self.share, "2026-03-05", quantity="50", price="10")
        home.trade("sell", self.broker, self.share, "2026-06-30", quantity="20", price="12")
        home.trade("dividend", self.broker, self.share, "2026-06-30", amount="10", tax_withheld="2.50")
        home.type_prices("2026-06-29", Alpha="12")


@pytest.fixture
def family(household: Household) -> Family:
    return Family(household)


# What the household owns on 30/06/2026, calculated by hand.
# Bank: 20,000 + 6 x 9,000 - 6 x 1,000 - 300 + 50 - 500 - 5,000 - 2,000 = 60,250.00
# Dollars: 1,000 - 100 - 700 = 200 USD at 3.70 = 740.00
# Card: 6 x 1,200 - 6 x 1,000 = 1,200.00 owed
# Deposit: 5,000.00. Pension: 53,500.00
# Broker: cash 700 - 500 + 240 + 7.50 = 447.50 USD, and 30 shares at 12 = 360 USD; 807.50 USD at 3.70 = 2,987.75
NET_WORTH = "121277.75"


def test_net_worth_is_the_sum_of_all_accounts(family: Family) -> None:
    report = family.read("net-worth")
    assert figures(report) == {
        "Net worth": NET_WORTH, "Assets": "122477.75", "Debts": "-1200.00",
        # At the beginning: 20,000 + 1,000 x 3.50 + 50,000 = 73,500.00
        "Change since 31/12/2025": "47777.75",
    }  # fmt: skip
    assert rows(report, "Accounts on 30/06/2026") == {
        "Bank accounts": ["60990.00"], "Bank A": ["60250.00"], "Dollars": ["740.00"], "Deposits": ["5000.00"],
        "Deposit": ["5000.00"], "Credit cards": ["-1200.00"], "Card": ["-1200.00"],
        "Investment accounts": ["2987.75"], "Broker": ["2987.75"], "Pension funds": ["53500.00"],
        "Pension": ["53500.00"],
    }  # fmt: skip
    # January: 9,000 of income, less 1,200 with the card, of which 1,000 were paid.
    assert rows(report, "Over time")["January 2026"] == ["81500.00", "-200.00", "81300.00", "7800.00"]


def test_every_change_of_the_net_worth_is_explained(family: Family) -> None:
    """The proof of the net worth: docs/ACCOUNTING_RULES.md, rule 9."""
    changed = rows(family.read("net-worth"), "What changed it")
    assert changed == {
        "Net worth on 31/12/2025": ["73500.00"],
        "Income": ["54000.00"],
        "Expenses": ["-8310.00"],  # 7,200 + 300 - 50 + 500 + 360
        "Dividends": ["37.00"],  # 10 USD at 3.70
        "Tax withheld": ["-9.25"],
        "Gains and losses of sales": ["148.00"],  # 20 x (12 - 10) USD at 3.70
        "Growth of stated values": ["1500.00"],
        "Change of prices": ["222.00"],  # 30 x (12 - 10) USD at 3.70
        # Dollars: 200 x 3.70 - (3,500 - 360 - 2,520) = 120.00
        # Broker: 700 USD came at 3.60, and nothing went out: 700 x 0.10 = 70.00
        "Change of exchange rates": ["190.00"],
        "Net worth on 30/06/2026": [NET_WORTH],
    }


def test_the_documented_example(reports: Reports, household: Household) -> None:
    """docs/ACCOUNTING_RULES.md, section 6: 35,000.00 - 372.00 + 1,940.00 = 36,568.00."""
    for rate, day in (("3.50", "2025-12-31"), ("3.60", "2026-02-10"), ("3.70", "2026-03-31")):
        household.store_rate(rate, day)
    dollars = household.open_account(
        "Dollars", opening_date="2025-12-31", opening_balance="10000.00", currency_code="USD"
    )
    bank = household.open_account("Bank A", opening_date="2025-12-31")
    fees, travel = household.add_category("Bank fees"), household.add_category("Travel")
    lines = [to_account(bank, "-1000.00", other_amount="-3650.00")]
    household.enter(dollars, "-1000.00", lines, "2026-02-01", rate="3.65")
    household.pay(bank, fees, "12.00", "2026-02-01")
    household.pay(dollars, travel, "100.00", "2026-02-10")
    changed = rows(reports.read("net-worth", last="2026-03-31"), "What changed it")
    assert changed == {
        "Net worth on 31/12/2025": ["35000.00"], "Expenses": ["-372.00"], "Change of exchange rates": ["1940.00"],
        "Net worth on 31/03/2026": ["36568.00"],
    }  # fmt: skip


def test_the_proof_holds_for_every_period_and_every_choice(family: Family) -> None:
    accounts = [None, [family.bank], [family.dollars, family.broker], [family.broker], [family.pension, family.card]]
    periods = [(None, "2025-12-31"), (None, "2026-06-30"), ("2026-03-01", "2026-03-31"), ("2026-06-30", "2026-06-30")]
    for chosen in accounts:
        for first, last in periods:
            for currency in (None, "USD", "ILS"):
                for name in ("net-worth", "cash-flow"):
                    report = family.read(name, first, last, accounts=chosen, currency=currency)
                    title = "What changed it" if name == "net-worth" else "Where it came from, and where it went"
                    amounts = [to_minor(row[1] or "") for row in listed(report, title)]
                    assert sum(amounts[:-1]) == amounts[-1], (chosen, first, last, currency, name)
                    assert not report.missing


def test_balances_beside_each_other(family: Family) -> None:
    report = family.read("balances")
    found = rows(report, "By account")
    assert found["Dollars"] == ["USD", "1000.00", "-800.00", "200.00", "740.00"]
    assert found["Card"] == ["ILS", "0.00", "-1200.00", "-1200.00", "-1200.00"]
    assert found["Broker"] == ["USD", "0.00", "807.50", "807.50", "2987.75"]
    assert found["Alpha"] == ["USD", "", "", "360.00", "1332.00"]
    assert found["Net worth"][-1] == NET_WORTH
    # 200 + 807.50 USD, and everything else in shekels.
    assert rows(report, "By currency") == {
        "ILS": ["117550.00", "117550.00", "96.9"], "USD": ["1007.50", "3727.75", "3.1"],
        "Net worth": ["", NET_WORTH, ""],
    }  # fmt: skip


def test_allocation(family: Family) -> None:
    report = family.read("allocation", None)
    assert rows(report, "By type of account") == {
        "Bank accounts": ["60990.00", "49.8"], "Pension funds": ["53500.00", "43.7"], "Deposits": ["5000.00", "4.1"],
        "Investment accounts": ["2987.75", "2.4"], "Together": ["122477.75", ""],
    }  # fmt: skip
    # 447.50 USD in cash, and 360 USD in shares.
    assert rows(report, "Investments by type of security") == {
        "Cash": ["1655.75", "55.4"], "Stocks": ["1332.00", "44.6"], "Together": ["2987.75", ""],
    }  # fmt: skip


def test_income_and_expenses(family: Family) -> None:
    report = family.read("income-expenses")
    assert figures(report) == {
        "Total income": "54000.00", "Total expenses": "8310.00", "Net income": "45690.00", "Savings rate": "84.6",
    }  # fmt: skip
    assert [column.title for column in table(report, "By month").columns] == [
        "", "Income", "Expenses", "Net income", "Dividends", "Tax withheld", "Gains and losses of sales",
        "Growth of stated values",
    ]  # fmt: skip
    nothing = ["0.00"] * 4
    assert rows(report, "By month") == {
        "January 2026": ["9000.00", "1200.00", "7800.00", *nothing],
        "February 2026": ["9000.00", "1500.00", "7500.00", *nothing],
        "March 2026": ["9000.00", "1510.00", "7490.00", *nothing],  # 1,200 - 50 + 360
        "April 2026": ["9000.00", "1700.00", "7300.00", *nothing],
        "May 2026": ["9000.00", "1200.00", "7800.00", *nothing],
        "June 2026": ["9000.00", "1200.00", "7800.00", "37.00", "-9.25", "148.00", "1500.00"],
        "Together": ["54000.00", "8310.00", "45690.00", "37.00", "-9.25", "148.00", "1500.00"],
    }  # fmt: skip
    assert rows(report, "Cumulative")["March 2026"] == ["27000.00", "4210.00", "22790.00"]
    assert rows(report, "Cumulative")["June 2026"] == ["54000.00", "8310.00", "45690.00"]


def drawn(report: Report, view: str) -> dict[str, list[str | None]]:
    """The amounts of a chart."""
    return {one.name: one.amounts for one in next(one for one in report.charts if one.view == view).series}


def test_income_and_expenses_seen_in_different_ways(family: Family) -> None:
    """By month, added up, and what is left. The chart and the table say the same."""
    report = family.read("income-expenses", compare="before")
    assert [one.view for one in report.charts] == ["By month", "Cumulative", "Net income", "Comparison"]
    assert drawn(report, "By month")["Expenses"] == ["1200.00", "1500.00", "1510.00", "1700.00", "1200.00", "1200.00"]
    assert drawn(report, "Cumulative")["Expenses"][-3:] == ["5910.00", "7110.00", "8310.00"]
    assert drawn(report, "Net income") == {
        "Net income": ["7800.00", "7500.00", "7490.00", "7300.00", "7800.00", "7800.00"]
    }
    # Averages: 54,000 / 6 and 8,310 / 6
    lines = [(one.name, one.amount) for one in report.charts[0].references]
    assert lines == [("Average income", "9000.00"), ("Average expenses", "1385.00")]
    assert not any(one.references or one.current is not None for one in report.charts[1:])
    # The half year before had no income and no expenses.
    assert rows(report, "Comparison")["Net income"] == ["45690.00", "0.00", "45690.00", ""]
    assert table(report, "Comparison").columns[2].title == "01/07/2025 to 31/12/2025"


def test_the_reference_lines_of_the_user(family: Family) -> None:
    """Amounts for a month, also when the chart shows quarters. An empty one stays an average."""
    with family.household.database.write() as session:
        save_preferences(session, upper_reference="9500.00")
    [upper, lower] = family.read("income-expenses").charts[0].references
    assert (upper.name, upper.amount, lower.name) == ("Upper reference", "9500.00", "Average expenses")
    [upper, lower] = family.read("income-expenses", step="quarter").charts[0].references
    assert (upper.name, upper.amount) == ("Upper reference for 3 months", "28500.00")
    assert lower.amount == "4155.00"  # (4,210 + 4,100) / 2
    # In another currency, the amount of the user means nothing.
    assert family.read("income-expenses", currency="USD").charts[0].references[0].name == "Average income"
    with family.household.database.write() as session:
        save_preferences(session, reference_lines=False)
    assert not family.read("income-expenses").charts[0].references


def test_the_month_that_is_not_over(family: Family) -> None:
    """It is marked in the chart, in the table and in words, and is no part of an average."""
    report = family.read("income-expenses", last="2026-06-12", today="2026-06-12")
    assert [one.current for one in report.charts] == [5, 5, 5]
    assert rows(report, "By month")["June 2026 (so far)"][:3] == ["9000.00", "1200.00", "7800.00"]
    assert "June 2026 is not over yet. Its numbers end on 12/06/2026." in report.notes
    assert report.charts[0].references[1].amount == "1422.00"  # 7,110 / 5
    flow = family.read("cash-flow", last="2026-06-12", today="2026-06-12")
    assert "June 2026 (so far)" in rows(flow, "By month")
    # On its last day, a month is complete.
    assert family.read("income-expenses", today="2026-06-30").charts[0].current is None


@pytest.mark.parametrize(
    ("first", "last", "how", "expected"),
    [
        ("2026-04-01", "2026-04-30", "before", ("2026-03-01", "2026-03-31")),
        ("2026-04-01", "2026-06-30", "before", ("2026-01-01", "2026-03-31")),
        ("2025-01-01", "2025-12-31", "before", ("2024-01-01", "2024-12-31")),
        ("2026-12-01", "2026-12-25", "before", ("2026-11-01", "2026-11-25")),  # as far as this month is
        ("2026-03-01", "2026-03-30", "before", ("2026-02-01", "2026-02-28")),
        ("2026-04-10", "2026-04-19", "before", ("2026-03-31", "2026-04-09")),
        ("2026-04-01", "2026-04-30", "year", ("2025-04-01", "2025-04-30")),
        ("2028-02-01", "2028-02-29", "year", ("2027-02-01", "2027-02-28")),
    ],
)
def test_what_a_period_is_compared_with(
    first: str, last: str, how: Literal["before", "year"], expected: tuple[str, str]
) -> None:
    span = compared(date.fromisoformat(first), date.fromisoformat(last), how)
    assert (span.first.isoformat(), span.last.isoformat()) == expected


def test_a_comparison_with_any_other_time(family: Family) -> None:
    found = rows(
        family.read(
            "income-expenses", "2026-04-01", "2026-04-30",
            compare="custom", compare_from="2026-01-01", compare_to="2026-01-31",
        ),
        "Comparison",
    )  # fmt: skip
    assert found["Total expenses"] == ["1700.00", "1200.00", "500.00", "41.7"]
    for wish in ({}, {"compare_from": "2026-02-01", "compare_to": "2026-01-01"}):
        with pytest.raises(Problem) as problem:
            family.read("expenses", compare="custom", **wish)
        assert problem.value.code == "wrong_period"


def test_income_and_expenses_by_category_on_one_page(family: Family) -> None:
    report = family.read("categories")
    assert figures(report) == {"Total income": "54000.00", "Total expenses": "8310.00", "Net income": "45690.00"}
    # The receipt with a car and groceries is one entry of each, and one of all expenses.
    assert listed(report, "Expenses") == [
        ["Food", "7550.00", "90.9", "9"],  # 6 with the card, 300, the refund, and the receipt
        ["Groceries", "7300.00", "87.8", "7"],
        ["(no subcategory)", "250.00", "3.0", "2"],
        ["Car", "400.00", "4.8", "1"],
        ["Travel", "360.00", "4.3", "1"],
        ["Together", "8310.00", "", "10"],
    ]
    assert listed(report, "Income") == [["Salary", "54000.00", "100.0", "6"], ["Together", "54000.00", "", "6"]]
    assert all(one.is_list for one in report.tables)
    # Buying shares, moving money and paying a card are not here at all.
    assert family.read("categories", categories=[family.car]).tables[0].rows[-1].cells[1].text == "400.00"


def test_payees(family: Family) -> None:
    home = family.household
    home.enter(family.bank, "-80.00", [to_category(family.food, "-80.00")], "2026-05-20", payee_name="Corner Shop")
    home.enter(family.card, "-20.00", [to_category(family.car, "-20.00")], "2026-05-21", payee_name="Corner Shop")
    home.enter(family.bank, "30.00", [to_category(family.food, "30.00")], "2026-06-02", payee_name="Corner Shop")
    home.enter(family.bank, "500.00", [to_category(family.salary, "500.00")], "2026-06-03", payee_name="Employer")
    home.enter(family.bank, "-40.00", [to_account(family.deposit, "-40.00")], "2026-06-04", payee_name="Corner Shop")
    report = family.read("payees")
    assert listed(report, "By payee") == [
        ["Corner Shop", "0.00", "70.00", "-70.00", "3"],  # the transfer is no expense
        ["Employer", "500.00", "0.00", "500.00", "1"],
        ["(no payee)", "54000.00", "8310.00", "45690.00", "16"],
        ["Together", "54500.00", "8380.00", "46120.00", "20"],
    ]
    both = family.read("income-expenses")
    assert (figures(both)["Total income"], figures(both)["Total expenses"]) == ("54500.00", "8380.00")
    assert listed(family.read("payees", search="corner"), "By payee") == [
        ["Corner Shop", "0.00", "70.00", "-70.00", "3"], ["Together", "0.00", "70.00", "-70.00", "3"],
    ]  # fmt: skip
    assert rows(family.read("payees", accounts=[family.card]), "By payee")["Corner Shop"][1] == "20.00"
    assert rows(family.read("payees", categories=[family.food]), "By payee")["Corner Shop"][1] == "50.00"
    june = rows(family.read("payees", "2026-06-01", "2026-06-30", compare="before"), "By payee")
    assert june["Corner Shop"] == ["0.00", "-30.00", "30.00", "1", "0.00", "100.00", "130.00"]


def test_what_was_chosen_is_in_the_files(family: Family) -> None:
    report = family.read("payees", accounts=[family.card], categories=[family.groceries], search="x", compare="year")
    assert report.choices == [
        "Accounts: Card", "Categories: Food: Groceries", "Only names with: x",
        "Compared with: 01/01/2025 to 30/06/2025",
    ]  # fmt: skip
    sheet = load_workbook(io.BytesIO(make_file(report, "xlsx", MADE_AT)))["Summary"]
    assert [sheet.cell(row, 1).value for row in range(4, 9)] == ["Totals in ILS", *report.choices]
    lines = list(csv.reader(io.StringIO(make_file(report, "csv", MADE_AT).decode("utf-8-sig"))))
    assert [line[0] for line in lines[4:8]] == report.choices


def test_two_years_have_their_own_sums(family: Family) -> None:
    family.household.pay(family.bank, family.car, "100.00", "2025-12-20")
    found = rows(family.read("income-expenses", "2025-12-01", "2026-01-31"), "By month")
    assert found["Together in 2025"][:3] == ["0.00", "100.00", "-100.00"]
    assert found["Together in 2026"][:3] == ["9000.00", "1200.00", "7800.00"]
    assert found["Together"][:3] == ["9000.00", "1300.00", "7700.00"]


def test_expenses_by_category(family: Family) -> None:
    report = family.read("expenses")
    assert listed(report, "By category") == [
        ["Food", "7550.00", "90.9", "9"],  # 7,200 + 100 of groceries, and 300 - 50 on the category itself
        ["Groceries", "7300.00", "87.8", "7"],
        ["(no subcategory)", "250.00", "3.0", "2"],
        ["Car", "400.00", "4.8", "1"],
        ["Travel", "360.00", "4.3", "1"],
        ["Together", "8310.00", "", "10"],
    ]
    in_time = rows(report, "In time")
    assert in_time["Food"] == ["1200.00", "1500.00", "1150.00", "1300.00", "1200.00", "1200.00", "7550.00"]
    assert in_time["Together"] == ["1200.00", "1500.00", "1510.00", "1700.00", "1200.00", "1200.00", "8310.00"]


def test_income_by_category(family: Family) -> None:
    assert listed(family.read("income"), "By category") == [
        ["Salary", "54000.00", "100.0", "6"],
        ["Together", "54000.00", "", "6"],
    ]


def test_expenses_compared_with_earlier_ones(family: Family) -> None:
    before = family.read("expenses", "2026-04-01", "2026-04-30", compare="before")
    assert [column.title for column in table(before, "By category").columns][4] == "01/03/2026 to 31/03/2026"
    found = rows(before, "By category")
    assert found["Food"] == ["1300.00", "76.5", "2", "1150.00", "150.00", "13.0"]
    assert found["Car"] == ["400.00", "23.5", "1", "0.00", "400.00", ""]
    assert found["Travel"] == ["0.00", "0.0", "0", "360.00", "-360.00", "-100.0"]
    assert found["Together"] == ["1700.00", "", "2", "1510.00", "190.00", "12.6"]
    older = family.household.open_account("Older", opening_date="2025-01-01")
    family.household.pay(older, family.car, "200.00", "2025-04-20")
    year = rows(family.read("expenses", "2026-04-01", "2026-04-30", compare="year"), "By category")
    assert year["Car"] == ["400.00", "23.5", "1", "200.00", "200.00", "100.0"]


def test_filters_by_account_category_and_currency(family: Family) -> None:
    def spent(**wish: Any) -> str | None:
        return figures(family.read("expenses", **wish))["Expenses"]

    assert spent(accounts=[family.card]) == "7200.00"
    assert spent(accounts=[family.bank]) == "750.00"
    assert spent(categories=[family.food]) == "7550.00"
    assert spent(categories=[family.groceries, family.car]) == "7700.00"
    assert spent(accounts=[family.bank], categories=[family.food]) == "350.00"
    assert spent(currency="USD") == "100.00"
    assert spent(currency="ILS") == "7950.00"
    assert family.read("expenses", currency="USD").currency == "USD"


def test_cash_flow(family: Family) -> None:
    """Of the bank and the dollars. The deposit counts as cash only if the user chooses it."""
    report = family.read("cash-flow")
    assert rows(report, "Where it came from, and where it went") == {
        "Cash on 31/12/2025": ["23500.00"], "Income": ["54000.00"],
        "Expenses": ["-1110.00"],  # 300 - 50 + 500 + 360: what was paid with the card is not cash yet
        "Transfers: Credit cards": ["-6000.00"], "Transfers: Deposits": ["-5000.00"], "Investments": ["-2520.00"],
        "Transfers: Pension funds": ["-2000.00"], "Change of exchange rates": ["120.00"],
        "Cash on 30/06/2026": ["60990.00"],
    }  # fmt: skip
    assert "Cash means here: Bank A, Dollars." in report.notes
    with_deposit = family.read("cash-flow", accounts=[family.bank, family.dollars, family.deposit])
    changed = rows(with_deposit, "Where it came from, and where it went")
    assert "Transfers: Deposits" not in changed
    assert changed["Cash on 30/06/2026"] == ["65990.00"]
    march = rows(report, "Over time")["March 2026"]
    assert [column.title for column in table(report, "Over time").columns][1:] == [
        "Income", "Expenses", "Investments", "Transfers: Deposits", "Transfers: Credit cards",
        "Transfers: Pension funds", "Change of exchange rates", "At the end",
    ]  # fmt: skip
    # 1,000 USD were worth 3,500.00, and 200 are left with 720.00: 3,500 - 2,520 - 360 + 100 = 720
    assert march[:7] == ["9000.00", "-310.00", "-2520.00", "0.00", "-1000.00", "0.00", "100.00"]


def test_money_in_and_out(family: Family) -> None:
    """Every entry counts with what it did to the cash, and the sum of all is what the balances say."""
    home = family.household
    tax = home.add_category("Taxes")
    # Of a salary of 10,000, 7,000 arrive. Then 2,000 go from one cash account to the other.
    home.enter(
        family.bank, "7000.00", [to_category(family.salary, "10000.00"), to_category(tax, "-3000.00")], "2026-06-20"
    )
    home.enter(family.bank, "-2220.00", [to_account(family.dollars, "-2220.00", other_amount="-600.00")], "2026-06-21")
    report = family.read("cash-flow", compare="before")
    june = rows(report, "By month")["June 2026"]
    assert june == ["16000.00", "-1000.00", "15000.00", "44370.00"]
    assert rows(report, "By month")["Together"] == ["61050.00", "-16680.00", "44370.00", "44370.00"]
    found = figures(report)
    assert (found["Money in"], found["Money out"], found["Net cash flow"]) == ("61050.00", "-16680.00", "44370.00")
    assert drawn(report, "Net cash flow")["Net cash flow"][-1] == "15000.00"
    assert drawn(report, "Cumulative")["Cumulative net cash flow"][-1] == "44370.00"
    assert rows(report, "Comparison")["Net cash flow"][1] == "23500.00"  # the opening balances of December
    # Income and expenses still say what was earned and spent.
    assert figures(family.read("income-expenses"))["Total income"] == "64000.00"


def test_years_beside_each_other(family: Family) -> None:
    family.household.pay(family.bank, family.car, "250.00", "2025-12-20")
    report = family.read("years", "2026-01-01")
    found = listed(report, "Year by year")
    assert [column.title for column in table(report, "Year by year").columns] == [
        "", "2025", "2026", "Change to 2026", "In percent",
    ]  # fmt: skip
    assert ["Expenses", "250.00", "8310.00", "8060.00", "3224.0"] in found
    assert ["Car", "250.00", "400.00", "150.00", "60.0"] in found
    assert ["Net income", "-250.00", "45690.00", "45940.00", ""] in found
    # Both ends are lower by the 250.00 that were spent in 2025: 73,250.00 and 121,027.75.
    assert found[-1] == ["Net worth at the end", "73250.00", "121027.75", "47777.75", "65.2"]
    assert "The numbers of 2026 end on 30/06/2026. The other years are complete." in report.notes


def test_budget(family: Family) -> None:
    family.household.plan(family.food, "1000.00", 2026)
    family.household.plan(family.groceries, "900.00", 2026)
    report = family.read("budget")
    assert listed(report, "Budget for 2026") == [
        ["Food", "Monthly", "12000.00", "7550.00", "4450.00", "62.9"],
        ["Food: Groceries", "Monthly", "10800.00", "7300.00", "3500.00", "67.6"],
        ["Car", "no budget", "", "400.00", "", ""],
        ["Travel", "no budget", "", "360.00", "", ""],
    ]
    assert figures(report) == {"Spent in 2026": "8310.00"}
    assert family.read("budget", last="2027-01-31").notes == ["There is no budget for 2027."]


def test_investments(family: Family) -> None:
    report = family.read("investments")
    assert figures(report) == {
        "Value on 30/06/2026": "2987.75", "Paid in, less withdrawals": "2520.00", "Gain": "467.75",
        "Return in this time": "18.56",  # 467.75 of the 2,520.00 that were paid in at the beginning
    }  # fmt: skip
    assert rows(report, "Holdings on 30/06/2026") == {
        "Alpha": ["Broker", "30", "12.00", "2026-06-30", "300.00", "360.00", "1332.00", "252.00"],
    }  # fmt: skip
    assert rows(report, "Over time")["June 2026"] == ["1655.75", "1332.00", "2987.75"]
    assert rows(report, "Over time")["February 2026"] == ["0.00", "0.00", "0.00"]


def test_gains_and_every_sale(family: Family) -> None:
    report = family.read("gains")
    # Realized: 240 USD at 3.70 less 200 USD at 3.60 = 168.00, of which 148.00 by the price.
    # Unrealized: 360 USD at 3.70 less 300 USD at 3.60 = 252.00
    assert rows(report, "By security") == {
        "Alpha": ["Broker", "168.00", "252.00", "37.00", "0.00", "0.00", "9.25"],
        "Together": ["", "168.00", "252.00", "37.00", "0.00", "0.00", "9.25"],
    }
    assert listed(report, "Sales") == [
        ["2026-06-30", "Alpha", "Broker", "20", "200.00", "240.00", "40.00", "148.00", "20.00", "168.00"],
        ["Together", "", "", "", "", "", "", "148.00", "20.00", "168.00"],
    ]
    assert figures(report)["Dividends after tax"] == "27.75"
    assert not listed(family.read("gains", last="2026-06-29"), "Sales")


NAMES = [one.name for one in list_reports()]


def every_cell(report: Report) -> Iterator[tuple[str, Cell]]:
    for one in report.tables:
        for row in one.rows:
            yield from ((f"{one.title}: {row.cells[0].text}", cell) for cell in row.cells if cell.lines is not None)


@pytest.mark.parametrize("name", NAMES)
def test_every_number_is_the_sum_of_what_it_opens(family: Family, name: Name) -> None:
    family.household.plan(family.food, "1000.00", 2026)
    wishes: list[dict[str, Any]] = [
        {}, {"compare": "before", "step": "quarter"}, {"currency": "USD", "compare": "before"},
        {"accounts": [family.bank, family.broker]},
        {"categories": [family.food]}, {"accounts": [family.dollars], "categories": [family.travel, family.car]},
    ]  # fmt: skip
    count = 0
    for wish in wishes:
        for place, cell in every_cell(family.read(name, **wish)):
            assert family.behind(cell) == cell.text, (place, wish)
            count += 1
    assert count or name in {"allocation", "investments", "gains"}


@pytest.mark.parametrize("name", NAMES)
def test_the_files_contain_the_numbers_of_the_page(family: Family, name: Name) -> None:
    family.household.plan(family.food, "1000.00", 2026)
    report = family.read(name)
    book = load_workbook(io.BytesIO(make_file(report, "xlsx", MADE_AT)))
    assert book.sheetnames[0] == "Summary"
    lines = list(csv.reader(io.StringIO(make_file(report, "csv", MADE_AT).decode("utf-8-sig"))))
    assert lines[:3] == [[report.title], [report.period], ["Made on 01/07/2026, 08:30"]]
    for one, sheet in zip(report.tables, book.worksheets[1:], strict=True):
        begin = lines.index([one.title]) + 2
        for number, row in enumerate(one.rows):
            for place, (column, cell) in enumerate(zip(one.columns, row.cells, strict=True)):
                in_sheet, in_text = sheet.cell(number + 2, place + 1).value, lines[begin + number][place]
                if column.kind in {"money", "percent", "number"} and cell.text:
                    assert Decimal(str(in_sheet)) == Decimal(in_text) == Decimal(cell.text)
                elif column.kind != "date":
                    assert (in_sheet or "") == in_text == cell.text


def test_a_name_never_becomes_a_formula(reports: Reports, household: Household) -> None:
    bank = household.open_account()
    household.pay(bank, household.add_category("=1+1"), "10.00")
    household.pay(bank, household.add_category("\u05de\u05d6\u05d5\u05df"), "20.00")
    report = reports.read("expenses")
    sheet = load_workbook(io.BytesIO(make_file(report, "xlsx", MADE_AT))).worksheets[1]
    assert (sheet["A3"].value, sheet["A3"].data_type) == ("=1+1", "s")
    text = make_file(report, "csv", MADE_AT)
    assert text.startswith(b"\xef\xbb\xbf")
    assert "'=1+1,10.00" in text.decode("utf-8-sig")
    assert "\u05de\u05d6\u05d5\u05df,20.00" in text.decode("utf-8-sig")


def test_what_is_missing_is_said(reports: Reports, household: Household) -> None:
    """Without a rate or a price, a report never shows a complete number that is none."""
    bank = household.open_account("Bank A", opening_date="2025-12-31", opening_balance="1000.00")
    euros = household.open_account("Euros", opening_date="2025-12-31", currency_code="EUR")
    broker = household.open_account("Broker", "Investment accounts", opening_date="2025-12-31")
    share, food = household.add_security("Alpha", "ILS"), household.add_category("Food")
    household.enter(euros, "50.00", [to_category(household.add_category("Gifts", "income"), "50.00")], "2026-02-01")
    household.pay(euros, food, "20.00", "2026-02-02")
    household.pay(bank, food, "100.00", "2026-02-02")
    household.enter(bank, "-500.00", [to_account(broker, "-500.00")], "2026-02-03")
    household.trade("shares_in", broker, share, "2026-02-04", quantity="10", amount="300", acquired_on="2025-02-04")
    no_rate = "There is no exchange rate for EUR on or before 30/06/2026. What needs it is left out."
    no_price = 'There is no price for "\u2068Alpha\u2069" on or before 30/06/2026. Its cost is used instead.'
    for name in ("net-worth", "balances", "allocation"):
        report = reports.read(name)
        assert no_rate in report.missing
        assert no_price in report.missing
    worth = reports.read("net-worth")
    assert figures(worth)["Net worth"] == "1200.00"  # 1,000 - 100 + 300
    assert any("An account has no exchange rate on the first or the last day" in one for one in worth.missing)
    assert rows(reports.read("balances"), "By account")["Euros"] == ["EUR", "0.00", "30.00", "30.00", None]
    assert reports.read("expenses").missing == ["One expense has no exchange rate, and is not in the numbers."]
    assert figures(reports.read("expenses", currency="EUR")) == {"Expenses": "20.00"}
    assert reports.read("income-expenses").missing == [
        "One income entry has no exchange rate, and is not in the numbers.",
        "One expense has no exchange rate, and is not in the numbers.",
    ]
    assert no_rate in reports.read("cash-flow").missing
    assert reports.read("gains").tables


def test_an_adjustment_is_neither_income_nor_expense(reports: Reports, household: Household) -> None:
    """It has its own line wherever a balance is explained, and is in no sum of income or expenses."""
    bank = household.open_account("Bank A", opening_date="2025-12-31", opening_balance="1000.00")
    household.pay(bank, household.add_category("Food"), "100.00", "2026-01-05")
    number = household.begin_statement(bank, "1000.00", "870.00", "2026-01-31")
    household.tick(number)
    household.complete(number, "-30.00", "Unknown", adjustment="-30.00")
    worth, flow = reports.read("net-worth"), reports.read("cash-flow")
    assert (worth.missing, flow.missing) == ([], [])
    assert rows(worth, "What changed it") == {
        "Net worth on 31/12/2025": ["1000.00"], "Expenses": ["-100.00"], "Reconciliation adjustments": ["-30.00"],
        "Net worth on 30/06/2026": ["870.00"],
    }  # fmt: skip
    assert rows(flow, "Where it came from, and where it went")["Reconciliation adjustments"] == ["-30.00"]
    assert figures(reports.read("income-expenses"))["Total expenses"] == "100.00"
    assert figures(reports.read("expenses")) == {"Expenses": "100.00"}


def test_a_value_that_was_never_stated(reports: Reports, household: Household) -> None:
    bank = household.open_account("Bank A", opening_date="2025-12-31", opening_balance="1000.00")
    fund = household.open_account("Fund", "Pension funds", opening_date="2025-12-31")
    household.enter(bank, "-400.00", [to_account(fund, "-400.00")], "2026-02-01")
    for name in ("net-worth", "balances", "allocation"):
        report = reports.read(name)
        assert any("Fund" in one and "was not stated" in one for one in report.missing), name
        assert "Fund" in estimated(report)
    assert figures(reports.read("net-worth"))["Net worth"] == "1000.00"


def estimated(report: Report) -> set[str]:
    """The names of the rows with an estimate, and "Figure: ..." for the numbers at the top."""
    of_rows = {
        str(row.cells[0].text) for one in report.tables for row in one.rows if any(c.is_estimate for c in row.cells)
    }
    return of_rows | {f"Figure: {one.name}" for one in report.figures if one.is_estimate}


def test_every_estimate_is_marked_where_it_stands(family: Family) -> None:
    """Also each sum that contains one, and also in the files."""
    for name in ("balances", "allocation", "years"):
        assert not estimated(family.read(name)), name
    old_price = {"April 2026", "May 2026"}  # the last one is of March, and the next one of June
    assert estimated(family.read("net-worth")) == estimated(family.read("investments")) == old_price
    second = family.household.add_security("Beta", currency="USD")
    family.household.trade(
        "shares_in", family.broker, second, "2026-06-30", quantity="1", amount="100", acquired_on="2026-06-30"
    )
    worth = estimated(family.read("net-worth"))
    assert worth >= {
        "Figure: Net worth",
        "Figure: Assets",
        "Net worth on 30/06/2026",
        "June 2026",
        "Investment accounts",
        "Broker",
    }
    assert not worth & {"Net worth on 31/12/2025", "March 2026", "Bank A", "Figure: Debts", "Expenses", "Bank accounts"}
    assert estimated(family.read("balances")) >= {"Beta", "Broker", "USD", "Net worth"}
    assert not estimated(family.read("balances")) & {"Alpha", "Cash", "ILS", "Pension"}
    assert estimated(family.read("allocation")) >= {"Stocks", "USD", "Broker", "Together", "Investment accounts"}
    assert estimated(family.read("investments")) >= {"Figure: Value on 30/06/2026", "June 2026"}
    assert estimated(family.read("years")) == {"Net worth at the end"}
    assert not estimated(family.read("expenses"))
    lines = make_file(family.read("balances"), "csv", datetime(2026, 7, 1, tzinfo=UTC)).decode("utf-8-sig").splitlines()
    assert any(line.startswith("Beta,") and "On 30/06/2026, Value" in line for line in lines)
    assert any(line.startswith("Alpha,") and line.endswith(",") for line in lines)


def test_old_values_are_marked(family: Family) -> None:
    notes = family.read("net-worth", last="2027-06-30").notes
    assert "The exchange rate for USD on 30/06/2027 is an old one, of 30/06/2026." in notes
    assert any(one.startswith("The price of") and one.endswith("is an old one, of 30/06/2026.") for one in notes)
    assert any("Pension" in one and "15/06/2026" in one for one in notes)
    assert estimated(family.read("net-worth", last="2027-06-30")) >= {"Pension", "Broker", "Figure: Net worth"}


def test_wrong_wishes(family: Family) -> None:
    def refused(**wish: Any) -> str:
        with pytest.raises(Problem) as problem:
            family.read("expenses", **wish)
        return problem.value.code

    assert refused(first="2026-07-01") == "wrong_period"
    assert refused(first="1950-01-01", step="month") == "too_many_periods"
    assert refused(accounts=[999]) == refused(categories=[999]) == "not_found"
    assert refused(currency="XXX") == "currency_unavailable"


def test_an_empty_household_has_empty_reports(reports: Reports) -> None:
    for name in NAMES:
        report = reports.read(name, None)
        assert make_file(report, "xlsx", MADE_AT)
        assert make_file(report, "csv", MADE_AT)
        assert not report.missing
    assert reports.dashboard("2026-06-30").net_worth == "0.00"


def test_dashboard(family: Family) -> None:
    home = family.household
    home.plan(family.food, "1250.00", 2026)
    home.plan(family.car, "10.00", 2026)
    home.reconcile(family.deposit, "0.00", "5000.00", "2026-05-03")
    home.pay(family.deposit, family.car, "15.00", "2026-05-04")
    page = family.dashboard("2026-06-30")
    # The deposit has paid 15.00 for the car.
    assert (page.net_worth, page.assets, page.debts) == ("121262.75", "122462.75", "-1200.00")
    assert (page.cash, page.investments, page.long_term) == ("60990.00", "2987.75", "53500.00")
    worth = {one.date: one for one in (page, family.dashboard("2026-05-31"))}
    before = to_minor(worth[date(2026, 5, 31)].net_worth)
    assert to_minor(page.net_worth) - before == to_minor(page.change)
    assert (len(page.worth.labels), page.worth.labels[-1]) == (13, "June 2026")
    assert page.worth.series[0].amounts[-1] == page.net_worth
    assert page.months.labels[0] == "July 2025"
    assert [one.amounts[-2:] for one in page.months.series] == [["9000.00", "9000.00"], ["1215.00", "1200.00"]]
    [food] = page.spending
    assert (food.name, food.amount, food.before) == ("Food", "1200.00", "1200.00")
    assert family.behind(Cell(text=None, lines=food.lines)) == "1200.00"
    assert [(one.name, one.period.state) for one in page.budgets] == [("Food", "near")]
    [due] = page.reconciliation
    assert (due.name, due.reason, due.last) == ("Deposit", "due", date(2026, 5, 3))
    assert page.recent[0].date == date(2026, 6, 30)
    assert not page.missing


def test_by_the_interface(household: Household, running_household: RunningApplication) -> None:
    bank, call = household.open_account(), running_household.as_page()
    names = [one["name"] for one in call("GET", "reports")]
    assert names == NAMES
    for name in names:
        assert call("GET", f"reports/{name}?date_to=2026-12-31&accounts={bank}")["title"]
    assert call("GET", "dashboard")["base_currency"] == "ILS"
    call("GET", "reports/nothing?date_to=2026-12-31", status=422)
    call("GET", "reports/expenses?date_to=2026-12-31&other=1", status=422)
    address = "/api/reports/expenses/file?date_to=2026-12-31&format=csv"
    file = running_household.page("GET", address, session=running_household.session())
    assert file.headers["content-disposition"] == 'attachment; filename="expenses-2026-12-31.csv"'
    assert file.body.startswith(b"\xef\xbb\xbfExpenses")
