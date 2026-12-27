"""The ledger accounts: one for each account and category of the user, and a few internal ones."""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.db.models import LedgerAccount


def open_ledger_account(
    session: Session, ledger_class: str, role: Literal["account", "holdings", "category"], currency: str | None = None
) -> LedgerAccount:
    """An account of the user accepts only its own currency. Categories accept every currency."""
    account = LedgerAccount(ledger_class=ledger_class, role=role, currency_code=currency)
    session.add(account)
    session.flush()
    return account


def close_ledger_account(session: Session, ledger_account_id: int) -> None:
    """Delete a ledger account. The database refuses this while it has postings."""
    session.delete(session.get_one(LedgerAccount, ledger_account_id))
    session.flush()


def internal_account(session: Session, system_code: str) -> LedgerAccount:
    """One of those that the user never sees as an account: see docs/ACCOUNTING_RULES.md, section 3."""
    return session.scalars(select(LedgerAccount).where(LedgerAccount.system_code == system_code)).one()


def adjustments_account(session: Session) -> LedgerAccount:
    """The other side of an entry that balances the difference of a statement."""
    return internal_account(session, "reconciliation_adjustments")


def opening_balances_account(session: Session) -> LedgerAccount:
    """The other side of every opening balance."""
    return internal_account(session, "opening_balances")


def exchange_account(session: Session) -> LedgerAccount:
    """It gives one currency and takes another, so that an exchange adds up to zero in both of them."""
    return internal_account(session, "currency_exchange")
