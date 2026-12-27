"""The ledger: nothing unbalanced is ever saved, and the integrity check finds what should be impossible."""

import shutil
import sqlite3
import uuid
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from sqlalchemy import select
from sqlalchemy.exc import DatabaseError

from household import Household
from pfm.config import Environment, Settings
from pfm.db.connection import Database, connect_file
from pfm.db.models import Account, Category, Transaction
from pfm.errors import Problem
from pfm.fields import to_text
from pfm.ledger import (
    Entry,
    LedgerError,
    Line,
    accounting_problems,
    change,
    close_ledger_account,
    empty_recycle_bin,
    erase,
    move_within_day,
    opening_balances_account,
    post,
    recycle,
    restore,
)

DAY = date(2026, 2, 1)


@pytest.fixture
def two_ledgers(household) -> tuple[int, int]:
    """The ledger accounts of a bank account and of a category."""
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    with household.database.read() as session:
        return session.get_one(Account, bank).ledger_account_id, session.get_one(Category, food).ledger_account_id


def lines(*amounts: tuple[int, str, int, int | None]) -> list[Line]:
    return [Line(*amount) for amount in amounts]


def test_what_the_ledger_refuses_before_saving(household, two_ledgers) -> None:
    bank, food = two_ledgers
    wrong = {
        "unbalanced": lines((bank, "ILS", -100, -100), (food, "ILS", 99, 99)),
        "one line": lines((bank, "ILS", 0, 0)),
        "no lines": [],
        "balanced only across currencies": lines((bank, "ILS", -100, None), (food, "USD", 100, None)),
        "base values": lines((bank, "ILS", -100, -100), (food, "ILS", 100, 99)),
    }
    for name, content in wrong.items():
        with pytest.raises(LedgerError), household.database.write() as session:
            post(session, Entry("ordinary", DAY, content), name)
    assert household.rows("SELECT count(*) FROM transactions") == [(1,)]


def test_what_the_database_refuses_as_well(household, two_ledgers) -> None:
    """If a mistake in our code passes the first check, the second one still protects the data."""
    bank, food = two_ledgers
    good = lines((bank, "ILS", -100, -100), (food, "ILS", 100, 100))
    dollars_on_a_shekel_account = lines((bank, "USD", -100, None), (food, "USD", 100, None))
    with pytest.raises(DatabaseError, match="currency differs"), household.database.write() as session:
        post(session, Entry("ordinary", DAY, dollars_on_a_shekel_account), "1")
    with pytest.raises(DatabaseError, match="ck_transactions_kind"), household.database.write() as session:
        post(session, Entry("unknown", DAY, good), "2")
    with household.database.write() as session:
        payment = post(session, Entry("ordinary", DAY, good), "3").id
    with pytest.raises(DatabaseError, match="request_id"), household.database.write() as session:
        post(session, Entry("ordinary", DAY, good), "3")  # the same request, sent twice
    with pytest.raises(DatabaseError, match="posted"), household.database.write() as session:
        session.get_one(Transaction, payment).postings[0].amount_minor = -200  # past the ledger module
    with pytest.raises(DatabaseError, match="FOREIGN KEY"), household.database.write() as session:
        close_ledger_account(session, food)
    with pytest.raises(DatabaseError, match="as long as its account"), household.database.write() as session:
        session.scalars(select(Transaction).where(Transaction.kind == "opening_balance")).one().deleted_at = "now"
    assert household.rows("SELECT amount_minor FROM postings WHERE transaction_id = 2") == [(-100,), (100,)]


NEW_ENTRY = """
    INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at)
    VALUES (9, 'ordinary', '2026-02-01', 'x', '', '');
    INSERT INTO postings
      (id, transaction_id, line_no, ledger_account_id, currency_code, amount_minor, base_amount_minor)
    VALUES (90, 9, 1, 9, 'ILS', 5, 5), (91, 9, 2, 10, 'ILS', -5, -5);"""
