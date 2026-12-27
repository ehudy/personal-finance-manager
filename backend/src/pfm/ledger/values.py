"""What the lines of an entry are worth in the base currency, and how money changes from one currency to another.

Every line stores its value, calculated with the rate of this entry. If money is exchanged into the base currency,
the two amounts say what it is worth. Otherwise a rate is needed, which is then stored with the entry. Without one,
the values stay unknown, and nothing is assumed.
"""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import groupby

from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from pfm.currencies import TYPED, Rate, RateBook
from pfm.db.models import Posting, Transaction, TransactionRate
from pfm.errors import Problem
from pfm.ledger.chart import exchange_account
from pfm.ledger.entries import Line, recorded_rates
from pfm.money import AmountError, convert
from pfm.preferences import read_preferences


@dataclass(frozen=True)
class Side:
    """A line of the user, opposite the first line. In another currency, two amounts belong to it."""

    line: Line
    given: int  # the same money in the currency of the first line, also as a debit
    is_fee: bool = False  # the commission of a security, paid by another account. It never says what a currency costs


def sides(lines: Sequence[Line], exchange: int, fee: int | None = None) -> tuple[Line, list[Side]]:
    """What the user entered, without the lines of the internal exchange account. `fee` pays a commission."""
    first, *others = [line for line in lines if line.ledger_account_id != exchange]
    exchanged = iter([line.amount for line in lines if line.ledger_account_id == exchange][::2])
    return first, [
        Side(
            one, one.amount if one.currency == first.currency else next(exchanged), one.ledger_account_id == fee
        )
        for one in others
    ]  # fmt: skip


def from_the_other_side(first: Line, side: Side) -> tuple[Line, Side]:
    """A transfer as the other account sees it."""
    own, other = side.line, replace(first, memo=side.line.memo)
    return replace(own, memo=None), Side(other, -own.amount)


def _factor(first: Line, others: Sequence[Side], base: str, rate: Rate | None) -> Fraction | None:
    """The value of one unit of the first line's currency, or None if it is unknown."""
    if not (first.amount or any(side.given for side in others)):
        return Fraction(0)
    known = {base: Fraction(1)}
    if rate is not None:
        currency = next(one for one in rate.pair if one != base)
        known[currency] = rate.factor(currency)
    if first.currency in known:
        return known[first.currency]
    for currency in dict.fromkeys(side.line.currency for side in others if not side.is_fee):
        exchanged = [side for side in others if side.line.currency == currency and not side.is_fee]
        given, taken = sum(abs(side.given) for side in exchanged), sum(abs(side.line.amount) for side in exchanged)
        if currency in known and given and taken:
            return known[currency] * Fraction(taken, given)
    return None


def _values(others: Sequence[Side], factor: Fraction, base: str) -> list[int]:
    """What each side is worth. An amount in the base currency is its own value."""
    to_convert = [place for place, side in enumerate(others) if side.line.currency != base or side.is_fee]
    converted = convert([others[place].given for place in to_convert], factor)
    values = [side.line.amount for side in others]
    for place, result in zip(to_convert, converted, strict=True):
        if others[place].line.currency != base:
            values[place] = result
    # What a fee in the base currency really cost, and not only by the rate, belongs to the cost or to the gain.
    last = max((place for place, side in enumerate(others) if not side.is_fee), default=None)
    if last is not None and others[last].line.currency != base:
        for place, result in zip(to_convert, converted, strict=True):
            if others[place].line.currency == base:
                values[last] += result - values[place]
    return values


def _complete(first: Line, others: Sequence[Side], exchange: int, base: str, rate: Rate | None) -> list[Line]:
    """All lines with their values. An exchange gets two more, so that every currency adds up to zero."""
    factor = _factor(first, others, base, rate)
    values: list[int | None] = [None] * len(others)
    if factor is not None:
        values = [*_values(others, factor, base)]
    known = [value for value in values if value is not None]
    lines = [replace(first, base_amount=-sum(known) if factor is not None else None)]
    lines += [replace(side.line, base_amount=value) for side, value in zip(others, values, strict=True)]
    for side, value in zip(others, values, strict=True):
        if side.line.currency != first.currency:
            lines.append(Line(exchange, first.currency, side.given, value))
            lines.append(Line(exchange, side.line.currency, -side.line.amount, None if value is None else -value))
    return lines


def _choose(
    book: RateBook, day: datetime.date, first: Line, others: Sequence[Side], base: str, recorded: Sequence[Rate]
) -> Rate | None:
    """The rate for these lines, or None if they need none or if there is none. A recorded one always comes first."""
    counted = [side for side in others if side.given and side.line.amount and not side.is_fee]
    currencies = dict.fromkeys([first.currency, *(side.line.currency for side in counted)])
    if base in currencies:
        return None
    for rate in recorded:
        if base in rate.pair and any(one in currencies for one in rate.pair):
            return rate
    for rate in recorded:
        if any(one in currencies for one in rate.pair) and (onward := book.onward(rate, currencies, base, day)):
            return onward
    return next(filter(None, (book.fresh(currency, base, day) for currency in currencies)), None)


def _too_large(base: str) -> Problem:
    advice = "Check the amounts and the exchange rate."
    return Problem("too_large", f"The value in {base} is too large.", advice, field="amount")


