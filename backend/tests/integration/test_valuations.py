"""Assets that are valued by hand: docs/ACCOUNTING_RULES.md, section 8."""

import uuid
from contextlib import closing
from datetime import date, timedelta

import pytest

from household import Household, to_account, to_category
from pfm import accounts
from pfm.db.connection import connect_file
from pfm.errors import Problem
from pfm.ledger import accounting_problems, unreliable_periods
from pfm.preferences import save_preferences


@pytest.fixture
def fund(household: Household) -> int:
    return household.open_account("Fund", "Pension funds", opening_balance="100000.00")


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


def growth(household: Household, account_id: int) -> list[tuple[str, str, str]]:
    """The newest first: the value, what was paid in, and the growth."""
    return [(one.value, one.paid_in, one.growth) for one in household.valuations(account_id).valuations]


def shown(household: Household, account_id: int) -> list[tuple[str, str, str | None]]:
    rows = household.register(account_id).rows
    return [(row.kind, row.amount, row.balance) for row in rows]


def test_the_example_of_the_rules(household, fund) -> None:
    """Acceptance point 1. A contribution never counts twice, and the stated value stays."""
    bank = household.open_account()
    household.enter(bank, "-2000.00", [to_account(fund, "-2000.00")], "2026-02-10")
    stated = household.state_value(fund, "104500.00", "2026-03-31", "Statement")
    assert growth(household, fund) == [("104500.00", "102000.00", "2500.00")]
    assert household.account(fund).balance == "104500.00"

    forgotten = household.enter(bank, "-1000.00", [to_account(fund, "-1000.00")], "2026-03-20")
    assert growth(household, fund) == [("104500.00", "103000.00", "1500.00")]
    assert household.account(fund).balance == "104500.00"
    assert shown(household, fund) == [
        ("opening_balance", "100000.00", "100000.00"), ("ordinary", "2000.00", "102000.00"),
        ("ordinary", "1000.00", "103000.00"), ("valuation", "1500.00", "104500.00"),
    ]  # fmt: skip
    [row] = [row for row in household.register(fund).rows if row.kind == "valuation"]
    assert (row.transaction_id, row.stated_value, row.lines, row.comment) == (stated, "104500.00", [], "Statement")

    household.change_entry(forgotten, bank, "-400.00", [to_account(fund, "-400.00")], "2026-03-20")
    assert growth(household, fund)[0][2] == "2100.00"
    household.change_entry(forgotten, bank, "-400.00", [to_account(fund, "-400.00")], "2026-04-20")
    assert growth(household, fund)[0][2] == "2500.00"
    assert household.account(fund).balance == "104900.00"
    household.delete_entry(forgotten)
    assert household.account(fund).balance == "104500.00"
    household.restore_entry(forgotten)
    household.change_account(fund, opening_balance="90000.00")
    assert growth(household, fund)[0][2] == "12500.00"
    assert household.account(fund).balance == "104900.00"


def test_entries_of_the_same_day_count_before_the_value(household, fund) -> None:
    bank = household.open_account()
    stated = household.state_value(fund, "104500.00", "2026-03-31")
    late = household.enter(bank, "-500.00", [to_account(fund, "-500.00")], "2026-03-31")
    assert growth(household, fund) == [("104500.00", "100500.00", "4000.00")]
    assert [row[0] for row in shown(household, fund)] == ["opening_balance", "ordinary", "valuation"]
    assert not household.move_entry(late, fund, 1)
    assert not household.move_entry(stated, fund, -1)


