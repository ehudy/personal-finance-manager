"""Assets that are valued by hand, such as a pension fund: docs/ACCOUNTING_RULES.md, section 8.

The user says what an account was worth at the end of a day. The ledger only gets the difference from what was
already there, so a contribution never counts twice. If something before that day changes, the difference is
calculated again, and the stated value stays the same.
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfm.db.models import Account, AccountType, AssetValuation, Posting, Transaction
from pfm.ledger import entries
from pfm.ledger.chart import internal_account
from pfm.ledger.entries import Entry, Line
from pfm.ledger.values import Side, valued

State = Literal["none", "old", "current"]


@dataclass(frozen=True)
class Valuation:
    """A stated value, and what happened since the one before it."""

    transaction: Transaction
    value: int
    paid_in: int  # contributions, less withdrawals. For the first one, with the opening balance
    growth: int  # what is left: the entry in the ledger

    @property
    def day(self) -> date:
        return self.transaction.txn_date


def _stated(session: Session, account: Account) -> list[tuple[AssetValuation, Transaction]]:
    query = (
        select(AssetValuation, Transaction)
        .join(Transaction, Transaction.id == AssetValuation.transaction_id)
        .where(AssetValuation.account_id == account.id, Transaction.deleted_at.is_(None))
        .order_by(Transaction.txn_date)
    )
    return [(own, transaction) for own, transaction in session.execute(query)]


def _paid(session: Session, account: Account, after: date | None, until: date) -> int:
    """What came in and went out on these days, without any growth."""
    total = (
        select(func.sum(Posting.amount_minor))
        .join(Transaction)
        .where(Posting.ledger_account_id == account.ledger_account_id, Transaction.kind != "valuation")
        .where(Transaction.deleted_at.is_(None), Transaction.txn_date <= until)
    )
    return session.scalar(total if after is None else total.where(Transaction.txn_date > after)) or 0


def valuations_of(session: Session, account: Account) -> list[Valuation]:
    """Those of one account, the first one first. The growth is calculated, and not read."""
    found: list[Valuation] = []
    value, day = 0, None
    for own, transaction in _stated(session, account):
        paid_in = _paid(session, account, day, transaction.txn_date)
        found.append(Valuation(transaction, own.value_minor, paid_in, own.value_minor - value - paid_in))
        value, day = own.value_minor, transaction.txn_date
    return found


def expected_value(session: Session, account: Account, day: date, without: int | None = None) -> int:
    """What the account has at the end of a day if nothing is stated for it: the last value, and what came after."""
    earlier = [
        (own.value_minor, transaction.txn_date)
        for own, transaction in _stated(session, account)
        if transaction.txn_date <= day and transaction.id != without
    ]
    value, last = earlier[-1] if earlier else (0, None)
    return value + _paid(session, account, last, day)


def _valuation_entry(
    session: Session, account: Account, day: date, growth: int, memo: str | None, earlier: Transaction | None = None
) -> Entry:
    own, currency = account.ledger_account_id, account.currency_code
    lines, rates = valued(
        session, day, Line(own, currency, growth),
        [Side(Line(internal_account(session, "valuation_changes").id, currency, -growth), -growth)],
        typed_rate=None, typed_for=currency, earlier=earlier,
    )  # fmt: skip
    return Entry(kind="valuation", date=day, lines=lines, memo=memo, rates=rates)


def _adjust(session: Session, ledgers: set[int]) -> None:
    """Calculate the growth again wherever a value was stated for one of these ledger accounts."""
    has_valuations = Account.id.in_(select(AssetValuation.account_id))
    query = select(Account).where(Account.ledger_account_id.in_(ledgers), has_valuations)
    for account in session.scalars(query):
        for one in valuations_of(session, account):
            if one.transaction.postings[0].amount_minor != one.growth:
                kept = _valuation_entry(session, account, one.day, one.growth, one.transaction.memo, one.transaction)
                entries.change(session, one.transaction, kept)


def _ledgers(lines: Sequence[Line]) -> set[int]:
    return {line.ledger_account_id for line in lines}


# The same as in `entries`, and afterwards every stated value is right again.


def post(session: Session, entry: Entry, request_id: str) -> Transaction:
    transaction = entries.post(session, entry, request_id)
    _adjust(session, _ledgers(entry.lines))
    return transaction


def change(session: Session, transaction: Transaction, entry: Entry) -> None:
    before = {posting.ledger_account_id for posting in transaction.postings}
    entries.change(session, transaction, entry)
    _adjust(session, before | _ledgers(entry.lines))


def recycle(session: Session, transaction: Transaction) -> None:
    entries.recycle(session, transaction)
    _adjust(session, {posting.ledger_account_id for posting in transaction.postings})


def restore(session: Session, transaction: Transaction) -> None:
    entries.restore(session, transaction)
    _adjust(session, {posting.ledger_account_id for posting in transaction.postings})


def state_value(
    session: Session, account: Account, day: date, value: int, memo: str | None,
    *, request_id: str | None = None, transaction: Transaction | None = None,
) -> Transaction:  # fmt: skip
    """Save a new valuation, or change one."""
    growth = value - expected_value(session, account, day, without=transaction.id if transaction else None)
    entry = _valuation_entry(session, account, day, growth, memo, transaction)
    if transaction is None:
        transaction = entries.post(session, entry, request_id or "")
        session.add(AssetValuation(transaction_id=transaction.id, account_id=account.id, value_minor=value))
    else:
        own = session.get_one(AssetValuation, transaction.id)
        if own.value_minor != value or entries.content(transaction) != entry:
            own.value_minor = value
            entries.change(session, transaction, entry)
    session.flush()
    _adjust(session, {account.ledger_account_id})
    return transaction


def _months_before(day: date, months: int) -> date:
    """The same day of an earlier month, or its last one."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    if year < 1:
        return date.min
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def state_of(valued_on: date | None, day: date, old_after_months: int) -> State:
    """Whether the value of an account on a day can be relied on. `valued_on` is when it was last stated until then."""
    if valued_on is None:
        return "none"
    return "old" if valued_on < _months_before(day, old_after_months) else "current"