def valued(
    session: Session, day: datetime.date, first: Line, others: Sequence[Side],
    *, typed_rate: int | None, typed_for: str, earlier: Transaction | None,
) -> tuple[list[Line], tuple[Rate, ...]]:  # fmt: skip
    """All lines of an entry with their values, and the rates that belong to it.

    A typed rate is between `typed_for` and the base currency. Without one, the entry keeps the rate that it has,
    unless the user typed that one and has now removed it. An entry with a new date needs a new rate.
    """
    base, book = read_preferences(session).base_currency, RateBook(session)
    recorded = recorded_rates(earlier) if earlier and earlier.txn_date == day else ()
    if typed_for != base:
        pair = book.pair(typed_for, base)
        if typed_rate is None:
            recorded = tuple(rate for rate in recorded if (rate.pair, rate.source) != (pair, TYPED))
        elif not any((rate.pair, rate.scaled) == (pair, typed_rate) for rate in recorded):
            typed = Rate(*pair, typed_rate, day, TYPED)
            recorded = (typed, *(rate for rate in recorded if rate.pair != pair))
    chosen = _choose(book, day, first, others, base, recorded)
    try:
        lines = _complete(first, others, exchange_account(session).id, base, chosen)
    except AmountError:
        raise _too_large(base) from None
    kept = [rate for rate in recorded if base not in rate.pair]
    rates = {rate.pair: rate for rate in [*kept, *([chosen] if chosen else [])]}
    return lines, tuple(rates[pair] for pair in sorted(rates))


class MissingRates(BaseModel):
    """Entries whose value is unknown, because there is no rate for their day."""

    currency: str
    count: int
    date_from: datetime.date
    date_to: datetime.date


class Revaluation(BaseModel):
    count: int  # of the entries that were looked at
    missing: list[MissingRates]


def revalue(session: Session, base: str, *, only_missing: bool, save: bool) -> Revaluation:
    """Calculate the values again, for another base currency or where they are missing.

    Amounts and recorded rates stay as they are. A rate that is used for the first time is recorded, so that a
    later change back leads to the same values. With `only_missing`, the recycle bin is left out, because the user
    does not see its entries. Another base currency also changes the values there.
    """
    book, exchange = RateBook(session), exchange_account(session).id
    wanted = """WHERE t.deleted_at IS NULL AND EXISTS (
        SELECT 1 FROM postings n WHERE n.transaction_id = t.id AND n.base_amount_minor IS NULL)"""
    rows = session.execute(
        text(f"""
            SELECT t.id, t.txn_date, p.id AS posting_id, p.ledger_account_id, p.currency_code, p.amount_minor,
                   p.base_amount_minor, a.ledger_account_id AS fee_ledger
            FROM transactions t JOIN postings p ON p.transaction_id = t.id
            LEFT JOIN security_transactions s ON s.transaction_id = t.id
            LEFT JOIN accounts a ON a.id = s.fee_account_id {wanted if only_missing else ""}
            ORDER BY t.id, p.line_no""")  # noqa: S608
    )
    known: dict[int, list[Rate]] = {}
    for one in session.scalars(select(TransactionRate)):
        rate = Rate(one.from_currency, one.to_currency, one.rate_e10, one.rate_date, one.source)
        known.setdefault(one.transaction_id, []).append(rate)
    count = 0
    missing: dict[str, list[datetime.date]] = {}
    values: list[dict[str, int | None]] = []
    changed: list[int] = []
    used: list[dict[str, object]] = []
    for transaction_id, group in groupby(rows, key=lambda row: int(row.id)):
        postings, count = list(group), count + 1
        day = datetime.date.fromisoformat(postings[0].txn_date)
        first, others = sides(
            [Line(p.ledger_account_id, p.currency_code, p.amount_minor, None) for p in postings], exchange,
            postings[0].fee_ledger,
        )  # fmt: skip
        recorded = known.get(transaction_id, [])
        chosen = _choose(book, day, first, others, base, recorded)
        try:
            lines = _complete(first, others, exchange, base, chosen)
        except AmountError:
            raise _too_large(base) from None
        if any(line.base_amount is None for line in lines):
            missing.setdefault(first.currency, []).append(day)
        new = [
            {"id": posting.posting_id, "value": line.base_amount}
            for posting, line in zip(postings, lines, strict=True)
            if posting.base_amount_minor != line.base_amount
        ]
        if new:
            values += new
            changed.append(transaction_id)
        if chosen and chosen not in recorded:
            used.append({
                "transaction_id": transaction_id, "from_currency": chosen.from_currency,
                "to_currency": chosen.to_currency, "rate_e10": chosen.scaled, "rate_date": chosen.date,
                "source": chosen.source,
            })  # fmt: skip
    if save:
        _save_values(session, values, changed, used)
    return Revaluation(
        count=count,
        missing=[
            MissingRates(currency=currency, count=len(days), date_from=min(days), date_to=max(days))
            for currency, days in missing.items()
        ],
    )


def _save_values(
    session: Session, values: list[dict[str, int | None]], changed: list[int], used: list[dict[str, object]]
) -> None:
    """Posted entries are locked, so they are opened first. Posting them again checks each of them."""
    connection = session.connection()
    locks = [{"id": number} for number in changed]
    if locks:
        connection.execute(text("UPDATE transactions SET is_posted = 0 WHERE id = :id"), locks)
        connection.execute(text("UPDATE postings SET base_amount_minor = :value WHERE id = :id"), values)
        connection.execute(text("UPDATE transactions SET is_posted = 1 WHERE id = :id"), locks)
    if used:
        connection.execute(TransactionRate.__table__.insert(), used)  # type: ignore[attr-defined]
    session.expire_all()


def count_missing(session: Session) -> int:
    """How many entries have an unknown value. Those in the recycle bin count nowhere."""
    query = select(func.count(Posting.transaction_id.distinct())).join(Transaction)
    return session.scalar(query.where(Posting.base_amount_minor.is_(None), Transaction.deleted_at.is_(None))) or 0
