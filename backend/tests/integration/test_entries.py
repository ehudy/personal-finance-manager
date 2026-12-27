"""Typing entries into a register: what is saved, and everything that can be refused."""

import uuid

import pytest

from household import Household, to_account, to_category
from pfm.errors import Problem
from pfm.names import quoted
from pfm.register import entries


@pytest.fixture
def bank(household: Household) -> int:
    return household.open_account("Bank A", opening_balance="1000.00")


@pytest.fixture
def food(household: Household) -> int:
    return household.add_category("Food")


def refused(code: str, action, *arguments, **options) -> Problem:
    with pytest.raises(Problem) as problem:
        action(*arguments, **options)
    assert problem.value.code == code, problem.value.title
    return problem.value


def amounts(household: Household, account_id: int) -> list[tuple[str, str]]:
    return [(row.amount, row.balance) for row in household.register(account_id).rows]


def ledger_of(household: Household, transaction_id: int) -> list[tuple]:
    """Every line as it is stored: whose it is, the amount, the value in shekels, the comment."""
    return household.rows(f"""
        SELECT coalesce(a.name, c.name), p.amount_minor, p.base_amount_minor, p.memo
        FROM postings p LEFT JOIN accounts a ON a.ledger_account_id = p.ledger_account_id
        LEFT JOIN categories c ON c.ledger_account_id = p.ledger_account_id
        WHERE transaction_id = {transaction_id} ORDER BY line_no""")


def test_an_expense_and_an_income(household, bank, food) -> None:
    salary = household.add_category("Salary", "income")
    paid = household.enter(
        bank, "-54.90", [to_category(food, "-54.90")], comment="  Bread  and milk ", reference="1041"
    )
    earned = household.enter(bank, "8000.00", [to_category(salary, "8000.00")], payee_name="Employer")
    assert ledger_of(household, paid) == [("Bank A", -5490, -5490, None), ("Food", 5490, 5490, None)]
    assert ledger_of(household, earned) == [("Bank A", 800000, 800000, None), ("Salary", -800000, -800000, None)]
    assert amounts(household, bank) == [("1000.00", "1000.00"), ("-54.90", "945.10"), ("8000.00", "8945.10")]
    row = household.register(bank).rows[1]
    assert (row.comment, row.reference, row.payee, row.kind) == ("Bread and milk", "1041", None, "ordinary")
    assert household.register(bank).rows[2].payee == "Employer"


def test_a_refund_reduces_the_expense(household, bank, food) -> None:
    household.pay(bank, food, "100.00")
    refund = household.enter(bank, "30.00", [to_category(food, "30.00")])
    assert ledger_of(household, refund) == [("Bank A", 3000, 3000, None), ("Food", -3000, -3000, None)]
    assert household.rows("SELECT sum(amount_minor) FROM active_postings WHERE ledger_account_id = 10") == [(7000,)]


def test_a_cancelled_cheque_is_kept_with_the_amount_zero(household, bank, food) -> None:
    household.enter(bank, "0.00", [to_category(food, "0.00")], reference="1042", comment="Cancelled")
    assert amounts(household, bank) == [("1000.00", "1000.00"), ("0.00", "1000.00")]


def test_a_salary_with_taxes_and_pension(household, bank) -> None:
    """One deposit with deductions. Two of its lines are accounts, whose registers show them at once."""
    salary = household.add_category("Salary", "income")
    tax, insurance = household.add_category("Income tax"), household.add_category("National insurance")
    pension = household.open_account("Pension fund", "Pension funds")
    study = household.open_account("Keren Hishtalmut", "Keren Hishtalmut")
    lines = [
        to_category(salary, "20000.00"), to_category(tax, "-3000.00"), to_category(insurance, "-1200.00"),
        to_account(pension, "-1200.00", "January"), to_account(study, "-400.00"),
    ]  # fmt: skip
    number = household.enter(bank, "14200.00", lines, "2026-02-10", payee_name="Employer", comment="Salary slip")
    assert [household.account(one).balance for one in (bank, pension, study)] == ["15200.00", "1200.00", "400.00"]
    own = household.register(bank).rows[-1]
    assert (own.amount, own.total, own.line, own.entered_in) == ("14200.00", "14200.00", None, bank)
    assert [line.model_dump() for line in own.lines] == lines
    other = household.register(pension).rows[-1]
    assert (other.transaction_id, other.amount, other.balance, other.payee) == (
        number,
        "1200.00",
        "1200.00",
        "Employer",
    )
    assert (other.entered_in, other.total, other.line, other.lines) == (bank, "14200.00", 3, own.lines)
    assert (other.comment, other.lines[3].comment) == ("Salary slip", "January")
    # The deductions can also be all of it.
    household.change_entry(
        number, bank, "0.00", [to_category(salary, "3000.00"), to_category(tax, "-3000.00")], "2026-02-10"
    )
    assert [household.account(one).balance for one in (bank, pension, study)] == ["1000.00", "0.00", "0.00"]