def test_several_values(household, fund) -> None:
    """A change of one value only changes the growth until the next one."""
    bank = household.open_account()
    first = household.state_value(fund, "101000.00", "2026-01-31")
    household.enter(bank, "3000.00", [to_account(fund, "3000.00")], "2026-02-10")  # a withdrawal
    last = household.state_value(fund, "99000.00", "2026-03-31")
    assert growth(household, fund) == [("99000.00", "-3000.00", "1000.00"), ("101000.00", "100000.00", "1000.00")]
    middle = household.state_value(fund, "98500.00", "2026-02-28")
    assert [one[2] for one in growth(household, fund)] == ["500.00", "500.00", "1000.00"]
    household.change_value(first, "100500.00", "2026-01-31")
    assert [one[2] for one in growth(household, fund)] == ["500.00", "1000.00", "500.00"]
    household.change_value(middle, "98500.00", "2026-04-30")  # it is now the last one
    assert growth(household, fund) == [
        ("98500.00", "0.00", "-500.00"), ("99000.00", "-3000.00", "1500.00"), ("100500.00", "100000.00", "500.00"),
    ]  # fmt: skip
    household.delete_entry(first)
    assert growth(household, fund)[-1] == ("99000.00", "97000.00", "2000.00")
    household.restore_entry(first)
    household.delete_entry(last)
    household.erase_entry(last)
    assert growth(household, fund) == [("98500.00", "-3000.00", "1000.00"), ("100500.00", "100000.00", "500.00")]
    assert household.account(fund).balance == "98500.00"


def test_one_value_for_a_day(household, fund) -> None:
    request = {"request_id": str(uuid.uuid4())}
    stated = household.state_value(fund, "104500.00", "2026-03-31", **request)
    assert household.state_value(fund, "104500.00", "2026-03-31", **request) == stated  # the answer was lost
    with pytest.raises(Problem, match="already saved"):
        household.state_value(fund, "1.00", "2026-03-31", **request)
    with pytest.raises(Problem, match="already a value for 31/03/2026"):
        household.state_value(fund, "104600.00", "2026-03-31")
    household.delete_entry(stated)
    other = household.state_value(fund, "104600.00", "2026-03-31")
    with pytest.raises(Problem, match="already a value"):
        household.restore_entry(stated)
    second = household.state_value(fund, "104700.00", "2026-04-30")
    with pytest.raises(Problem, match="already a value"):
        household.change_value(second, "104700.00", "2026-03-31")
    household.change_value(other, "104600.00", "2026-03-31", "Now with a comment")
    assert household.valuations(fund).valuations[-1].comment == "Now with a comment"


def test_what_is_refused(household, fund) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    with pytest.raises(Problem, match="not stated by hand"):
        household.state_value(bank, "1.00", "2026-03-31")
    with pytest.raises(Problem, match="today or an earlier day"):
        household.state_value(fund, "1.00", str(date.today() + timedelta(1)))  # noqa: DTZ011
    with pytest.raises(Problem, match="begins on 01/01/2026"):
        household.state_value(fund, "1.00", "2025-12-31")
    stated = household.state_value(fund, "1.00", "2026-03-31")
    with pytest.raises(Problem, match="form of its own"):
        household.change_entry(stated, bank, "-1.00", [to_category(food, "-1.00")])
    with pytest.raises(Problem, match="form of its own"):
        household.change_value(household.pay(bank, food, "1.00"), "1.00", "2026-03-31")
    with pytest.raises(Problem, match="first entry of this account is on 31/03/2026"):
        household.change_account(fund, opening_date="2026-04-01")


def test_a_salary_with_contributions(household) -> None:
    """Acceptance point 2. The contribution is part of the income once, and in no expense."""
    bank, fund = household.open_account(), household.open_account("Fund", "Pension funds")
    salary, tax = household.add_category("Salary", "income"), household.add_category("Tax")
    employer = household.add_category("Employer contributions", "income")
    household.enter(bank, "10500.00", [
        to_category(salary, "14000.00"), to_category(tax, "-2700.00"), to_account(fund, "-800.00"),
    ], "2026-02-01")  # fmt: skip
    household.enter(fund, "900.00", [to_category(employer, "900.00")], "2026-02-01")
    assert (household.account(bank).balance, household.account(fund).balance) == ("10500.00", "1700.00")
    household.state_value(fund, "1700.00", "2026-02-28")
    assert growth(household, fund) == [("1700.00", "1700.00", "0.00")]
    household.state_value(fund, "1710.00", "2026-03-31")
    totals = """SELECT c.name, sum(p.amount_minor) FROM categories c
        JOIN active_postings p ON p.ledger_account_id = c.ledger_account_id GROUP BY c.id"""
    # Income is negative in the ledger. The growth of 10.00 is not in it.
    assert household.rows(totals) == [("Salary", -14000_00), ("Tax", 2700_00), ("Employer contributions", -900_00)]
    assert household.account(fund).balance == "1710.00"


