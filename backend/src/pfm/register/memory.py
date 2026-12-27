"""What the application remembers of earlier entries, so that the user does not type it again."""

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from pfm import ledger
from pfm.db.models import Account, Category, Payee, Transaction
from pfm.editing import find
from pfm.fields import to_text
from pfm.register.rows import LineDetails, line_details

# So many entries of a payee are looked at. Older ones say little about the next one.
_LATEST = 50


_Seen = tuple[ledger.Line, list[ledger.Side]]


class Remembered(BaseModel):
    """What a payee's last entry would look like in the register of the account."""

    amount: str | None  # None in another currency
    lines: list[LineDetails]
    category_ids: list[int]  # used with this payee before, the latest first


def _seen_from(account: int, first: ledger.Line, others: list[ledger.Side]) -> _Seen | None:
    """The line of this account and the others. None if the entry is a split that belongs to another account."""
    if first.ledger_account_id == account:
        return first, others
    if len(others) == 1 and others[0].line.ledger_account_id == account:
        first, other = ledger.from_the_other_side(first, others[0])
        return first, [other]
    return None


def remember(session: Session, account_id: int, payee_id: int) -> Remembered:
    """The last entry in this account counts first, and otherwise the last one in any other account."""
    account, payee = find(session, Account, account_id), find(session, Payee, payee_id)
    latest = (
        select(Transaction)
        .where(Transaction.payee_id == payee.id, Transaction.kind == "ordinary", Transaction.deleted_at.is_(None))
        .order_by(Transaction.txn_date.desc(), Transaction.day_seq.desc(), Transaction.id.desc())
        .limit(_LATEST)
        .options(selectinload(Transaction.postings), selectinload(Transaction.rates))
    )
    exchange = ledger.exchange_account(session).id
    entries = [ledger.sides(ledger.content(transaction).lines, exchange) for transaction in session.scalars(latest)]
    active = {category.id: category for category in session.scalars(select(Category).where(Category.is_active))}
    categories = {
        category.ledger_account_id: category.id
        for category in active.values()
        if category.parent_id is None or category.parent_id in active
    }
    accounts = dict(session.execute(select(Account.ledger_account_id, Account.id)).all())
    used = [
        categories[side.line.ledger_account_id]
        for _, others in entries
        for side in others
        if side.line.ledger_account_id in categories
    ]

    own = account.ledger_account_id
    here = [seen for first, others in entries if (seen := _seen_from(own, first, others))]
    elsewhere = [
        (first, others)
        for first, others in entries
        if own not in {first.ledger_account_id, *(side.line.ledger_account_id for side in others)}
    ]
    if not here and not elsewhere:
        return Remembered(amount=None, lines=[], category_ids=list(dict.fromkeys(used)))
    first, others = (here or elsewhere)[0]
    same_currency = first.currency == account.currency_code
    adjustments = ledger.adjustments_account(session).id
    lines = [line_details(first, side, categories, accounts, adjustments) for side in others]
    # An inactive category is not offered, and neither is a transfer of an account that has another currency.
    usable = all(line.category_id is not None or (line.account_id is not None and same_currency) for line in lines)
    return Remembered(
        amount=to_text(first.amount) if same_currency and first.amount else None,
        lines=lines if usable and (same_currency or len(lines) == 1) else [],
        category_ids=list(dict.fromkeys(used)),
    )