def test_lines_that_do_not_add_up_are_refused(household, bank, food) -> None:
    """Acceptance point 4. The difference is part of the explanation."""
    lines = [to_category(food, "-30.00"), to_category(food, "-19.99")]
    problem = refused("does_not_add_up", household.enter, bank, "-50.00", lines)
    assert problem.title == "The lines do not add up to the amount. The difference is 0.01."
    assert problem.field == "lines"
    problem = refused("does_not_add_up", household.enter, bank, "50.00", lines)
    assert "99.99" in problem.title
    assert household.rows("SELECT count(*) FROM transactions") == [(1,)]


def test_changing_an_old_entry_corrects_every_later_balance(household, bank, food) -> None:
    """Acceptance point 2."""
    old = household.pay(bank, food, "100.00", "2026-01-15")
    for day in ("2026-02-01", "2026-02-02"):
        household.pay(bank, food, "10.00", day)
    household.change_entry(old, bank, "-150.00", [to_category(food, "-150.00")], "2026-01-15")
    assert [row.balance for row in household.register(bank).rows] == ["1000.00", "850.00", "840.00", "830.00"]
    household.change_entry(old, bank, "-150.00", [to_category(food, "-150.00")], "2026-02-02")
    assert [row.balance for row in household.register(bank).rows] == ["1000.00", "990.00", "980.00", "830.00"]
    assert household.version_of(old) == 3
    household.change_entry(old, bank, "-150.00", [to_category(food, "-150.00")], "2026-02-02")
    assert household.version_of(old) == 3  # nothing was different


def test_a_transfer_is_one_entry_in_two_registers(household, bank) -> None:
    savings = household.open_account("Savings", opening_balance="5.00")
    number = household.enter(bank, "-100.00", [to_account(savings, "-100.00")], comment="Rainy days")
    assert ledger_of(household, number) == [("Bank A", -10000, -10000, None), ("Savings", 10000, 10000, None)]
    assert (amounts(household, bank)[-1], amounts(household, savings)[-1]) == (
        ("-100.00", "900.00"),
        ("100.00", "105.00"),
    )
    other = household.register(savings).rows[-1]
    assert (other.entered_in, other.line, other.comment) == (bank, 0, "Rainy days")
    # Changing it on the other side changes both, and it still belongs to the account in which it was entered.
    household.change_entry(number, savings, "80.00", [to_account(bank, "80.00")])
    assert ledger_of(household, number) == [("Bank A", -8000, -8000, None), ("Savings", 8000, 8000, None)]
    assert (household.account(bank).balance, household.account(savings).balance) == ("920.00", "85.00")
    # With a category instead of the other account, it belongs only to this one.
    interest = household.add_category("Interest", "income")
    household.change_entry(number, savings, "80.00", [to_category(interest, "80.00")])
    assert ledger_of(household, number) == [("Savings", 8000, 8000, None), ("Interest", -8000, -8000, None)]
    assert (household.account(bank).balance, len(household.register(bank).rows)) == ("1000.00", 1)


def test_an_entry_can_go_to_another_account(household, bank, food) -> None:
    """It was entered in the wrong register."""
    card = household.open_account("Card", "Credit cards")
    dollars = household.open_account("Dollars", currency_code="USD")
    lines = [to_category(food, "-5.00"), to_category(food, "-2.00", "Bread")]
    number = household.enter(bank, "-7.00", lines, comment="Weekend")
    household.change_entry(number, card, "-7.00", lines, comment="Weekend")
    assert ledger_of(household, number) == [
        ("Card", -700, -700, None), ("Food", 500, 500, None), ("Food", 200, 200, "Bread"),
    ]  # fmt: skip
    assert (household.account(bank).balance, household.account(card).balance) == ("1000.00", "-7.00")
    # In another currency, the value in shekels is not known yet.
    household.change_entry(number, dollars, "-7.00", lines, comment="Weekend")
    assert [line[2] for line in ledger_of(household, number)] == [None, None, None]
    assert (household.register(card).count, household.register(dollars).count) == (1, 2)
    # A transfer stays one. Between two currencies, it needs both amounts.
    transfer = household.enter(bank, "-9.00", [to_account(card, "-9.00")])
    refused("other_amount_missing", household.change_entry, transfer, dollars, "-9.00", [to_account(card, "-9.00")])


