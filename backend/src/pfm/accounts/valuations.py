"""Stating the value of an account that is valued by hand, such as a pension fund."""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.db.models import Account, AccountType, AssetValuation, Transaction
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import CalendarDate, Comment, Fields, MoneyText, to_minor, to_text
from pfm.names import quoted
from pfm.preferences import read_preferences

ValueState = Literal["none", "old", "current"]


class ValuationFields(Fields):
    """What the account was worth at the end of a day. A debt is negative."""

    date: CalendarDate
    value: MoneyText
    comment: Comment


class NewValuation(ValuationFields):
    request_id: uuid.UUID


class ValuationChange(ValuationFields):
    version: int


class ValuationDetails(BaseModel):
    transaction_id: int
    version: int
    date: date
    value: str
    paid_in: str  # contributions less withdrawals since the value before. For the first one, since the beginning
    growth: str  # the rest of the difference
    comment: str | None


class PeriodDetails(BaseModel):
    """Days without a reliable value: none was stated yet, or the last one is old."""

    state: Literal["none", "old"]
    date_from: date
    date_to: date


class Valuations(BaseModel):
    valuations: list[ValuationDetails]  # the newest first
    unreliable: list[PeriodDetails]  # until today


class Expected(BaseModel):
    """What the account has on a day without a new value. The difference from the new one is growth."""

    value: str
    valued_on: date | None  # the last value before it


def _valued(session: Session, account_id: int) -> Account:
    account = find(session, Account, account_id)
    if session.get_one(AccountType, account.account_type_id).behavior != "valued":
        title = f"The value of {quoted(account.name)} is not stated by hand."
        raise Problem("not_valued", title, "It follows from its entries.", status=409)
    return account


def list_valuations(session: Session, account_id: int) -> Valuations:
    account = _valued(session, account_id)
    found = ledger.valuations_of(session, account)
    opening = session.get_one(Transaction, account.opening_transaction_id)
    stated = [one.day for one in found]
    if opening.postings[0].amount_minor and opening.txn_date not in stated:
        stated.insert(0, opening.txn_date)
    old_after = read_preferences(session).old_valuation_months
    today = date.today()  # noqa: DTZ011
    return Valuations(
        valuations=[
            ValuationDetails(
                transaction_id=one.transaction.id, version=one.transaction.version, date=one.day,
                value=to_text(one.value), paid_in=to_text(one.paid_in), growth=to_text(one.growth),
                comment=one.transaction.memo,
            )
            for one in reversed(found)
        ],
        unreliable=[
            PeriodDetails(state=one.state, date_from=one.first, date_to=one.last)
            for one in ledger.unreliable_periods(opening.txn_date, stated, today, old_after)
        ],
    )  # fmt: skip


def expected(session: Session, account_id: int, day: date, without: int | None) -> Expected:
    account = _valued(session, account_id)
    earlier = [
        one for one in ledger.valuations_of(session, account) if one.day <= day and one.transaction.id != without
    ]
    value = ledger.expected_value(session, account, day, without)
    return Expected(value=to_text(value), valued_on=earlier[-1].day if earlier else None)


def _require_free_day(session: Session, account: Account, day: date, own_id: int | None) -> None:
    """An account has one value at the end of a day."""
    if day > date.today():  # noqa: DTZ011
        title = "A value can only be stated for today or an earlier day."
        raise Problem("future_valuation", title, field="date")
    same_day = (
        select(Transaction.id)
        .join(AssetValuation, AssetValuation.transaction_id == Transaction.id)
        .where(AssetValuation.account_id == account.id, Transaction.txn_date == day)
        .where(Transaction.deleted_at.is_(None), Transaction.id != (own_id or 0))
    )
    if session.scalar(same_day) is not None:
        title = f"There is already a value for {day:%d/%m/%Y}."
        raise Problem("day_has_value", title, "Change that one instead.", status=409, field="date")


def create_valuation(session: Session, account_id: int, fields: NewValuation) -> int:
    """If the interface asks twice, because the answer was lost, it is still saved only once."""
    account, request = _valued(session, account_id), str(fields.request_id)
    existing = session.scalar(select(Transaction).where(Transaction.request_id == request))
    if existing is not None:
        own = session.get(AssetValuation, existing.id)
        now = (own.account_id, own.value_minor, existing.txn_date, existing.memo) if own else None
        if existing.deleted_at is None and now == (account.id, to_minor(fields.value), fields.date, fields.comment):
            return existing.id
        advice = "Perhaps in another tab. Nothing was saved now. Look for it in the register, and change it there."
        raise Problem("already_saved", "This value was already saved before.", advice, status=409)
    _require_free_day(session, account, fields.date, None)
    value = to_minor(fields.value)
    return ledger.state_value(session, account, fields.date, value, fields.comment, request_id=request).id


def _own(session: Session, transaction_id: int, version: int) -> tuple[Transaction, Account]:
    transaction = find(session, Transaction, transaction_id, version)
    stated = session.get(AssetValuation, transaction_id)
    if stated is None:
        raise Problem("other_kind", "This entry is changed in a form of its own.", status=409)
    return transaction, session.get_one(Account, stated.account_id)


def change_valuation(session: Session, transaction_id: int, fields: ValuationChange) -> None:
    transaction, account = _own(session, transaction_id, fields.version)
    if transaction.deleted_at is not None:
        title = "This entry is in the recycle bin."
        raise Problem("changed_meanwhile", title, "It was moved, perhaps in another tab.", status=409)
    _require_free_day(session, account, fields.date, transaction.id)
    ledger.state_value(session, account, fields.date, to_minor(fields.value), fields.comment, transaction=transaction)


def restore_valuation(session: Session, transaction: Transaction) -> None:
    """Out of the recycle bin, unless the day has another value by now."""
    _, account = _own(session, transaction.id, transaction.version)
    _require_free_day(session, account, transaction.txn_date, transaction.id)
    ledger.restore(session, transaction)
