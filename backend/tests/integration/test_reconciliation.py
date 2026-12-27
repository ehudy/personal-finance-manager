"""Reconciling with statements: docs/ACCOUNTING_RULES.md, sections 9 and 10."""

from collections.abc import Callable

import pytest

from household import Household, to_account, to_category
from pfm.db.connection import connect_file
from pfm.db.models import Transaction
from pfm.errors import Problem
from pfm.ledger import accounting_problems
from pfm.names import quoted
from pfm.reconciliation import statements


@pytest.fixture
def bank(household: Household) -> int:
    return household.open_account(opening_balance="1000.00")


@pytest.fixture
def food(household: Household) -> int:
    return household.add_category("Food")


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


def marks(household: Household, account_id: int) -> list[str]:
    return [row.clear_status for row in household.register(account_id).rows if row.kind != "opening_balance"]


def agreed(action: Callable[[str | None], None]) -> Problem:
    """The user is asked, looks at the list, and agrees."""
    with pytest.raises(Problem) as asked:
        action(None)
    assert asked.value.code == "reconciled"
    action(asked.value.confirmation)
    return asked.value


def test_matching_entries_leave_no_difference(household, bank, food) -> None:
    """Acceptance point 1."""
    shop, salary = household.pay(bank, food, "50.00", "2026-01-05"), household.pay(bank, food, "-300.00", "2026-01-10")
    later = household.pay(bank, food, "7.00", "2026-02-02")
    assert household.statements(bank).next.model_dump(mode="json") == {
        "statement_start": "2026-01-01", "opening_balance": "1000.00",
    }  # fmt: skip
    number = household.begin_statement(bank, "1000.00", "1250.00", "2026-01-31")
    assert household.statement(number).difference == "250.00"
    household.tick(number, shop, later)  # the later one cannot be on this statement
    now = household.statement(number)
    assert (now.entries, now.cleared_balance, now.difference, now.other_entries) == (1, "950.00", "300.00", 1)
    household.tick(number, salary)
    now = household.statement(number)
    assert (now.cleared_balance, now.difference, now.other_entries) == ("1250.00", "0.00", 0)
    assert marks(household, bank) == ["cleared", "cleared", "none"]
    household.complete(number)
    now = household.statement(number)
    assert (now.status, now.entries, now.difference, now.note, now.is_latest) == ("completed", 2, "0.00", None, True)
    assert marks(household, bank) == ["reconciled", "reconciled", "none"]
    following = household.statements(bank)
    assert (str(following.next.statement_start), following.next.opening_balance) == ("2026-02-01", "1250.00")
    assert (following.reconciled_balance, following.changes) == ("1250.00", [])


def test_ticks_stay_until_later(household, bank, food) -> None:
    first, second = (household.pay(bank, food, amount, "2026-01-05") for amount in ("1.00", "2.00"))
    number = household.begin_statement(bank, "1000.00", "997.00", "2026-01-31")
    household.tick(number)
    household.tick(number, first, is_cleared=False)
    assert marks(household, bank) == ["none", "cleared"]
    with household.database.write() as session:
        statements.delete_statement(session, number)
    assert marks(household, bank) == ["none", "cleared"]
    number = household.begin_statement(bank, "1000.00", "998.00", "2026-01-20")  # and are there in the next one
    assert household.statement(number).difference == "0.00"
    household.tick(number, is_cleared=False)
    assert marks(household, bank) == ["none", "none"]
    assert second in {row.transaction_id for row in household.register(bank, unreconciled_until="2026-01-20").rows}


def test_the_two_sides_of_a_transfer_are_separate(household, bank) -> None:
    """Acceptance point 2."""
    savings = household.open_account("Savings", "Savings")
    moved = household.enter(bank, "-200.00", [to_account(savings, "-200.00")], "2026-01-05")
    household.reconcile(bank, "1000.00", "800.00", "2026-01-31", moved)
    assert (marks(household, bank), marks(household, savings)) == (["reconciled"], ["none"])
    number = household.begin_statement(savings, "0.00", "200.00", "2026-01-31")
    assert household.statement(number).other_entries == 1
    household.tick(number, moved)
    household.complete(number)
    # A change of the amount concerns both statements. The user is told about each of them.
    entry = (savings, "250.00", [to_account(bank, "250.00")], "2026-01-05")
    problem = agreed(lambda confirmed: household.change_entry(moved, *entry, confirmed=confirmed))
    assert [line.split(" up to")[0] for line in problem.details] == [
        f"The statement of {quoted(name)}" for name in ("Bank A", "Savings")
    ]
    assert all(line.endswith("has to be checked again.") for line in problem.details)
    assert [one.statements[0].status for one in map(household.statements, (bank, savings))] == ["needs_review"] * 2