def test_what_a_transfer_cannot_do(household, bank, food) -> None:
    dollars = household.open_account("Dollars", currency_code="USD")
    problem = refused("same_account", household.enter, bank, "-1.00", [to_account(bank, "-1.00")])
    assert problem.title == f"{quoted('Bank A')} cannot transfer money to itself."
    problem = refused("other_amount_missing", household.enter, bank, "-1.00", [to_account(dollars, "-1.00")])
    assert problem.title == f"{quoted('Dollars')} is in USD, and {quoted('Bank A')} in ILS."
    refused("account_unavailable", household.enter, bank, "-1.00", [to_account(99, "-1.00")])
    refused("not_found", household.enter, 99, "-1.00", [to_category(food, "-1.00")])
    young = household.open_account("Young", opening_date="2026-03-01")
    problem = refused("before_opening", household.enter, bank, "-1.00", [to_account(young, "-1.00")])
    assert (problem.title, problem.field) == (f"The account {quoted('Young')} begins on 01/03/2026.", "date")


def test_an_account_in_a_foreign_currency(household, food) -> None:
    """Its entries have no value in shekels until there are exchange rates, and say so."""
    dollars = household.open_account("Dollars", currency_code="USD")
    other = household.open_account("More dollars", currency_code="USD")
    paid = household.enter(dollars, "-5.00", [to_category(food, "-5.00")])
    sent = household.enter(dollars, "-7.00", [to_account(other, "-7.00")])
    assert ledger_of(household, paid) == [("Dollars", -500, None, None), ("Food", 500, None, None)]
    assert ledger_of(household, sent) == [("Dollars", -700, None, None), ("More dollars", 700, None, None)]
    row = household.register(dollars).rows[-1]
    assert (row.rate_is_missing, row.currency_code) == (True, "USD")


def test_a_category_is_needed_and_must_be_active(household, bank, food) -> None:
    problem = refused("category_missing", household.enter, bank, "-1.00", [to_category(None, "-1.00")])
    assert problem.field == "lines"
    refused("category_unavailable", household.enter, bank, "-1.00", [to_category(99, "-1.00")])
    bread = household.add_category("Bread", parent_id=food)
    old = household.pay(bank, bread, "3.00")
    household.change_category(food, is_active=False)
    for inactive in (food, bread):
        refused("category_unavailable", household.pay, bank, inactive, "1.00")
    # An entry that has it already can still be changed.
    household.change_entry(old, bank, "-4.00", [to_category(bread, "-4.00")])
    refused("category_unavailable", household.change_entry, old, bank, "-4.00", [to_category(food, "-4.00")])


def test_payees(household, bank, food) -> None:
    """A typed name finds the payee, however it is written. A new one is created together with the entry."""
    shop = household.add_payee("Corner Shop")
    known = household.pay(bank, food, "1.00", payee_name=" corner  SHOP")
    new = household.pay(bank, food, "2.00", payee_name="Bakery 'Rye'")
    chosen = household.pay(bank, food, "3.00", payee_id=shop)
    nobody = household.pay(bank, food, "4.00", payee_name="  ")
    assert [household.payee_of(one) for one in (known, new, chosen, nobody)] == [shop, shop + 1, shop, None]
    assert household.payee(shop + 1).name == "Bakery 'Rye'"
    refused("payee_unavailable", household.pay, bank, food, "1.00", payee_id=99)
    # A refused entry leaves no payee behind.
    refused("does_not_add_up", household.enter, bank, "-2.00", [to_category(food, "-1.00")], payee_name="Nobody")
    household.change_payee(shop, is_active=False)
    assert household.payee_of(household.pay(bank, food, "5.00", payee_name="Corner Shop")) == shop
    assert household.rows("SELECT name FROM payees") == [("Corner Shop",), ("Bakery 'Rye'",)]


def test_an_entry_is_saved_only_once(household, bank, food) -> None:
    """If the answer to the first attempt was lost, the interface asks again with the same number."""
    request = str(uuid.uuid4())
    first = household.pay(bank, food, "5.00", request_id=request, payee_name="New shop")
    assert household.pay(bank, food, "5.00", request_id=request, payee_name="New shop") == first
    problem = refused("already_saved", household.pay, bank, food, "6.00", request_id=request, payee_name="New shop")
    assert problem.status == 409
    household.delete_entry(first)
    refused("already_saved", household.pay, bank, food, "5.00", request_id=request, payee_name="New shop")
    assert household.rows("SELECT count(*) FROM transactions WHERE kind = 'ordinary'") == [(1,)]