def last_valued(session: Session, day: date) -> dict[int, date | None]:
    """For every account that is valued by hand: when its value was last stated, as seen from a day.

    An opening balance also states a value, unless it is zero (decision A75).
    """
    opening = (
        select(Account.id, Transaction.txn_date, Posting.amount_minor)
        .join(AccountType, AccountType.id == Account.account_type_id)
        .join(Transaction, Transaction.id == Account.opening_transaction_id)
        .join(Posting, (Posting.transaction_id == Transaction.id) & (Posting.line_no == 1))
        .where(AccountType.behavior == "valued")
    )
    known: dict[int, date | None] = {
        number: opened_on if amount and opened_on <= day else None
        for number, opened_on, amount in session.execute(opening)
    }
    newest = (
        select(AssetValuation.account_id, func.max(Transaction.txn_date))
        .join(Transaction, Transaction.id == AssetValuation.transaction_id)
        .where(Transaction.deleted_at.is_(None), Transaction.txn_date <= day)
        .group_by(AssetValuation.account_id)
    )
    return known | dict(session.execute(newest).all())


@dataclass(frozen=True)
class Period:
    """Days on which the value of an account cannot be relied on."""

    state: Literal["none", "old"]
    first: date
    last: date


def unreliable_periods(opened_on: date, stated: Sequence[date], until: date, old_after_months: int) -> list[Period]:
    """`stated` are the days on which the value is known, in their order."""
    if until < opened_on:
        return []
    if not stated or stated[0] > until:
        return [Period("none", opened_on, until)]
    found = [Period("none", opened_on, stated[0] - timedelta(1))] if stated[0] > opened_on else []
    for day, following in zip(stated, [*stated[1:], date.max], strict=True):
        last = min(following - timedelta(1), until)
        if state_of(day, last, old_after_months) == "old":
            first = _first_old_day(day, last, old_after_months)
            found.append(Period("old", first, last))
    return found


def _first_old_day(valued_on: date, last: date, old_after_months: int) -> date:
    """Months have different lengths, so the days are tried, between one that is not old and one that is."""
    low, high = valued_on, last
    while low + timedelta(1) < high:
        middle = low + (high - low) // 2
        low, high = (low, middle) if state_of(valued_on, middle, old_after_months) == "old" else (middle, high)
    return high