def test_what_the_statement_does_not_contain_can_change(household, bank, food) -> None:
    """Acceptance point 3, first half: a warning, but the statement still fits."""
    shop, other = household.pay(bank, food, "50.00", "2026-01-05"), household.add_category("Household")
    number = household.reconcile(bank, "1000.00", "950.00", "2026-01-31", shop)
    entry = (bank, "-50.00", [to_category(other, "-50.00")], "2026-01-05")
    problem = agreed(lambda confirmed: household.change_entry(shop, *entry, payee_name="Shop", confirmed=confirmed))
    fits = "still fits: date, amount and account stay the same."
    assert problem.details == [f"The statement of {quoted('Bank A')} up to 31/01/2026 {fits}"]
    assert household.statement(number).status == "completed"
    household.change_entry(shop, *entry, payee_name="Shop")  # nothing is different, so there is nothing to ask


@pytest.mark.parametrize("what", ["amount", "date", "account", "deleted"])
def test_a_changed_entry_has_to_be_checked_again(household, bank, food, what: str) -> None:
    """Acceptance point 3, second half."""
    cash = household.open_account("Cash", "Cash")
    shop = household.pay(bank, food, "50.00", "2026-01-05", payee_name="Shop")
    rest = household.pay(bank, food, "8.00", "2026-01-06")
    number = household.reconcile(bank, "1000.00", "942.00", "2026-01-31", shop, rest)
    account, amount, day = bank, "-50.00", "2026-01-05"
    account = cash if what == "account" else account
    amount = "-55.00" if what == "amount" else amount
    day = "2026-01-07" if what == "date" else day

    def act(confirmed: str | None) -> None:
        if what == "deleted":
            household.delete_entry(shop, confirmed)
        else:
            entry = account, amount, [to_category(food, amount)], day
            household.change_entry(shop, *entry, payee_name="Shop", confirmed=confirmed)

    agreed(act)
    now = household.statement(number)
    [change] = now.changes
    difference = {"amount": "5.00", "date": "0.00"}.get(what, "-50.00")
    assert (now.status, now.difference) == ("needs_review", difference)
    assert (change.description, change.amount) == ("Shop", "-50.00")
    assert (change.transaction_id is None) == (what in {"account", "deleted"})
    assert household.statements(bank).changes == [change]

    with pytest.raises(Problem, match="have changed"):
        household.confirm_review(number, "1.00", "I see something else")
    if difference != "0.00":
        with pytest.raises(Problem, match="still a difference"):
            household.confirm_review(number, difference)
    household.confirm_review(number, difference, "The shop returned it")
    now = household.statement(number)
    assert (now.status, now.difference, now.changes) == ("completed", difference, [])
    assert now.note == (None if difference == "0.00" else "The shop returned it")
    if what == "deleted":
        household.restore_entry(shop)  # it is an entry like any other, and belongs to no statement
        assert marks(household, bank) == ["none", "reconciled"]


def test_a_deleted_entry_that_returns_fits_again(household, bank, food) -> None:
    shop = household.pay(bank, food, "50.00", "2026-01-05")
    number = household.reconcile(bank, "1000.00", "950.00", "2026-01-31", shop)
    agreed(lambda confirmed: household.delete_entry(shop, confirmed))
    household.restore_entry(shop)
    now = household.statement(number)
    assert (now.status, now.difference, now.changes) == ("needs_review", "0.00", [])
    household.confirm_review(number)
    assert household.statement(number).entries == 1


def test_an_erased_entry_stays_in_the_history(household, bank, food) -> None:
    shop = household.pay(bank, food, "50.00", "2026-01-05", payee_name="Shop")
    number = household.reconcile(bank, "1000.00", "950.00", "2026-01-31", shop)
    agreed(lambda confirmed: household.delete_entry(shop, confirmed))
    household.erase_entry(shop)
    [change] = household.statement(number).changes
    assert (change.description, change.amount, change.now_amount) == ("Shop", "-50.00", None)


