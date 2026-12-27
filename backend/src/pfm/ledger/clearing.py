"""Which entries were seen on a statement: docs/ACCOUNTING_RULES.md, section 10.

`cleared` means that the user has ticked the entry, and `reconciled` that its statement is completed. Then the
entry belongs to this statement, which keeps a copy of its amount and date. The two sides of a transfer are
separate, because they appear on different statements.
"""

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.db.models import Account, Reconciliation, ReconciliationItem, Transaction
from pfm.errors import Problem
from pfm.names import quoted

# The entries that can still be on a statement. An opening balance is where the first statement begins.
_OPEN = """active_postings p WHERE p.ledger_account_id = :ledger AND p.kind <> 'opening_balance'
    AND p.clear_status <> 'reconciled' AND p.txn_date <= :until"""


# --- Confirming ---------------------------------------------------------------------------------------------------
# One request can need the agreement of the user for two reasons. Then it carries both confirmations.


def confirmation_for(texts: Iterable[str]) -> str:
    """What the user confirms. It is different whenever anything else would happen."""
    return hashlib.sha256(repr(list(texts)).encode()).hexdigest()[:32]


def is_confirmed(confirmed: str | None, confirmation: str) -> bool:
    return confirmation in (confirmed or "").split(".")


def with_confirmation(confirmed: str | None, confirmation: str) -> str:
    return ".".join(filter(None, [confirmed, confirmation]))


# --- Changes of reconciled entries --------------------------------------------------------------------------------


def statements_of(session: Session, transaction: Transaction) -> dict[int, int]:
    """The completed statements on which the transaction appears, by the numbers of its postings."""
    reconciled = [posting.id for posting in transaction.postings if posting.clear_status == "reconciled"]
    if not reconciled:
        return {}
    items = select(ReconciliationItem.posting_id, ReconciliationItem.reconciliation_id)
    found = session.execute(items.where(ReconciliationItem.posting_id.in_(reconciled)))
    return {posting: number for posting, number in found if posting is not None}


def mark_for_review(session: Session, statements: Iterable[int]) -> None:
    """An entry on these statements is no longer what it was."""
    numbers = set(statements)
    if numbers:
        is_done = Reconciliation.id.in_(numbers), Reconciliation.status != "in_progress"
        session.execute(update(Reconciliation).where(*is_done).values(status="needs_review", updated_at=now()))
        session.info.setdefault("for review", set()).update(numbers)


@contextmanager
def with_consent(session: Session, transaction: Transaction, confirmed: str | None) -> Iterator[None]:
    """A reconciled entry is changed only if the user agrees.

    The change is made first, because only then it is known what it means for the statements. Without the agreement,
    the problem undoes it together with everything else in the same database transaction.
    """
    own = set(statements_of(session, transaction).values())
    yield
    disturbed: set[int] = session.info.get("for review", set())
    if not own | disturbed:
        return
    names = select(Reconciliation.id, Account.name, Reconciliation.statement_end)
    found = session.execute(
        names.join(Account, Account.id == Reconciliation.account_id)
        .where(Reconciliation.id.in_(own | disturbed))
        .order_by(Reconciliation.statement_end, Reconciliation.id)
    )
    details = [
        f"The statement of {quoted(name)} up to {end:%d/%m/%Y} "
        + ("has to be checked again." if number in disturbed else "still fits: date, amount and account stay the same.")
        for number, name, end in found
    ]
    confirmation = confirmation_for([str(transaction.id), *details])
    if not is_confirmed(confirmed, confirmation):
        title = "This entry is reconciled with a statement of your bank."
        advice = "Nothing is changed yet. Confirm it if you want to change the entry anyway."
        raise Problem(
            "reconciled", title, advice, status=409, details=details,
            confirmation=with_confirmation(confirmed, confirmation),
        )  # fmt: skip


# --- Ticking ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OpenEntries:
    """The entries that can still be on a statement."""

    ticked: int
    ticked_sum: int
    others: int
    others_sum: int
    earlier: int  # that are not ticked, and older than the statement


def open_entries(session: Session, ledger: int, start: date, end: date) -> OpenEntries:
    query = text(f"""
        SELECT count(*) FILTER (WHERE is_ticked), coalesce(sum(amount_minor) FILTER (WHERE is_ticked), 0),
               count(*) FILTER (WHERE NOT is_ticked), coalesce(sum(amount_minor) FILTER (WHERE NOT is_ticked), 0),
               count(*) FILTER (WHERE NOT is_ticked AND txn_date < :start)
        FROM (SELECT p.amount_minor, p.txn_date, p.clear_status = 'cleared' AS is_ticked FROM {_OPEN})""")  # noqa: S608
    found = session.execute(query, {"ledger": ledger, "until": end.isoformat(), "start": start.isoformat()}).one()
    return OpenEntries(*found)


