"""Balances. They are always sums of postings and are stored nowhere."""

from datetime import date
from typing import NamedTuple

from sqlalchemy import case, column, func, select, table
from sqlalchemy.orm import Session

from pfm.db.models import LedgerAccount

# The view leaves out transactions in the recycle bin. Read balances only through it.
ACTIVE_POSTINGS = table("active_postings", column("ledger_account_id"), column("amount_minor"), column("txn_date"))


class Balance(NamedTuple):
    """In the smallest unit of the currency of the account."""

    today: int
    projected: int  # with the entries that have a later date
    until: date | None  # the last of these dates, or None if there are none


def account_balances(session: Session, today: date) -> dict[int, Balance]:
    """The balances of every account of the user, by ledger account."""
    account, amount, day = (ACTIVE_POSTINGS.c[name] for name in ("ledger_account_id", "amount_minor", "txn_date"))
    own = select(LedgerAccount.id).where(LedgerAccount.role == "account")
    limit = today.isoformat()
    query = (
        select(
            account,
            func.sum(case((day <= limit, amount), else_=0)),
            func.sum(amount),
            func.max(case((day > limit, day))),
        )
        .where(account.in_(own))
        .group_by(account)
    )
    return {
        number: Balance(now, projected, date.fromisoformat(until) if until else None)
        for number, now, projected, until in session.execute(query)
    }