def test_a_difference_needs_a_reason_and_makes_no_entry(household, bank, food) -> None:
    household.pay(bank, food, "50.00", "2026-01-05")
    number = household.begin_statement(bank, "1000.00", "945.00", "2026-01-31")
    household.tick(number)
    with pytest.raises(Problem, match=r"still a difference of -5\.00") as refused:
        household.complete(number, "-5.00")
    assert refused.value.field == "note"
    with pytest.raises(Problem, match="have changed"):
        household.complete(number)  # the page still showed another state
    assert marks(household, bank) == ["cleared"]
    household.complete(number, "-5.00", "A fee that the bank will return")
    now = household.statement(number)
    assert (now.status, now.difference, now.note) == ("completed", "-5.00", "A fee that the bank will return")
    assert household.register(bank).count == 2  # the opening balance and the purchase
    following = household.statements(bank)
    assert (following.next.opening_balance, following.reconciled_balance) == ("945.00", "950.00")


def test_an_adjustment_balances_the_statement(household, bank, food) -> None:
    """A real entry on the closing date, linked to the statement, and neither income nor expense."""
    shop = household.pay(bank, food, "50.00", "2026-01-05")
    number = household.begin_statement(bank, "1000.00", "945.00", "2026-01-31")
    household.tick(number, shop)
    now = household.statement(number)
    assert (now.difference, now.needed_adjustment, now.adjustment) == ("-5.00", "-5.00", None)
    with pytest.raises(Problem, match="needs a reason"):
        household.complete(number, "-5.00", adjustment="-5.00")
    with pytest.raises(Problem, match="have changed"):
        household.complete(number, "-5.00", "Unknown", adjustment="-4.00")
    assert household.register(bank).count == 2  # nothing was made
    household.complete(number, "-5.00", "Unknown fee of the bank", adjustment="-5.00")
    now = household.statement(number)
    assert (now.status, now.entries, now.difference, now.note) == ("completed", 2, "0.00", None)
    assert now.adjustment is not None
    row = next(row for row in household.register(bank).rows if row.transaction_id == now.adjustment.transaction_id)
    assert (str(row.date), row.amount, row.balance, row.comment) == (
        "2026-01-31", "-5.00", "945.00", "Unknown fee of the bank",
    )  # fmt: skip
    assert (row.kind, row.clear_status, row.lines[0].is_adjustment, row.lines[0].category_id) == (
        "ordinary", "reconciled", True, None,
    )  # fmt: skip
    assert household.statements(bank).reconciled_balance == household.statements(bank).next.opening_balance == "945.00"
    assert household.register(bank, search="reconciliation adjustment").count == 1
    with pytest.raises(Problem, match="has changed"):  # asking twice makes no second one
        household.complete(number, "-5.00", "Unknown fee of the bank", adjustment="-5.00")


def test_an_adjustment_is_never_made_twice(household, bank, food) -> None:
    shop, late = household.pay(bank, food, "50.00", "2026-01-05"), household.pay(bank, food, "3.00", "2026-01-06")
    number = household.begin_statement(bank, "1000.00", "945.00", "2026-01-31")
    household.tick(number, shop)
    household.complete(number, "-5.00", "Unknown", adjustment="-5.00")
    made = household.statement(number).adjustment
    assert made is not None
    household.reopen(number)
    now = household.statement(number)
    assert (now.adjustment, now.difference, now.needed_adjustment) == (made, "0.00", "-5.00")
    household.tick(number, late)  # a part of it is found
    now = household.statement(number)
    assert (now.difference, now.needed_adjustment) == ("3.00", "-2.00")
    household.complete(number, "3.00", "The rest is unknown", adjustment="-2.00")
    changed = household.statement(number).adjustment
    assert changed is not None
    assert (changed.transaction_id, changed.amount, changed.reason) == (
        made.transaction_id, "-2.00", "The rest is unknown",
    )  # fmt: skip
    assert household.register(bank, search="adjustment").count == 1
    # Without its statement, it stays, and the next statement takes it.
    household.reopen(number)
    with household.database.write() as session:
        statements.delete_statement(session, number)
    number = household.begin_statement(bank, "1000.00", "947.00", "2026-01-31")
    now = household.statement(number)
    assert now.adjustment is not None
    assert (now.adjustment.transaction_id, now.needed_adjustment) == (made.transaction_id, "0.00")
    household.complete(number, now.difference, adjustment="0.00")  # everything is explained
    now = household.statement(number)
    assert (now.status, now.difference, now.adjustment) == ("completed", "0.00", None)
    assert household.register(bank, search="adjustment").count == 0