def tick(
    session: Session, ledger: int, end: date, is_cleared: bool, postings: Sequence[int] | None = None
) -> None:  # fmt: skip
    """Mark entries as seen on the statement, or not. Without their numbers, all that can be on it."""
    chosen = "" if postings is None else "AND p.id IN (SELECT value FROM json_each(:postings))"
    statement = text(f"""
        UPDATE postings SET clear_status = :wanted WHERE clear_status = :other
          AND id IN (SELECT p.id FROM {_OPEN} {chosen})""")  # noqa: S608
    wanted, other = ("cleared", "none") if is_cleared else ("none", "cleared")
    values = {"ledger": ledger, "until": end.isoformat(), "wanted": wanted, "other": other}
    session.execute(statement, values | ({} if postings is None else {"postings": json.dumps(list(postings))}))
    session.expire_all()


def set_seen(session: Session, posting: int, is_seen: bool) -> None:
    """The entry belongs to a row of a file from the bank, or no longer. A completed statement stays as it is."""
    values: Mapping[str, object] = {"id": posting, "wanted": "cleared" if is_seen else "none"}
    session.execute(
        text("UPDATE postings SET clear_status = :wanted WHERE id = :id AND clear_status <> 'reconciled'"), values
    )
    session.expire_all()


# --- Completing ---------------------------------------------------------------------------------------------------

# What a statement calls an entry, for as long as the entry exists and after that.
_DESCRIPTION = """coalesce(
    (SELECT name FROM payees WHERE id = p.payee_id),
    (SELECT s.name FROM security_transactions d JOIN securities s ON s.id = d.security_id
     WHERE d.transaction_id = p.transaction_id),
    (SELECT memo FROM transactions WHERE id = p.transaction_id),
    (SELECT '[' || a.name || ']' FROM postings o JOIN accounts a ON a.ledger_account_id = o.ledger_account_id
     WHERE o.transaction_id = p.transaction_id AND o.id <> p.id ORDER BY o.line_no LIMIT 1), '')"""


def settle(session: Session, statement: Reconciliation, ledger: int) -> None:
    """The ticked entries become reconciled, and belong to this statement from now on."""
    values = {"number": statement.id, "ledger": ledger, "until": statement.statement_end.isoformat()}
    session.execute(
        text(f"""
            INSERT INTO reconciliation_items (reconciliation_id, posting_id, amount_minor, txn_date, description)
            SELECT :number, p.id, p.amount_minor, p.txn_date, {_DESCRIPTION} FROM {_OPEN}
              AND p.clear_status = 'cleared' ORDER BY p.txn_date, p.day_seq, p.id"""),  # noqa: S608
        values,
    )
    session.execute(
        text("""UPDATE postings SET clear_status = 'reconciled'
                WHERE id IN (SELECT posting_id FROM reconciliation_items WHERE reconciliation_id = :number)"""),
        {"number": statement.id},
    )
    session.expire_all()


_DELETED = """SELECT i.posting_id FROM reconciliation_items i JOIN postings p ON p.id = i.posting_id
    JOIN transactions t ON t.id = p.transaction_id WHERE i.reconciliation_id = :number AND t.deleted_at IS NOT NULL"""


def release(session: Session, statement: Reconciliation) -> None:
    """The entries are only ticked again, and belong to no statement. Those in the recycle bin lose their mark."""
    number = {"number": statement.id}
    session.execute(text(f"UPDATE postings SET clear_status = 'none' WHERE id IN ({_DELETED})"), number)  # noqa: S608
    session.execute(
        text("""UPDATE postings SET clear_status = 'cleared' WHERE clear_status = 'reconciled'
                AND id IN (SELECT posting_id FROM reconciliation_items WHERE reconciliation_id = :number)"""),
        number,
    )
    session.execute(text("DELETE FROM reconciliation_items WHERE reconciliation_id = :number"), number)
    session.expire_all()


def accept_changes(session: Session, statement: Reconciliation) -> None:
    """The statement takes its entries as they are now. Deleted ones no longer belong to it."""
    number = {"number": statement.id}
    session.execute(text(f"UPDATE postings SET clear_status = 'none' WHERE id IN ({_DELETED})"), number)  # noqa: S608
    session.execute(
        text("""DELETE FROM reconciliation_items WHERE reconciliation_id = :number AND (
                  posting_id IS NULL OR posting_id NOT IN (SELECT id FROM active_postings))"""),
        number,
    )
    session.execute(
        text(f"""
            UPDATE reconciliation_items SET (amount_minor, txn_date, description) = (
              SELECT p.amount_minor, p.txn_date, {_DESCRIPTION} FROM active_postings p
              WHERE p.id = reconciliation_items.posting_id)
            WHERE reconciliation_id = :number"""),  # noqa: S608
        number,
    )
    session.expire_all()