POST = "UPDATE transactions SET is_posted = 1 WHERE id = 9"
# In a database with an opening balance (transaction 1) and a payment (transaction 3 with the lines 5 and 6).
# The ledger accounts 1 to 8 are internal, 9 is the bank account, 10 the category, and 11 an account in dollars.
FORBIDDEN = {
    "another amount": ("posted", "UPDATE postings SET amount_minor = 7 WHERE id = 5"),
    "another base value": ("posted", "UPDATE postings SET base_amount_minor = 7 WHERE id = 5"),
    "another account": ("posted", "UPDATE postings SET ledger_account_id = 1 WHERE id = 5"),
    "one line less": ("posted", "DELETE FROM postings WHERE id = 5"),
    "one line more": (
        "posted",
        "INSERT INTO postings (transaction_id, line_no, ledger_account_id, currency_code, amount_minor)"
        " VALUES (3, 3, 9, 'ILS', 0)",
    ),
    "a line that moves out": (
        "posted", f"{NEW_ENTRY} UPDATE postings SET transaction_id = 9, line_no = 3 WHERE id = 5",
    ),
    "a line that moves in": (
        "posted", f"{NEW_ENTRY} UPDATE postings SET transaction_id = 3, line_no = 3 WHERE id = 90",
    ),
    "a line that replaces another": (
        "posted",
        f"{NEW_ENTRY} INSERT OR REPLACE INTO postings"
        " (id, transaction_id, line_no, ledger_account_id, currency_code, amount_minor) VALUES (5, 9, 3, 9, 'ILS', 0)",
    ),
    "deleting it completely": ("posted", "DELETE FROM transactions WHERE id = 3"),
    "replacing it completely": (
        "posted",
        "INSERT OR REPLACE INTO transactions (id, kind, txn_date, request_id, created_at, updated_at)"
        " VALUES (3, 'ordinary', '2026-02-01', 'y', '', '')",
    ),
    "an opening balance that becomes ordinary": (
        "cannot become", "UPDATE transactions SET kind = 'ordinary' WHERE id = 1",
    ),
    "a second opening balance": ("cannot become", "UPDATE transactions SET kind = 'opening_balance' WHERE id = 3"),
    "an opening balance in the recycle bin": (
        "as long as its account", "UPDATE transactions SET deleted_at = 'now' WHERE id = 1",
    ),
    "posting what is not balanced": (
        "does not balance", f"{NEW_ENTRY} UPDATE postings SET amount_minor = 6 WHERE id = 90; {POST}",
    ),
    "posting wrong base values": (
        "base values", f"{NEW_ENTRY} UPDATE postings SET base_amount_minor = 6 WHERE id = 90; {POST}",
    ),
    "posting a single line": (
        "at least two", f"{NEW_ENTRY} DELETE FROM postings WHERE id = 91; UPDATE postings SET amount_minor = 0,"
        f" base_amount_minor = 0 WHERE id = 90; {POST}",
    ),
    "beginning as posted": (
        "unposted",
        "INSERT INTO transactions (kind, txn_date, is_posted, request_id, created_at, updated_at)"
        " VALUES ('ordinary', '2026-02-01', 1, 'z', '', '')",
    ),
    "shekels that move to a dollar account": (
        "currency differs", f"{NEW_ENTRY} UPDATE postings SET ledger_account_id = 11 WHERE id = 90",
    ),
}  # fmt: skip


@pytest.mark.parametrize("name", FORBIDDEN)
def test_what_the_database_refuses_in_plain_sql(household, two_ledgers, name: str) -> None:
    bank, _ = two_ledgers
    household.open_account("Dollar account", currency_code="USD")
    household.pay(1, 1, "10.00")
    assert household.rows("SELECT id, transaction_id FROM postings WHERE id > 4") == [(5, 3), (6, 3)]
    assert household.rows("SELECT id FROM ledger_accounts WHERE currency_code = 'USD'") == [(11,)]
    before = household.rows("SELECT * FROM postings")
    message, statements = FORBIDDEN[name]
    with closing(connect_file(household.database.path)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match=message):
            connection.executescript(f"BEGIN; {statements}")
        connection.execute("ROLLBACK")
    assert household.rows("SELECT * FROM postings") == before
    assert household.account(1).balance == "90.00" and bank == 9