@pytest.mark.parametrize("what", ["deleted", "changed", "explained"])
def test_an_adjustment_can_be_changed_like_every_reconciled_entry(household, bank, food, what: str) -> None:
    number = household.begin_statement(bank, "1000.00", "995.00", "2026-01-31")
    household.complete(number, "-5.00", "Unknown", adjustment="-5.00")
    made = household.statement(number).adjustment
    assert made is not None
    entry = made.transaction_id
    line = {"category_id": None, "account_id": None, "is_adjustment": True, "other_amount": None, "comment": None}
    if what == "deleted":
        agreed(lambda confirmed: household.delete_entry(entry, confirmed))
        assert (household.statement(number).status, household.statement(number).difference) == ("needs_review", "-5.00")
        household.confirm_review(number, "-5.00", "It was wrong")
        assert household.statement(number).adjustment is None
    elif what == "changed":
        lines = [line | {"amount": "-4.00"}]
        agreed(lambda agreed: household.change_entry(entry, bank, "-4.00", lines, "2026-01-31", confirmed=agreed))
        now = household.statement(number)
        assert (now.status, now.difference, now.changes[0].now_amount) == ("needs_review", "-1.00", "-4.00")
        assert now.adjustment is not None
        household.reopen(number)
        assert household.statement(number).needed_adjustment == "-5.00"
    else:
        lines = [to_category(food, "-5.00")]
        agreed(lambda agreed: household.change_entry(entry, bank, "-5.00", lines, "2026-01-31", confirmed=agreed))
        now = household.statement(number)
        assert (now.status, now.difference, now.adjustment) == ("completed", "0.00", None)  # now a usual expense


def test_only_a_reconciliation_makes_an_adjustment(household, bank) -> None:
    line = {"category_id": None, "account_id": None, "is_adjustment": True, "other_amount": None, "comment": None}
    with pytest.raises(Problem, match="Only a reconciliation"):
        household.enter(bank, "-5.00", [line | {"amount": "-5.00"}])
    number = household.reconcile(bank, "1000.00", "1000.00", "2026-01-31")
    household.enter(bank, "0.00", [to_account(household.open_account("Other"), "0.00")])
    with household.database.write() as session, pytest.raises(Problem, match="has changed"):
        statements.complete_statement(
            session, number, statements.Completion(difference="0.00", note="x", adjustment="1.00")
        )


def test_only_the_last_statement_can_be_opened_again(household, bank, food) -> None:
    january, february = household.pay(bank, food, "1.00", "2026-01-05"), household.pay(bank, food, "2.00", "2026-02-05")
    first = household.reconcile(bank, "1000.00", "999.00", "2026-01-31", january)
    second = household.reconcile(bank, "999.00", "997.00", "2026-02-28", february)
    assert [one.is_latest for one in household.statements(bank).statements] == [True, False]
    with pytest.raises(Problem, match="Only the last"):
        household.reopen(first)
    household.reopen(second)
    assert (household.statement(second).status, household.statement(second).difference) == ("in_progress", "0.00")
    assert marks(household, bank) == ["reconciled", "cleared"]
    with pytest.raises(Problem, match="already in progress"):
        household.reopen(first)
    with pytest.raises(Problem, match="has changed"):
        household.reopen(second)
    household.complete(second)


