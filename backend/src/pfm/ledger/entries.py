"""Writing transactions. Each is saved complete and balanced, or not at all."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import CursorResult, delete, func, or_, select, update
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.currencies import Rate
from pfm.db.models import Account, Posting, Transaction, TransactionRate
from pfm.errors import Problem
from pfm.ledger.clearing import mark_for_review, statements_of
from pfm.ledger.uses import in_register
from pfm.names import quoted


class LedgerError(Exception):
    """A mistake in our own code, noticed before anything was saved. The message contains no amounts."""


@dataclass(frozen=True)
class Line:
    """One amount on one ledger account, in the smallest unit of the currency. Debit is positive, credit negative."""

    ledger_account_id: int
    currency: str
    amount: int
    base_amount: int | None = None  # the value in the base currency, or None while the exchange rate is missing
    memo: str | None = None


@dataclass(frozen=True)
class Entry:
    kind: str
    date: date
    lines: Sequence[Line]
    payee_id: int | None = None
    reference: str | None = None
    memo: str | None = None
    original: tuple[str, int] | None = None  # what a purchase cost in a foreign currency, before the bank converted it
    rates: tuple[Rate, ...] = ()  # in the order of their currencies


def _check(entry: Entry) -> None:
    if len(entry.lines) < 2 and entry.kind != "split":
        raise LedgerError("a transaction needs at least two lines")
    totals: defaultdict[str, int] = defaultdict(int)
    base_values: defaultdict[str, list[int | None]] = defaultdict(list)
    for line in entry.lines:
        totals[line.currency] += line.amount
        base_values[line.currency].append(line.base_amount)
    if any(totals.values()):
        raise LedgerError("the transaction does not add up to zero in every currency")
    for values in base_values.values():
        known = [value for value in values if value is not None]
        if len(known) == len(values) and sum(known) != 0:
            raise LedgerError("the values in the base currency do not add up to zero")


def _require_open_accounts(session: Session, entry: Entry) -> None:
    """The opening balance itself sets the date from which there can be entries."""
    if entry.kind != "opening_balance":
        require_open(session, entry.date, *(line.ledger_account_id for line in entry.lines))


def require_open(session: Session, day: date, *ledgers: int) -> None:
    """Nothing happens in an account before its opening date."""
    later = (
        select(Account.name, Transaction.txn_date)
        .join(Transaction, Transaction.id == Account.opening_transaction_id)
        .where(or_(Account.ledger_account_id.in_(ledgers), Account.holdings_ledger_id.in_(ledgers)))
        .where(Transaction.txn_date > day)
        .order_by(Account.id)
    )
    if first := session.execute(later).first():
        title = f"The account {quoted(first.name)} begins on {first.txn_date:%d/%m/%Y}."
        advice = "An entry cannot be earlier. If the account is older, correct its opening date first."
        raise Problem("before_opening", title, advice, status=409, field="date")


# A valuation says what an account was worth at the end of the day, so it always stays behind everything else.
_VALUATIONS = 1_000_000_000


def _end_of_day(session: Session, entry: Entry) -> int:
    """The place after everything else of the day. Only opening balances have 0, so they come first."""
    if entry.kind in {"opening_balance", "valuation"}:
        return 0 if entry.kind == "opening_balance" else _VALUATIONS
    last = session.scalar(
        select(func.max(Transaction.day_seq)).where(Transaction.txn_date == entry.date, Transaction.kind != "valuation")
    )
    return (last or 0) + 1


def _kept(earlier: Sequence[Posting], lines: Sequence[Line]) -> list[Posting | None]:
    """The earlier posting that each line continues, or None if the line is new.

    A posting always stays with its ledger account, because a reconciliation of that account may refer to it. If
    several belong to the same account, those with the same amount find each other first.
    """
    kept: list[Posting | None] = [None] * len(lines)
    left = list(earlier)
    for with_amount in (True, False):
        for place, line in enumerate(lines):
            if kept[place] is None:
                for posting in left:
                    is_same_amount = posting.amount_minor == line.amount or not with_amount
                    if posting.ledger_account_id == line.ledger_account_id and is_same_amount:
                        kept[place] = posting
                        left.remove(posting)
                        break
    return kept


def recorded_rates(transaction: Transaction) -> tuple[Rate, ...]:
    rates = [Rate(r.from_currency, r.to_currency, r.rate_e10, r.rate_date, r.source) for r in transaction.rates]
    return tuple(sorted(rates, key=lambda rate: rate.pair))


def _write_rates(transaction: Transaction, rates: Sequence[Rate]) -> None:
    earlier = {(one.from_currency, one.to_currency): one for one in transaction.rates}
    kept = []
    for rate in rates:
        one = earlier.get(rate.pair) or TransactionRate(from_currency=rate.from_currency, to_currency=rate.to_currency)
        one.rate_e10, one.rate_date, one.source = rate.scaled, rate.date, rate.source
        kept.append(one)
    transaction.rates = kept


def _write(session: Session, transaction: Transaction, entry: Entry) -> None:
    """The transaction must be open. The database checks it again while it is posted."""
    transaction.kind = entry.kind
    transaction.txn_date = entry.date
    transaction.payee_id = entry.payee_id
    transaction.reference = entry.reference
    transaction.memo = entry.memo
    transaction.original_currency, transaction.original_amount_minor = entry.original or (None, None)
    _write_rates(transaction, entry.rates)
    earlier = list(transaction.postings)
    for posting in earlier:
        posting.line_no = -posting.line_no  # the numbers are unique, so the old ones must be free first
    session.flush()
    postings = []
    for number, (line, kept) in enumerate(zip(entry.lines, _kept(earlier, entry.lines), strict=True), start=1):
        posting = kept or Posting(ledger_account_id=line.ledger_account_id)
        posting.line_no = number
        posting.currency_code = line.currency
        posting.amount_minor = line.amount
        posting.base_amount_minor = line.base_amount
        posting.memo = line.memo
        postings.append(posting)
    transaction.postings = postings
    session.flush()
    transaction.is_posted = True
    session.flush()


def post(session: Session, entry: Entry, request_id: str) -> Transaction:
    """Save a new transaction. The same `request_id` can never be saved twice."""
    _check(entry)
    _require_open_accounts(session, entry)
    place = _end_of_day(session, entry)
    transaction = Transaction(kind=entry.kind, txn_date=entry.date, day_seq=place, request_id=request_id)
    session.add(transaction)
    session.flush()
    _write(session, transaction, entry)
    return transaction


def content(transaction: Transaction) -> Entry:
    """What was saved. Saving the same again changes nothing."""
    return Entry(
        kind=transaction.kind,
        date=transaction.txn_date,
        lines=[
            Line(p.ledger_account_id, p.currency_code, p.amount_minor, p.base_amount_minor, p.memo)
            for p in transaction.postings
        ],
        payee_id=transaction.payee_id,
        reference=transaction.reference,
        memo=transaction.memo,
        original=None
        if transaction.original_currency is None or transaction.original_amount_minor is None
        else (transaction.original_currency, transaction.original_amount_minor),
        rates=recorded_rates(transaction),
    )


def change(session: Session, transaction: Transaction, entry: Entry) -> None:
    """Replace the content of a transaction. If nothing is different, it is left alone."""
    _check(entry)
    if content(transaction) == entry:
        return
    _require_open_accounts(session, entry)
    statements, before = statements_of(session, transaction), _on_statements(transaction)
    if entry.date != transaction.txn_date:
        transaction.day_seq = _end_of_day(session, entry)
    transaction.is_posted = False
    _mark_changed(transaction)
    session.flush()
    _write(session, transaction, entry)
    after = _on_statements(transaction)
    mark_for_review(session, (one for posting, one in statements.items() if before[posting] != after.get(posting)))


def _on_statements(transaction: Transaction) -> dict[int, tuple[date, int]]:
    """What a statement of the bank contains of each posting."""
    return {posting.id: (transaction.txn_date, posting.amount_minor) for posting in transaction.postings}


def _mark_changed(transaction: Transaction) -> None:
    transaction.version += 1
    transaction.updated_at = now()


def move_within_day(session: Session, transaction: Transaction, account: Account, step: Literal[-1, 1]) -> bool:
    """Change places with the previous or next entry of the account. False if there is none on the same day.

    The order is the same in every register, so other entries of the day may be passed on the way. A valuation
    always stays at the end of its day.
    """
    if transaction.kind == "valuation":
        return False
    this_day = select(Transaction).where(
        Transaction.txn_date == transaction.txn_date, Transaction.kind.not_in(("opening_balance", "valuation"))
    )
    day = list(session.scalars(this_day.order_by(Transaction.day_seq, Transaction.id)))
    register = set(session.scalars(this_day.where(Transaction.deleted_at.is_(None), in_register(account))))
    onwards = day if step == 1 else day[::-1]
    if transaction not in register:
        return False
    neighbor = next((one for one in onwards[onwards.index(transaction) + 1 :] if one in register), None)
    if neighbor is None:
        return False
    day.remove(transaction)
    day.insert(day.index(neighbor) + (step == 1), transaction)
    for place, one in enumerate(day, start=1):
        one.day_seq = place
    session.flush()
    return True


def recycle(session: Session, transaction: Transaction) -> None:
    """Into the recycle bin. From then on, it counts nowhere."""
    mark_for_review(session, statements_of(session, transaction).values())
    transaction.deleted_at = now()
    _mark_changed(transaction)
    session.flush()


def restore(session: Session, transaction: Transaction) -> None:
    """Out of the recycle bin, after the same checks as for a new entry."""
    entry = content(transaction)
    _check(entry)
    _require_open_accounts(session, entry)
    transaction.deleted_at = None
    _mark_changed(transaction)
    session.flush()


def erase(session: Session, transaction: Transaction) -> None:
    """Delete a transaction for good, with its postings."""
    transaction.is_posted = False  # a posted one is locked
    session.flush()
    session.delete(transaction)
    session.flush()


def empty_recycle_bin(session: Session) -> int:
    """Delete everything in it for good. Returns how many transactions there were."""
    in_bin = Transaction.deleted_at.is_not(None)
    session.execute(update(Transaction).where(in_bin).values(is_posted=False))
    result = session.execute(delete(Transaction).where(in_bin))
    assert isinstance(result, CursorResult)
    return result.rowcount


def move_payee(session: Session, from_payee_id: int, to_payee_id: int) -> int:
    """Give every transaction of one payee to another one, also those in the recycle bin. Returns how many."""
    result = session.execute(
        update(Transaction)
        .where(Transaction.payee_id == from_payee_id)
        .values(payee_id=to_payee_id, version=Transaction.version + 1, updated_at=now())
    )
    assert isinstance(result, CursorResult)
    return result.rowcount