def test_no_entry_is_older_than_its_account(household) -> None:
    """Rule 10 of the accounting rules, for the money and for the securities of an account."""
    broker = household.open_account("Broker", "Investment accounts", opening_date="2026-01-10")
    food = household.add_category("Food")
    first = household.pay(broker, food, "10.00", "2026-01-10")
    with pytest.raises(Problem) as problem:
        household.pay(broker, food, "10.00", "2026-01-09")
    assert (problem.value.code, problem.value.field) == ("before_opening", "date")
    assert "10/01/2026" in problem.value.title
    with household.database.write() as session:
        account, category = session.get_one(Account, broker), session.get_one(Category, food)
        holdings, expense = account.holdings_ledger_id, category.ledger_account_id
        assert holdings is not None
        shares = lines((holdings, "ILS", 500, 500), (expense, "ILS", -500, -500))
        with pytest.raises(Problem):
            post(session, Entry("ordinary", date(2026, 1, 9), shares), "1")
        with pytest.raises(Problem):
            change(session, session.get_one(Transaction, first), Entry("ordinary", date(2026, 1, 9), shares))
    household.change_account(broker, opening_date="2026-01-09")
    household.pay(broker, food, "10.00", "2026-01-09")
    assert (household.account(broker).balance, household.problems()) == ("-20.00", [])


def test_a_changed_transaction_keeps_its_lines(household, two_ledgers) -> None:
    bank, food = two_ledgers
    with household.database.write() as session:
        entry = Entry(
            "ordinary", DAY, lines((bank, "ILS", -300, -300), (food, "ILS", 200, 200), (food, "ILS", 100, 100))
        )
        payment = post(session, entry, "1").id
    query = f"SELECT id, line_no, amount_minor FROM postings WHERE transaction_id = {payment} ORDER BY line_no"
    first = household.rows(query)
    with household.database.write() as session:
        shorter = Entry("ordinary", DAY, lines((bank, "ILS", -500, -500), (food, "ILS", 500, 500)), memo="changed")
        change(session, session.get_one(Transaction, payment), shorter)
    assert household.rows(query) == [(first[0][0], 1, -500), (first[1][0], 2, 500)]
    with household.database.write() as session:
        change(session, session.get_one(Transaction, payment), shorter)  # nothing is different
    assert household.rows("SELECT version, memo FROM transactions WHERE id = 2") == [(2, "changed")]
    with household.database.write() as session:
        change(session, session.get_one(Transaction, payment), entry)
    assert [row[2] for row in household.rows(query)] == [-300, 200, 100]
    with household.database.write() as session:
        transaction = session.get_one(Transaction, payment)
        assert len(transaction.postings) == 3  # erasing works whether they were read or not
        erase(session, transaction)
    assert household.rows(query) == []


def test_a_line_that_keeps_its_amount_stays_the_same(household, two_ledgers) -> None:
    """Otherwise the mark of a line that is removed would go to another one."""
    bank, food = two_ledgers
    with household.database.write() as session:
        amounts = [(bank, "ILS", 2000, 2000), (food, "ILS", -1500, -1500), (food, "ILS", -500, -500)]
        payment = post(session, Entry("ordinary", DAY, lines(*amounts)), "1").id
    query = f"SELECT id, amount_minor FROM postings WHERE transaction_id = {payment} ORDER BY line_no"
    first = household.rows(query)
    with household.database.write() as session:
        rest = Entry("ordinary", DAY, lines((bank, "ILS", 500, 500), (food, "ILS", -500, -500)))
        change(session, session.get_one(Transaction, payment), rest)
    assert household.rows(query) == [(first[0][0], 500), first[2]]