def test_a_fund_in_another_currency(household) -> None:
    household.store_rate("3.50", "2026-03-31")
    fund = household.open_account("Fund", "Pension funds", currency_code="USD", opening_balance="1000.00",
                                  opening_rate="3.60")  # fmt: skip
    household.state_value(fund, "1100.00", "2026-03-31")
    [_, row] = household.register(fund).rows
    assert (row.amount, row.rate_is_missing) == ("100.00", False)
    assert row.recorded_rate is not None
    assert row.recorded_rate.rate == "3.5000"


def test_a_debt_that_is_valued_by_hand(household) -> None:
    fields = accounts.TypeFields(name="Other debts", ledger_class="liability", behavior="valued", is_active=True)
    with household.database.write() as session:
        accounts.create_account_type(session, fields)
    debt = household.open_account("Loan from a friend", "Other debts", opening_balance="-500.00")
    household.state_value(debt, "-520.00", "2026-03-31")
    assert growth(household, debt) == [("-520.00", "-500.00", "-20.00")]


def test_whether_the_value_can_be_relied_on(household) -> None:
    """Acceptance point 3."""
    today = date.today()  # noqa: DTZ011
    opened = today - timedelta(1000)
    fund = household.open_account("Fund", "Pension funds", opening_date=str(opened))
    bank = household.open_account(opening_date=str(opened))
    assert (household.account(bank).valued_on, household.account(bank).value_state) == (None, None)
    assert (household.account(fund).valued_on, household.account(fund).value_state) == (None, "none")
    assert [one.model_dump() for one in household.valuations(fund).unreliable] == [
        {"state": "none", "date_from": opened, "date_to": today}
    ]
    old = today - timedelta(300)
    household.state_value(fund, "5.00", str(old))
    assert (household.account(fund).valued_on, household.account(fund).value_state) == (old, "old")
    before, after = household.valuations(fund).unreliable
    assert (before.state, before.date_from, before.date_to) == ("none", opened, old - timedelta(1))
    assert (after.state, after.date_to) == ("old", today)
    with household.database.write() as session:
        save_preferences(session, old_valuation_months=12)
    assert household.account(fund).value_state == "current"
    assert len(household.valuations(fund).unreliable) == 1
    stated = household.state_value(fund, "6.00", str(today))
    assert (household.account(fund).valued_on, household.account(fund).value_state) == (today, "current")
    household.delete_entry(stated)
    assert household.account(fund).valued_on == old


def test_an_opening_balance_also_states_a_value(household) -> None:
    today = date.today()  # noqa: DTZ011
    fund = household.open_account("Fund", "Other assets", opening_date=str(today), opening_balance="7.00")
    assert (household.account(fund).valued_on, household.account(fund).value_state) == (today, "current")
    assert household.valuations(fund).unreliable == []


def test_periods() -> None:
    opened, until = date(2025, 1, 1), date(2026, 6, 30)
    stated = [date(2025, 2, 28), date(2025, 9, 3), date(2026, 5, 1)]
    found = [(one.state, one.first, one.last) for one in unreliable_periods(opened, stated, until, 6)]
    assert found == [
        ("none", date(2025, 1, 1), date(2025, 2, 27)),
        ("old", date(2025, 9, 1), date(2025, 9, 2)),
        ("old", date(2026, 3, 4), date(2026, 4, 30)),
    ]
    assert unreliable_periods(opened, [opened], date(2025, 7, 1), 6) == []
    assert unreliable_periods(opened, [], date(2024, 1, 1), 6) == []


def test_the_check_finds_a_wrong_value(household, fund) -> None:
    stated = household.state_value(fund, "104500.00", "2026-03-31")

    def problems(statement: str) -> list[str]:
        with closing(connect_file(household.database.path)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(statement)
            found = accounting_problems(connection)
            connection.execute("ROLLBACK")
            return found

    assert problems("UPDATE asset_valuations SET value_minor = 1") == [
        f"an account does not have the value that valuation {stated} states"
    ]
    assert problems("DELETE FROM asset_valuations") == [f"valuation {stated} and its account do not fit together"]
