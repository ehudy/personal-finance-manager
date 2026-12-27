"""What the user types into a register, and what becomes of it in the ledger.

Every amount is seen from the account in whose register it is entered. What comes in is positive, and what goes
out is negative.
"""

import uuid
from typing import Literal, Self

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.accounts.valuations import restore_valuation
from pfm.db.models import Account, Category, Currency, Payee, Transaction
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import (
    CalendarDate,
    Comment,
    Fields,
    MoneyText,
    RateText,
    RecordId,
    ShortText,
    to_minor,
    to_rate,
    to_text,
)
from pfm.investments import trades
from pfm.names import quoted
from pfm.payees import payee_named
from pfm.recurring.occurrences import note_entry
from pfm.register.drafts import drop_draft
from pfm.register.rows import recycle_bin_now


class LineFields(Fields):
    """One of both: a category, or another account for a transfer. Neither, if it adjusts a balance."""

    category_id: RecordId | None
    account_id: RecordId | None
    is_adjustment: bool = False  # only of an entry that a reconciliation has made
    amount: MoneyText
    other_amount: MoneyText | None  # what the other account receives or pays, if it has another currency
    comment: Comment

    @model_validator(mode="after")
    def _not_both(self) -> Self:
        if (self.category_id is not None) + (self.account_id is not None) + self.is_adjustment > 1:
            raise ValueError("a line has a category or an account, but not both")
        return self


class EntryFields(Fields):
    """An entry with one line is simple, and one with several is a split. The lines add up to the amount."""

    account_id: RecordId
    date: CalendarDate
    reference: ShortText
    payee_id: RecordId | None
    payee_name: ShortText  # a typed name, instead of the number. If it is new, the payee is created
    comment: Comment
    amount: MoneyText
    original_currency: str | None  # of a purchase that the bank converted into the currency of the account
    original_amount: MoneyText | None
    rate: RateText | None  # between the account's currency and the base currency, typed for this entry
    lines: list[LineFields] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _one_payee(self) -> Self:
        if self.payee_id is not None and self.payee_name is not None:
            raise ValueError("a payee has a number or a name, but not both")
        return self

    @model_validator(mode="after")
    def _complete_original(self) -> Self:
        if (self.original_currency is None) != (self.original_amount is None):
            raise ValueError("a purchase in a foreign currency has a currency and an amount")
        return self


class NewEntry(EntryFields):
    request_id: uuid.UUID  # also the number of its draft


class EntryChange(EntryFields):
    version: int
    draft_id: uuid.UUID | None
    confirmed: str | None = None  # the user agrees to change a reconciled entry


class Move(Fields):
    account_id: RecordId
    step: Literal[-1, 1]


def _payee(session: Session, fields: EntryFields) -> int | None:
    if fields.payee_name is not None:
        return payee_named(session, fields.payee_name)
    if fields.payee_id is not None and session.get(Payee, fields.payee_id) is None:
        raise Problem("payee_unavailable", "This payee no longer exists.", status=409, field="payee")
    return fields.payee_id


def _category_ledger(session: Session, category_id: int, in_use: set[int]) -> int:
    category = session.get(Category, category_id)
    if category is None:
        raise Problem("category_unavailable", "This category no longer exists.", status=409, field="lines")
    main = session.get(Category, category.parent_id) if category.parent_id else None
    is_active = category.is_active and (main is None or main.is_active)
    if not is_active and category.ledger_account_id not in in_use:
        title = f"The category {quoted(category.name)} is inactive."
        raise Problem("category_unavailable", title, "Choose another one.", status=409, field="lines")
    return category.ledger_account_id


def _adjustments_ledger(session: Session, in_use: set[int]) -> int:
    """An adjustment can be changed, but only a reconciliation makes one."""
    number = ledger.adjustments_account(session).id
    if number not in in_use:
        title = "Only a reconciliation can adjust a balance."
        raise Problem("adjustment_not_possible", title, "Choose a category.", status=409, field="lines")
    return number


def _same_direction(one: int, other: int) -> bool:
    return (one > 0) == (other > 0) and (one < 0) == (other < 0)


def _require_own_cash(account: Account, in_use: set[int], field: str) -> None:
    """The money of an investment account with a linked account is there. Otherwise, it could be counted twice."""
    if account.cash_mode == "linked" and account.ledger_account_id not in in_use:
        title = f"{quoted(account.name)} keeps no cash of its own."
        raise Problem("no_own_cash", title, "Choose its linked account.", status=409, field=field)