def test_a_change_from_another_tab_is_never_overwritten(household, bank, food) -> None:
    number = household.pay(bank, food, "5.00")
    household.change_entry(number, bank, "-6.00", [to_category(food, "-6.00")])
    refused("changed_meanwhile", household.change_entry, number, bank, "-7.00", [to_category(food, "-7.00")], version=1)
    with household.database.write() as session:
        refused("changed_meanwhile", entries.delete_entry, session, number, 1)
    assert household.account(bank).balance == "994.00"
    # The same change once more is not another one: perhaps only the answer was lost.
    household.change_entry(number, bank, "-6.00", [to_category(food, "-6.00")], version=1)
    assert household.version_of(number) == 2


def test_the_comment_of_a_transfer_changed_in_the_other_register(household, bank) -> None:
    savings = household.open_account("Savings")
    number = household.enter(bank, "-100.00", [to_account(savings, "-100.00", "Rent")])
    household.change_entry(number, savings, "90.00", [to_account(bank, "90.00", "for May")])
    assert ledger_of(household, number) == [("Bank A", -9000, -9000, None), ("Savings", 9000, 9000, "for May")]
    assert [household.register(one).rows[-1].lines[0].comment for one in (bank, savings)] == ["for May", "for May"]


def test_the_way_through_the_recycle_bin(household, bank) -> None:
    """Acceptance point 6: both sides disappear and come back together."""
    savings = household.open_account("Savings")
    number = household.enter(bank, "-100.00", [to_account(savings, "-100.00")], payee_name="Myself")

    def balances() -> tuple[str, ...]:
        return tuple(household.account(one).balance for one in (bank, savings))

    assert balances() == ("900.00", "100.00")
    refused("changed_meanwhile", household.restore_entry, number)
    refused("changed_meanwhile", household.erase_entry, number)
    household.delete_entry(number)
    assert balances() == ("1000.00", "0.00")
    assert (household.register(savings).count, household.everything().count) == (1, 2)
    row = household.recycle_bin().rows[0]
    assert (row.transaction_id, row.amount, row.payee, row.entered_in) == (number, "-100.00", "Myself", bank)
    assert row.deleted_at
    refused("changed_meanwhile", household.delete_entry, number)
    refused("changed_meanwhile", household.change_entry, number, bank, "-1.00", [to_account(savings, "-1.00")])
    refused("changed_meanwhile", household.move_entry, number, bank, 1)
    household.restore_entry(number)
    assert (balances(), household.recycle_bin().count) == (("900.00", "100.00"), 0)
    household.delete_entry(number)
    household.erase_entry(number)
    assert household.rows("SELECT count(*) FROM postings WHERE transaction_id = 3") == [(0,)]
    assert household.recycle_bin().count == 0


def test_emptying_the_recycle_bin(household, bank, food) -> None:
    kept = household.pay(bank, food, "1.00")
    first, *_ = [household.pay(bank, food, "2.00", in_recycle_bin=True) for _ in range(3)]
    seen = household.recycle_bin().recycle_bin
    # In another tab, one is restored and another one deleted. There are three again, but not the same ones.
    household.restore_entry(first)
    household.pay(bank, food, "3.00", in_recycle_bin=True)
    with household.database.write() as session:
        refused("changed_meanwhile", entries.empty_recycle_bin, session, seen)
    household.delete_entry(first)
    assert household.recycle_bin().count == 4
    with household.database.write() as session:
        entries.empty_recycle_bin(session, household.recycle_bin().recycle_bin)
    assert household.recycle_bin().count == 0
    assert household.rows("SELECT id FROM transactions WHERE kind = 'ordinary'") == [(kept,)]


def test_an_opening_balance_is_not_an_entry(household, bank, food) -> None:
    opening = household.register(bank).rows[0]
    assert (opening.kind, opening.lines, opening.balance) == ("opening_balance", [], "1000.00")
    for action in (
        lambda: household.change_entry(opening.transaction_id, bank, "1.00", [to_category(food, "1.00")]),
        lambda: household.delete_entry(opening.transaction_id),
        lambda: household.move_entry(opening.transaction_id, bank, 1),
    ):
        refused("opening_balance", action)


def test_moving_within_the_day(household, bank, food) -> None:
    first, second, third = (household.pay(bank, food, amount) for amount in ("1.00", "2.00", "3.00"))
    assert household.move_entry(third, bank, -1)
    assert [row.transaction_id for row in household.register(bank).rows[1:]] == [first, third, second]
    assert [row.balance for row in household.register(bank).rows] == ["1000.00", "999.00", "996.00", "994.00"]
    assert not household.move_entry(second, bank, 1)
    elsewhere = household.open_account("Savings")
    assert not household.move_entry(second, elsewhere, 1)
    assert [household.version_of(one) for one in (first, second, third)] == [1, 1, 1]