def test_a_line_stays_with_its_account(household, two_ledgers) -> None:
    """A reconciliation of an account refers to its line, also when other lines are added, removed or moved."""
    bank, food = two_ledgers
    pension = household.open_account("Pension fund", "Pension funds")
    with household.database.read() as session:
        fund = session.get_one(Account, pension).ledger_account_id

    def save(*amounts: tuple[int, int]) -> dict[int, list[int]]:
        entry = Entry("ordinary", DAY, lines(*[(ledger, "ILS", amount, amount) for ledger, amount in amounts]))
        with household.database.write() as session:
            if existing := session.scalar(select(Transaction).where(Transaction.request_id == "1")):
                change(session, existing, entry)
            else:
                post(session, entry, "1")
        found: dict[int, list[int]] = {}
        query = "SELECT ledger_account_id, id, amount_minor FROM postings WHERE transaction_id = 3 ORDER BY line_no"
        rows = household.rows(query)
        assert [(ledger, amount) for ledger, _, amount in rows] == list(amounts)
        for ledger, number, _ in rows:
            found.setdefault(ledger, []).append(number)
        return found

    first = save((bank, 700), (food, -1000), (fund, 100), (food, 200))
    without_food = save((bank, -100), (fund, 100))
    assert without_food == {bank: first[bank], fund: first[fund]}
    from_the_other_side = save((fund, 100), (bank, -100))
    assert from_the_other_side == without_food
    twice = save((bank, -300), (fund, 100), (fund, 200))
    assert (twice[bank], twice[fund][0]) == (first[bank], first[fund][0])
    moved = save((fund, -300), (food, 300))
    assert moved[fund] == first[fund]
    assert household.account(1).balance == "100.00"


def places(household: Household, day: str = "2026-02-01") -> list[int]:
    return [row[0] for row in household.rows(f"SELECT id FROM transactions WHERE txn_date = '{day}' ORDER BY day_seq")]


def test_the_place_of_an_entry_within_its_day(household) -> None:
    """New entries come last, and the order is the same in every register."""
    bank, card = household.open_account("Bank A"), household.open_account("Card", "Credit cards")
    food = household.add_category("Food")
    one, other, three, four = (household.pay(account, food, "1.00") for account in (bank, card, bank, bank))
    assert places(household) == [one, other, three, four]
    later = household.pay(bank, food, "1.00", "2026-02-02")

    def move(transaction: int, step: int, account: int = bank) -> bool:
        with household.database.write() as session:
            own = session.get_one(Account, account)
            return move_within_day(session, session.get_one(Transaction, transaction), own, step)

    assert move(three, -1)  # passes the entry of the card as well
    assert places(household) == [three, one, other, four]
    assert not move(three, -1) and not move(four, 1) and not move(other, 1, card) and not move(later, -1)
    assert move(three, 1) and move(three, 1)
    assert places(household) == [one, other, four, three]
    with household.database.write() as session:
        recycle(session, session.get_one(Transaction, four))
    assert move(three, -1)  # what is in the recycle bin is not in the way
    assert places(household) == [three, one, other, four]
    with household.database.write() as session:
        restore(session, session.get_one(Transaction, four))
        entry = Entry("ordinary", date(2026, 2, 2), [])
        moved = session.get_one(Transaction, one)
        entry = Entry("ordinary", date(2026, 2, 2), [Line(9, "ILS", -100, -100), Line(11, "ILS", 100, 100)])
        change(session, moved, entry)
    assert (places(household), places(household, "2026-02-02")) == ([three, other, four], [later, one])


def test_an_opening_balance_is_the_first_entry_of_its_day(household) -> None:
    """Even if the account was opened after other entries of this day were made."""
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    payment = household.pay(bank, food, "10.00", "2026-01-01")
    fund = household.open_account("Fund", "Pension funds", opening_balance="5.00")
    opening = household.rows("SELECT id, day_seq FROM transactions WHERE kind = 'opening_balance'")
    assert opening == [(1, 0), (3, 0)]
    with household.database.write() as session:
        ledger = session.get_one(Account, fund).ledger_account_id
        change(session, session.get_one(Transaction, payment), Entry("ordinary", date(2026, 1, 1), lines(
            (9, "ILS", -1000, -1000), (ledger, "ILS", 1000, 1000))))  # fmt: skip
        assert not move_within_day(session, session.get_one(Transaction, payment), session.get_one(Account, fund), -1)
    assert household.account(fund).balance == "15.00"
    household.change_account(fund, opening_balance="7.00")
    assert household.rows("SELECT day_seq FROM transactions ORDER BY id") == [(0,), (1,), (0,)]