def _transfer(session: Session, line: LineFields, account_id: int, own: Account, in_use: set[int]) -> ledger.Side:
    account = session.get(Account, account_id)
    if account is None:
        raise Problem("account_unavailable", "This account no longer exists.", status=409, field="lines")
    if account is own:
        title = f"{quoted(own.name)} cannot transfer money to itself."
        raise Problem("same_account", title, "Choose another account.", field="lines")
    _require_own_cash(account, in_use, "lines")
    amount = to_minor(line.amount)
    other_amount = None if line.other_amount is None else to_minor(line.other_amount)
    if account.currency_code == own.currency_code:
        if other_amount is not None:
            title = f"{quoted(account.name)} is also in {own.currency_code}."
            raise Problem("same_currency", title, "There is only one amount.", status=409, field="lines")
        other_amount = amount
    elif other_amount is None:
        title = f"{quoted(account.name)} is in {account.currency_code}, and {quoted(own.name)} in {own.currency_code}."
        raise Problem("other_amount_missing", title, "Enter both amounts of the exchange.", status=409, field="lines")
    elif not _same_direction(amount, other_amount):
        title = "An exchange takes money from one account and gives it to the other."
        raise Problem("other_amount_wrong", title, "Check both amounts.", field="lines")
    return ledger.Side(
        ledger.Line(account.ledger_account_id, account.currency_code, -other_amount, memo=line.comment), -amount
    )


def _original(session: Session, fields: EntryFields, own: Account, others: list[ledger.Side]) -> tuple[str, int] | None:
    """What a purchase cost in a foreign currency. The bank's own amount is the one that counts."""
    if fields.original_currency is None or fields.original_amount is None:
        return None
    if fields.original_currency == own.currency_code or session.get(Currency, fields.original_currency) is None:
        advice = f"The account itself is in {own.currency_code}."
        raise Problem("currency_unavailable", "Choose another currency.", advice, status=409, field="original_currency")
    if any(side.line.currency != own.currency_code for side in others):
        title = "An exchange between two accounts already has an amount in both currencies."
        raise Problem("original_not_possible", title, status=409, field="original_amount")
    amount = to_minor(fields.original_amount)
    if not _same_direction(amount, to_minor(fields.amount)):
        title = "The original amount and the amount of the account go in opposite directions."
        raise Problem("original_wrong", title, "Check both amounts.", field="original_amount")
    return fields.original_currency, amount


def to_entry(session: Session, fields: EntryFields, earlier: Transaction | None = None) -> ledger.Entry:
    """Checks what was typed. Nothing is saved, except a payee with a new name."""
    own = find(session, Account, fields.account_id)
    in_use = {posting.ledger_account_id for posting in earlier.postings} if earlier else set()
    _require_own_cash(own, in_use, "account_id")
    amount = to_minor(fields.amount)
    first, others = ledger.Line(own.ledger_account_id, own.currency_code, amount), []
    for line in fields.lines:
        if line.category_id is not None or line.is_adjustment:
            category = (
                _adjustments_ledger(session, in_use)
                if line.category_id is None
                else _category_ledger(session, line.category_id, in_use)
            )
            value = -to_minor(line.amount)
            if line.other_amount is not None:
                raise Problem("same_currency", "A category has only one amount.", field="lines")
            others.append(ledger.Side(ledger.Line(category, own.currency_code, value, memo=line.comment), value))
        elif line.account_id is not None:
            others.append(_transfer(session, line, line.account_id, own, in_use))
        else:
            raise Problem("category_missing", "Choose a category, or an account for a transfer.", field="lines")
    if difference := amount + sum(side.given for side in others):
        title = f"The lines do not add up to the amount. The difference is {to_text(abs(difference))}."
        raise Problem("does_not_add_up", title, field="lines")
    original = _original(session, fields, own, others)
    if earlier and len(others) == 1 and earlier.postings[0].ledger_account_id == others[0].line.ledger_account_id:
        # A transfer that is changed in the other register still belongs to the account in which it was entered.
        first, other = ledger.from_the_other_side(first, others[0])
        others = [other]
        original = original and (original[0], -original[1])
    lines, rates = ledger.valued(
        session, fields.date, first, others,
        typed_rate=None if fields.rate is None else to_rate(fields.rate), typed_for=own.currency_code, earlier=earlier,
    )  # fmt: skip
    return ledger.Entry(
        kind="ordinary",
        date=fields.date,
        lines=lines,
        payee_id=_payee(session, fields),
        reference=fields.reference,
        memo=fields.comment,
        original=original,
        rates=rates,
    )