def test_what_a_statement_needs(household, bank, food) -> None:
    household.reconcile(bank, "1000.00", "999.00", "2026-01-31", household.pay(bank, food, "1.00", "2026-01-05"))
    for end, code in [("2026-01-31", "already_reconciled"), ("2025-12-31", "dates_wrong")]:
        with pytest.raises(Problem) as refused:
            household.begin_statement(bank, "0.00", "0.00", end)
        assert (refused.value.code, refused.value.field) == (code, "statement_end")
    household.begin_statement(bank, "999.00", "0.00", "2026-02-28", "2026-02-01")
    with pytest.raises(Problem, match="already in progress"):
        household.begin_statement(bank, "999.00", "0.00", "2026-03-31")
    other = household.open_account("Other", opening_date="2026-02-01")
    with pytest.raises(Problem, match=r"begins on 01/02/2026"):
        household.begin_statement(other, "0.00", "0.00", "2026-01-31")
    fund = household.open_account("Fund", "Pension funds")
    broker = household.open_account("Broker", "Investment accounts", linked_account_id=bank)
    for account in (fund, broker):
        with pytest.raises(Problem) as refused:
            household.begin_statement(account, "0.00", "0.00", "2026-01-31")
        assert refused.value.code == "not_reconcilable"
    with household.database.read() as session:
        states = {one.account_id: one for one in statements.list_states(session)}
    assert states.keys() == {bank, other}
    assert states[bank].last is not None
    assert (states[bank].last.closing_balance, states[bank].open_entries) == ("999.00", 0)
    assert states[bank].in_progress is not None


def test_a_purchase_of_shares_is_on_the_statement_of_the_broker(household) -> None:
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="900.00")
    alpha = household.add_security("Alpha")
    bought = household.trade("buy", broker, alpha, "2026-01-05", quantity="2", price="10")
    household.trade("split", None, alpha, "2026-01-06", split_new="2", split_old="1")
    number = household.begin_statement(broker, "900.00", "880.00", "2026-01-31")
    assert household.statement(number).other_entries == 1  # the split moves no money
    assert household.register(broker, unreconciled_until="2026-01-31").count == 1
    household.tick(number)
    household.complete(number)
    assert [row.trade.security for row in household.register(broker, reconciliation_id=number).rows] == ["Alpha"]
    problem = agreed(lambda confirmed: household.change_trade(bought, price="11", amount=None, confirmed=confirmed))
    assert problem.details[0].endswith("has to be checked again.")
    [change] = household.statement(number).changes
    assert (change.description, change.amount, change.now_amount) == ("Alpha", "-20.00", "-22.00")


def test_a_change_can_need_two_agreements(household) -> None:
    """An old purchase changes a later sale, and both are reconciled."""
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="900.00")
    alpha = household.add_security("Alpha")
    bought = household.trade("buy", broker, alpha, "2026-01-05", quantity="2", price="10")
    household.trade("sell", broker, alpha, "2026-01-06", quantity="2", price="15")
    number = household.begin_statement(broker, "900.00", "910.00", "2026-01-31")
    household.tick(number)
    household.complete(number)
    with pytest.raises(Problem) as first:
        household.change_trade(bought, price="11", amount=None)
    assert first.value.code == "needs_confirmation"
    with pytest.raises(Problem) as second:
        household.change_trade(bought, price="11", amount=None, confirmed=first.value.confirmation)
    assert second.value.code == "reconciled"
    household.change_trade(bought, price="11", amount=None, confirmed=second.value.confirmation)
    assert household.statement(number).difference == "2.00"


def test_every_wrong_state_is_found(household, bank, food) -> None:
    """The check of all data does not trust the code that saves."""
    shop = household.pay(bank, food, "50.00", "2026-01-05")
    household.reconcile(bank, "1000.00", "950.00", "2026-01-31", shop)
    damages = [
        ("UPDATE postings SET clear_status = 'none'", "is reconciled without a statement"),
        ("UPDATE reconciliations SET closing_balance_minor = 1", "does not add up"),
        ("UPDATE reconciliation_items SET amount_minor = 7", "does not add up"),
        ("UPDATE reconciliations SET account_id = 2", "of another account"),
        ("UPDATE reconciliations SET adjustment_id = 1", "is not on it"),
    ]
    household.open_account("Other")
    connection = connect_file(household.database.path)
    try:
        for damage, expected in damages:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(damage)
            assert any(expected in problem for problem in accounting_problems(connection)), damage
            connection.execute("ROLLBACK")
    finally:
        connection.close()


def test_an_unused_account_can_still_be_deleted(household, bank) -> None:
    empty = household.open_account("Empty")
    household.begin_statement(empty, "0.00", "0.00", "2026-01-31")
    household.delete_account(empty)
    with household.database.read() as session:
        assert session.get(Transaction, 1) is not None  # the opening balance of the other account