def test_the_recycle_bin(household) -> None:
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    kept, first, second = (household.pay(bank, food, "10.00") for _ in range(3))
    with household.database.write() as session:
        for number in (first, second):
            recycle(session, session.get_one(Transaction, number))
    assert household.account(bank).balance == "90.00"
    assert household.rows("SELECT id, version FROM transactions WHERE deleted_at IS NOT NULL") == [(3, 2), (4, 2)]
    with household.database.write() as session:
        restore(session, session.get_one(Transaction, first))
    assert household.account(bank).balance == "80.00"
    with household.database.write() as session:
        assert empty_recycle_bin(session) == 1
        assert empty_recycle_bin(session) == 0
    assert household.rows("SELECT id FROM transactions WHERE kind = 'ordinary'") == [(kept,), (first,)]
    assert household.rows(
        "SELECT count(*) FROM postings WHERE transaction_id NOT IN (SELECT id FROM transactions)"
    ) == [(0,)]


def test_restoring_runs_the_same_checks_as_a_new_entry(database: Database) -> None:
    household = Household(database)
    bank, food = household.open_account(), household.add_category("Food")
    payment = household.pay(bank, food, "10.00", in_recycle_bin=True)
    with pytest.raises(Problem, match="first entry"):
        household.change_account(bank, opening_date="2026-03-01")
    # Past this protection, as another program could do it.
    with closing(connect_file(database.path)) as connection:
        connection.execute("UPDATE transactions SET txn_date = '2026-03-01' WHERE kind = 'opening_balance'")
    with pytest.raises(Problem) as problem, database.write() as session:
        restore(session, session.get_one(Transaction, payment))
    assert problem.value.code == "before_opening"
    assert (household.account(bank).balance, household.problems()) == ("0.00", [])


# Everything that could go wrong if someone changes the file with another program.
DAMAGE = {
    "transaction 2 does not add up to zero in every currency": "UPDATE postings SET amount_minor = 1 WHERE id = 3",
    "the base values of transaction 2 do not add up to zero": "UPDATE postings SET base_amount_minor = 1 WHERE id = 3",
    "transaction 2 has another currency than its account": "UPDATE postings SET currency_code = 'USD'"
    " WHERE transaction_id = 2",
    "transaction 2 is unfinished": "UPDATE transactions SET is_posted = 0 WHERE id = 2",
    "transaction 2 has fewer than two lines": "DELETE FROM postings WHERE transaction_id = 2 AND line_no = 2;"
    " UPDATE postings SET amount_minor = 0, base_amount_minor = 0 WHERE transaction_id = 2",
    "account 1 has no proper opening balance": "UPDATE transactions SET kind = 'ordinary' WHERE id = 1",
    "transaction 2 is an opening balance without an account": "UPDATE transactions SET kind = 'opening_balance'"
    " WHERE id = 2",
    "an entry of account 1 comes before its opening balance": "UPDATE transactions SET txn_date = '2026-01-01',"
    " day_seq = -1 WHERE id = 2",
    "the first line of transaction 2 belongs to no account": "UPDATE postings SET line_no = 5 WHERE id = 3",
    "account 1 and its type disagree whether it is a debt": "UPDATE account_types SET ledger_class = 'liability'"
    " WHERE id = 1",
    "account 1 and its type disagree whether it contains securities": "UPDATE account_types SET behavior = 'investment'"
    " WHERE id = 1",
    "category 1 is connected to the wrong ledger account": "UPDATE categories SET kind = 'income'",
    "ledger account 11 belongs to nothing": "INSERT INTO ledger_accounts (id, ledger_class, role, created_at)"
    " VALUES (11, 'expense', 'category', '')",
    "the currency exchange in transaction 2 is incomplete": "UPDATE postings SET ledger_account_id = 2 WHERE id = 4",
}


