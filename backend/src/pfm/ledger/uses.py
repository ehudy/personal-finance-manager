"""Saying which transactions use something, before it is deleted."""

from sqlalchemy import ColumnElement, column, func, or_, select, text
from sqlalchemy.orm import Session

from pfm.db.models import Account, Posting, SecurityTransaction, Transaction

# The investment transactions that belong to the register of an account, also if its cash is somewhere else. A split
# belongs to every account that has ever had the security.
TRADES_OF = """
    SELECT s.transaction_id FROM security_transactions s WHERE :account IN (s.account_id, s.to_account_id)
      OR (s.account_id IS NULL AND s.security_id IN (
        SELECT o.security_id FROM security_transactions o WHERE :account IN (o.account_id, o.to_account_id)))"""


def touches(*ledger_account_ids: int | None) -> ColumnElement[bool]:
    """The transactions with a posting on one of these ledger accounts."""
    return Transaction.id.in_(select(Posting.transaction_id).where(Posting.ledger_account_id.in_(ledger_account_ids)))


def belongs_to(account: Account) -> ColumnElement[bool]:
    """The transactions that need this account to exist, also those whose cash is somewhere else."""
    own = or_(SecurityTransaction.account_id == account.id, SecurityTransaction.to_account_id == account.id)
    return or_(
        touches(account.ledger_account_id, account.holdings_ledger_id),
        Transaction.id.in_(select(SecurityTransaction.transaction_id).where(own)),
    )


def in_register(account: Account) -> ColumnElement[bool]:
    """The transactions that the register of this account shows."""
    if account.holdings_ledger_id is None:
        return touches(account.ledger_account_id)
    trades = text(TRADES_OF).bindparams(account=account.id).columns(column("transaction_id")).subquery()
    return or_(touches(account.ledger_account_id), Transaction.id.in_(select(trades.c.transaction_id)))


def describe_transactions(session: Session, *conditions: ColumnElement[bool]) -> list[str]:
    """How many transactions meet the conditions, in words. The recycle bin counts, because it can be restored."""
    lines = []
    for in_bin in (False, True):
        count, first, last = session.execute(
            select(func.count(), func.min(Transaction.txn_date), func.max(Transaction.txn_date)).where(
                Transaction.deleted_at.is_not(None) if in_bin else Transaction.deleted_at.is_(None), *conditions
            )
        ).one()
        if count:
            days = f"on {first:%d/%m/%Y}" if first == last else f"from {first:%d/%m/%Y} to {last:%d/%m/%Y}"
            place = " in the recycle bin" if in_bin else ""
            lines.append(f"{count:,} transaction{'s' if count > 1 else ''}{place}, {days}")
    return lines