def create_entry(session: Session, fields: NewEntry) -> int:
    """Save a new entry. If the interface asks twice, because the answer was lost, it is still saved only once."""
    request = str(fields.request_id)
    existing = session.scalar(select(Transaction).where(Transaction.request_id == request))
    entry = to_entry(session, fields, existing)
    if existing is None:
        existing = ledger.post(session, entry, request)
        note_entry(session, fields.request_id, existing.id)
        drop_draft(session, fields.request_id)
    elif existing.deleted_at is not None or ledger.content(existing) != entry:
        advice = "Perhaps in another tab. Nothing was saved now. Look for it in the register, and change it there."
        raise Problem("already_saved", "This entry was already saved before.", advice, status=409)
    return existing.id


def _find(session: Session, transaction_id: int, version: int | None, *, in_bin: bool = False) -> Transaction:
    """An entry that the user can move, delete or restore."""
    transaction = find(session, Transaction, transaction_id, version)
    if transaction.kind == "opening_balance":
        advice = "It belongs to its account and is changed there."
        raise Problem("opening_balance", "This is an opening balance.", advice, status=409)
    if in_bin != (transaction.deleted_at is not None):
        title = "This entry is no longer in the recycle bin." if in_bin else "This entry is in the recycle bin."
        raise Problem("changed_meanwhile", title, "It was moved, perhaps in another tab.", status=409)
    return transaction


def change_entry(session: Session, transaction_id: int, fields: EntryChange) -> None:
    """Save a change. If exactly this is already saved, because only the answer was lost, all is well."""
    transaction = _find(session, transaction_id, None)
    if transaction.kind != "ordinary":
        raise Problem("other_kind", "This entry is changed in a form of its own.", status=409)
    entry = to_entry(session, fields, transaction)
    if ledger.content(transaction) != entry:
        find(session, Transaction, transaction_id, fields.version)
        with ledger.with_consent(session, transaction, fields.confirmed):
            ledger.change(session, transaction, entry)
    if fields.draft_id is not None:
        drop_draft(session, fields.draft_id)


def move_entry(session: Session, transaction_id: int, move: Move) -> bool:
    """One place up or down within its day. False if it is already the first or last one there."""
    account = find(session, Account, move.account_id)
    transaction = _find(session, transaction_id, None)
    moved = ledger.move_within_day(session, transaction, account, move.step)
    if moved and transaction.kind in ledger.TRADES:
        ledger.check_order(session, transaction)
    return moved


def delete_entry(session: Session, transaction_id: int, version: int, confirmed: str | None = None) -> None:
    """Into the recycle bin. If it changes later sales, or is reconciled, the user has to confirm that."""
    transaction = _find(session, transaction_id, version)
    with ledger.with_consent(session, transaction, confirmed):
        if transaction.kind in ledger.TRADES:
            trades.recycle_trade(session, transaction, confirmed)
        else:
            ledger.recycle(session, transaction)


def restore_entry(session: Session, transaction_id: int, version: int, confirmed: str | None = None) -> None:
    transaction = _find(session, transaction_id, version, in_bin=True)
    if transaction.kind in ledger.TRADES:
        trades.restore_trade(session, transaction, confirmed)
    elif transaction.kind == "valuation":
        restore_valuation(session, transaction)
    else:
        ledger.restore(session, transaction)


def erase_entry(session: Session, transaction_id: int, version: int) -> None:
    """For good. This is only possible from the recycle bin."""
    ledger.erase(session, _find(session, transaction_id, version, in_bin=True))


def empty_recycle_bin(session: Session, seen: str) -> None:
    """Delete everything in it for good, but only if it still contains exactly what the user saw."""
    if recycle_bin_now(session) != seen:
        advice = "Nothing was deleted. The page now shows the current state."
        raise Problem("changed_meanwhile", "The recycle bin has changed in the meantime.", advice, status=409)
    ledger.empty_recycle_bin(session)