@pytest.mark.parametrize(("problem", "damage"), DAMAGE.items(), ids=DAMAGE)
def test_the_integrity_check_finds_every_violation(database: Database, problem: str, damage: str) -> None:
    household = Household(database)
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    household.pay(bank, food, "10.00")
    assert household.problems() == []
    with closing(connect_file(database.path, foreign_keys=False)) as connection:
        for (trigger,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
            connection.execute(f"DROP TRIGGER {trigger}")
        connection.executescript(damage)
        assert problem in accounting_problems(connection)


def test_the_integrity_check_also_looks_at_securities(database: Database) -> None:
    household = Household(database)
    broker, food = household.open_account("Broker", "Investment accounts"), household.add_category("Food")
    household.pay(broker, food, "10.00")
    with closing(connect_file(database.path, foreign_keys=False)) as connection:
        connection.execute("DROP TRIGGER trg_postings_locked_update")
        connection.execute("UPDATE postings SET ledger_account_id = 10 WHERE transaction_id = 2 AND line_no = 1")
        connection.execute("UPDATE transactions SET txn_date = '2025-01-01' WHERE id = 2")
        assert accounting_problems(connection) == [
            "an entry of account 1 comes before its opening balance",
            "the first line of transaction 2 belongs to no account",
            "the purchases in account 1 do not have the cost that the ledger says",
        ]
        connection.execute("UPDATE accounts SET holdings_ledger_id = 11")  # the category
        assert "account 1 and its type disagree whether it contains securities" in accounting_problems(connection)


amounts = st.integers(min_value=-(10**13), max_value=10**13)
steps = st.lists(
    st.tuples(
        st.sampled_from(["open", "correct", "pay", "pay and delete", "rename", "close"]),
        st.integers(min_value=0, max_value=3),
        amounts,
        st.sampled_from(["ILS", "USD"]),
    ),
    max_size=15,
)


@hypothesis_settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(steps)
def test_whatever_the_user_does_the_books_stay_correct(new_database: Path, tmp_path: Path, steps) -> None:
    """Compares every balance with a simple sum that is kept beside the database."""
    home = tmp_path / str(uuid.uuid4())
    home.mkdir()
    file = Settings(Environment.TEST, home, home, 0).database
    shutil.copyfile(new_database, file)
    with closing(Database(file)) as database:
        household = Household(database)
        food = household.add_category("Food")
        expected: dict[int, int] = {}
        for step, which, amount, currency in steps:
            chosen = list(expected)[which % len(expected)] if expected else None
            if step == "open":
                fields = {"opening_balance": to_text(amount), "currency_code": currency}
                expected[household.open_account(f"Account {uuid.uuid4()}", **fields)] = amount
            elif chosen is None:
                continue
            elif step == "correct":
                before = household.account(chosen)
                household.change_account(chosen, opening_balance=to_text(amount))
                expected[chosen] += amount - int(before.opening_balance.replace(".", ""))
            elif step == "pay":
                household.pay(chosen, food, to_text(amount))
                expected[chosen] -= amount
            elif step == "pay and delete":
                household.pay(chosen, food, to_text(amount), in_recycle_bin=True)
            elif step == "rename":
                household.change_account(chosen, name=f"Account {uuid.uuid4()}")
            elif step == "close":
                try:
                    household.delete_account(chosen)
                    del expected[chosen]
                except Problem as problem:
                    assert (problem.code, household.account(chosen).has_entries) == ("in_use", True)
        assert {number: household.account(number).balance for number in expected} == {
            number: to_text(balance) for number, balance in expected.items()
        }
        assert household.problems() == []
    shutil.rmtree(home)


def test_there_is_exactly_one_account_for_opening_balances(household) -> None:
    with household.database.read() as session:
        assert opening_balances_account(session).ledger_class == "equity"
