"""Reconciling an account with a statement: ticking entries until they add up to what the bank says."""

import uuid
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Row, select, text
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.clock import now
from pfm.db.models import Account, AccountType, Posting, Reconciliation, StatementStatus, Transaction
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import CalendarDate, Comment, Fields, MoneyText, RecordId, to_minor, to_text
from pfm.names import quoted


class StatementFields(Fields):
    """What stands on the statement. What the user owes is negative, as in the register."""

    statement_start: CalendarDate
    statement_end: CalendarDate
    opening_balance: MoneyText
    closing_balance: MoneyText


class Ticks(Fields):
    is_cleared: bool
    posting_ids: list[RecordId] | None = Field(max_length=500)  # None for all that can be on the statement


class Completion(Fields):
    difference: MoneyText  # as the user sees it
    note: Comment  # why there is a difference
    adjustment: MoneyText | None = None  # of the entry that balances it, as the user sees it. 0.00 removes this entry


class Adjustment(BaseModel):
    """The entry that balances the difference of a statement."""

    transaction_id: int
    date: date
    amount: str
    reason: str | None


class ChangedEntry(BaseModel):
    """An entry that is not the same as when its statement was completed."""

    reconciliation_id: int
    transaction_id: int | None  # None if it no longer exists, or is in the recycle bin
    description: str
    amount: str
    now_amount: str | None
    now_date: date | None
    date: date


class StatementDetails(BaseModel):
    id: int
    account_id: int
    statement_start: date
    statement_end: date
    opening_balance: str
    closing_balance: str
    status: StatementStatus
    entries: int  # that are ticked or reconciled
    cleared_balance: str  # the opening balance and these entries
    difference: str  # what is missing until the closing balance
    note: str | None
    adjustment: Adjustment | None
    completed_at: str | None
    is_latest: bool  # only this one can be opened again


class Statement(StatementDetails):
    """One statement with everything that the user has to know to complete it."""

    other_entries: int  # that are not ticked
    earlier_entries: int  # among them, those from before the statement begins
    needed_adjustment: str  # the amount of an entry that would balance everything. An earlier one is not counted
    changes: list[ChangedEntry]


class NextStatement(BaseModel):
    """How the next statement probably begins."""

    statement_start: date
    opening_balance: str


class AccountStatements(BaseModel):
    statements: list[StatementDetails]  # the newest first
    next: NextStatement
    reconciled_balance: str  # the opening balance of the account, and all its reconciled entries
    changes: list[ChangedEntry]


class AccountState(BaseModel):
    """For the list of all accounts."""

    account_id: int
    open_entries: int  # until today
    last: StatementDetails | None  # that was completed
    in_progress: int | None
    needs_review: int  # so many statements


# --- Reading ------------------------------------------------------------------------------------------------------


def _reconcilable(session: Session) -> list[Account]:
    query = select(Account).join(AccountType, AccountType.id == Account.account_type_id)
    return list(session.scalars(query.where(AccountType.behavior != "valued", Account.cash_mode.is_not("linked"))))


def require_reconcilable(session: Session, account: Account) -> None:
    """There has to be a balance of its own that a bank can confirm."""
    if account.cash_mode == "linked":
        title = f"{quoted(account.name)} keeps no cash of its own."
        raise Problem("not_reconcilable", title, "Reconcile its linked account.", status=409)
    if session.get_one(AccountType, account.account_type_id).behavior == "valued":
        title = f"The value of {quoted(account.name)} is stated by hand."
        raise Problem("not_reconcilable", title, "So it always agrees with its last statement.", status=409)


def _entries_of(session: Session, statements: list[Reconciliation]) -> dict[int, tuple[int, int]]:
    """How many entries each completed statement has, and what they add up to now."""
    found = session.execute(
        text("""
            SELECT i.reconciliation_id, count(p.id), coalesce(sum(p.amount_minor), 0)
            FROM reconciliation_items i LEFT JOIN active_postings p ON p.id = i.posting_id
            JOIN reconciliations r ON r.id = i.reconciliation_id WHERE r.account_id IN (
              SELECT value FROM json_each(:accounts)) GROUP BY i.reconciliation_id"""),
        {"accounts": str(sorted({one.account_id for one in statements}))},
    )
    return {number: (count, total) for number, count, total in found}


def _adjustments(session: Session, statements: list[Reconciliation]) -> dict[int, Adjustment]:
    """The entries that balance these statements. One that was deleted, moved or explained later is none any more."""
    found = session.execute(
        text("""
            SELECT r.id, p.transaction_id, p.txn_date, p.amount_minor, t.memo
            FROM reconciliations r JOIN accounts a ON a.id = r.account_id
            JOIN active_postings p ON p.transaction_id = r.adjustment_id AND p.ledger_account_id = a.ledger_account_id
            JOIN transactions t ON t.id = p.transaction_id
            WHERE r.id IN (SELECT value FROM json_each(:numbers)) AND EXISTS (
              SELECT 1 FROM postings o WHERE o.transaction_id = t.id AND o.ledger_account_id = :adjustments)"""),
        {"numbers": str([one.id for one in statements]), "adjustments": ledger.adjustments_account(session).id},
    )
    return {
        number: Adjustment(transaction_id=entry, date=day, amount=to_text(amount), reason=reason)
        for number, entry, day, amount, reason in found
    }


def _details(session: Session, statements: list[Reconciliation]) -> list[StatementDetails]:
    """All statements of some accounts, in the order of their dates."""
    entries, details, adjustments = _entries_of(session, statements), [], _adjustments(session, statements)
    latest = {one.account_id: one.id for one in statements if one.status != "in_progress"}
    for one in statements:
        if one.status == "in_progress":
            ledger_id = session.get_one(Account, one.account_id).ledger_account_id
            ticked = ledger.open_entries(session, ledger_id, one.statement_start, one.statement_end)
            count, total = ticked.ticked, ticked.ticked_sum
        else:
            count, total = entries.get(one.id, (0, 0))
        cleared = one.opening_balance_minor + total
        details.append(
            StatementDetails(
                id=one.id, account_id=one.account_id, statement_start=one.statement_start,
                statement_end=one.statement_end, opening_balance=to_text(one.opening_balance_minor),
                closing_balance=to_text(one.closing_balance_minor), status=one.status, entries=count,
                cleared_balance=to_text(cleared), difference=to_text(one.closing_balance_minor - cleared),
                note=one.difference_note, adjustment=adjustments.get(one.id), completed_at=one.completed_at,
                is_latest=latest.get(one.account_id) == one.id,
            )
        )  # fmt: skip
    return details


def _statements(session: Session, *accounts: int) -> list[Reconciliation]:
    query = select(Reconciliation).where(Reconciliation.account_id.in_(accounts))
    return list(session.scalars(query.order_by(Reconciliation.statement_end, Reconciliation.id)))


def _changed(session: Session, condition: str, number: int) -> list[ChangedEntry]:
    """At most a few hundred, because nobody reads more."""

    def details(row: Row[Any]) -> ChangedEntry:
        return ChangedEntry(
            reconciliation_id=row.reconciliation_id, transaction_id=row.transaction_id, description=row.description,
            date=row.txn_date, amount=to_text(row.amount_minor), now_date=row.now_date,
            now_amount=None if row.now_amount is None else to_text(row.now_amount),
        )  # fmt: skip

    found = session.execute(
        text(f"""
            SELECT i.reconciliation_id, i.description, i.txn_date, i.amount_minor, p.transaction_id,
                   p.txn_date AS now_date, p.amount_minor AS now_amount
            FROM reconciliation_items i JOIN reconciliations r ON r.id = i.reconciliation_id
            LEFT JOIN active_postings p ON p.id = i.posting_id
            WHERE {condition} AND r.status = 'needs_review' AND (
              p.id IS NULL OR p.amount_minor <> i.amount_minor OR p.txn_date <> i.txn_date)
            ORDER BY r.statement_end, i.txn_date, i.id LIMIT 300"""),  # noqa: S608
        {"number": number},
    )
    return [details(row) for row in found]


def list_states(session: Session) -> list[AccountState]:
    """Every account that can be reconciled, and how far the user is."""
    accounts = _reconcilable(session)
    known = _details(session, _statements(session, *(account.id for account in accounts)))
    open_entries: dict[int, int] = dict(
        session.execute(
            text("""SELECT ledger_account_id, count(*) FROM active_postings
                    WHERE clear_status <> 'reconciled' AND kind <> 'opening_balance' AND txn_date <= :today
                    GROUP BY ledger_account_id"""),
            {"today": date.today().isoformat()},  # noqa: DTZ011
        ).all()
    )
    states = []
    for account in accounts:
        own = [one for one in known if one.account_id == account.id]
        done = [one for one in own if one.status != "in_progress"]
        states.append(
            AccountState(
                account_id=account.id, open_entries=open_entries.get(account.ledger_account_id, 0),
                last=done[-1] if done else None,
                in_progress=next((one.id for one in own if one.status == "in_progress"), None),
                needs_review=sum(one.status == "needs_review" for one in own),
            )
        )  # fmt: skip
    return states


def _opening(session: Session, account: Account) -> tuple[date, int]:
    opening = session.get_one(Transaction, account.opening_transaction_id)
    amount = next(one.amount_minor for one in opening.postings if one.ledger_account_id == account.ledger_account_id)
    return opening.txn_date, amount


def list_statements(session: Session, account_id: int) -> AccountStatements:
    account = find(session, Account, account_id)
    require_reconcilable(session, account)
    statements = _statements(session, account.id)
    done = [one for one in statements if one.status != "in_progress"]
    begins, opening = _opening(session, account)
    proposal = (
        (done[-1].statement_end + timedelta(days=1), done[-1].closing_balance_minor) if done else (begins, opening)
    )
    reconciled = session.scalar(
        text("""SELECT coalesce(sum(amount_minor), 0) FROM active_postings
                WHERE ledger_account_id = :ledger AND clear_status = 'reconciled'"""),
        {"ledger": account.ledger_account_id},
    )
    return AccountStatements(
        statements=_details(session, statements)[::-1],
        next=NextStatement(statement_start=proposal[0], opening_balance=to_text(proposal[1])),
        reconciled_balance=to_text(opening + (reconciled or 0)),
        changes=_changed(session, "r.account_id = :number", account.id),
    )


def read_statement(session: Session, number: int) -> Statement:
    statement = _find(session, number)
    [details] = [one for one in _details(session, _statements(session, statement.account_id)) if one.id == number]
    others = earlier = needed = 0
    if statement.status == "in_progress":
        found = _open_entries(session, statement)
        others, earlier = found.others, found.earlier
        existing = _open_adjustment(session, statement)  # perhaps one that a deleted statement has left
        needed = _needed(session, statement, existing)
        details.adjustment = None if existing is None else _as_details(session, statement, existing)
    changes = _changed(session, "r.id = :number", number)
    return Statement(
        **details.model_dump(), other_entries=others, earlier_entries=earlier, needed_adjustment=to_text(needed),
        changes=changes,
    )  # fmt: skip


# --- Working on a statement ---------------------------------------------------------------------------------------


def _find(session: Session, number: int, *allowed: StatementStatus) -> Reconciliation:
    statement = session.get(Reconciliation, number)
    if statement is None:
        advice = "It was deleted, perhaps in another tab."
        raise Problem("not_found", "This reconciliation no longer exists.", advice, status=404)
    if allowed and statement.status not in allowed:
        advice = "Perhaps in another tab. Nothing was changed now."
        raise Problem("changed_meanwhile", "The state of this reconciliation has changed.", advice, status=409)
    return statement


def _ledger_of(session: Session, statement: Reconciliation) -> int:
    return session.get_one(Account, statement.account_id).ledger_account_id


def _open_entries(session: Session, statement: Reconciliation) -> ledger.OpenEntries:
    start, end = statement.statement_start, statement.statement_end
    return ledger.open_entries(session, _ledger_of(session, statement), start, end)


def _set(session: Session, statement: Reconciliation, account: Account, fields: StatementFields) -> None:
    """The statements of an account follow each other, so that each one continues the one before."""
    if fields.statement_end < fields.statement_start:
        raise Problem("dates_wrong", "The statement ends before it begins.", field="statement_end")
    begins, _ = _opening(session, account)
    if fields.statement_end < begins:
        title = f"The account {quoted(account.name)} begins on {begins:%d/%m/%Y}."
        raise Problem("before_opening", title, status=409, field="statement_end")
    done = [one for one in _statements(session, account.id) if one.status != "in_progress"]
    if done and fields.statement_end <= done[-1].statement_end:
        title = f"This account is already reconciled up to {done[-1].statement_end:%d/%m/%Y}."
        advice = "Choose a later end. To correct the last statement, open it again."
        raise Problem("already_reconciled", title, advice, status=409, field="statement_end")
    statement.statement_start, statement.statement_end = fields.statement_start, fields.statement_end
    statement.opening_balance_minor = to_minor(fields.opening_balance)
    statement.closing_balance_minor = to_minor(fields.closing_balance)


def begin_statement(session: Session, account_id: int, fields: StatementFields) -> int:
    account = find(session, Account, account_id)
    require_reconcilable(session, account)
    if any(one.status == "in_progress" for one in _statements(session, account.id)):
        title = f"A statement of {quoted(account.name)} is already in progress."
        raise Problem("in_progress", title, "Complete it first, or delete it.", status=409)
    statement = Reconciliation(account_id=account.id)
    _set(session, statement, account, fields)
    session.add(statement)
    session.flush()
    return statement.id


def change_statement(session: Session, number: int, fields: StatementFields) -> None:
    statement = _find(session, number, "in_progress")
    _set(session, statement, session.get_one(Account, statement.account_id), fields)


def tick_entries(session: Session, number: int, ticks: Ticks) -> None:
    """Entries that were deleted or reconciled in the meantime are left out, as the page then shows."""
    statement = _find(session, number, "in_progress")
    ledger.tick(session, _ledger_of(session, statement), statement.statement_end, ticks.is_cleared, ticks.posting_ids)


# --- The entry that balances a difference -------------------------------------------------------------------------


def _own_posting(session: Session, statement: Reconciliation, transaction: Transaction) -> Posting:
    own = _ledger_of(session, statement)
    return next(one for one in transaction.postings if one.ledger_account_id == own)


def _as_details(session: Session, statement: Reconciliation, transaction: Transaction) -> Adjustment:
    amount = to_text(_own_posting(session, statement, transaction).amount_minor)
    return Adjustment(transaction_id=transaction.id, date=transaction.txn_date, amount=amount, reason=transaction.memo)


def _open_adjustment(session: Session, statement: Reconciliation) -> Transaction | None:
    """An earlier adjustment that is not reconciled: of this statement, or left by one that was deleted.

    It is changed instead of making another one, so an account never has two for the same difference.
    """
    found = session.scalar(
        text("""
            SELECT p.transaction_id FROM active_postings p JOIN postings o ON o.transaction_id = p.transaction_id
            WHERE p.ledger_account_id = :ledger AND o.ledger_account_id = :adjustments AND p.kind = 'ordinary'
              AND p.clear_status <> 'reconciled' AND p.txn_date <= :until
              AND (SELECT count(*) FROM postings WHERE transaction_id = p.transaction_id) = 2
              AND NOT EXISTS (
                SELECT 1 FROM reconciliations r WHERE r.adjustment_id = p.transaction_id AND r.id <> :number)
            ORDER BY p.transaction_id = :own DESC, p.txn_date DESC, p.transaction_id DESC LIMIT 1"""),
        {
            "ledger": _ledger_of(session, statement), "adjustments": ledger.adjustments_account(session).id,
            "until": statement.statement_end.isoformat(), "own": statement.adjustment_id or 0, "number": statement.id,
        },
    )  # fmt: skip
    return None if found is None else session.get_one(Transaction, found)


def _needed(session: Session, statement: Reconciliation, existing: Transaction | None) -> int:
    """What one entry has to add, so that the ticked ones lead to the closing balance."""
    others = _open_entries(session, statement).ticked_sum
    if existing is not None:
        own = _own_posting(session, statement, existing)
        others -= own.amount_minor if own.clear_status == "cleared" else 0
    return statement.closing_balance_minor - statement.opening_balance_minor - others


def _adjust(session: Session, statement: Reconciliation, seen: Completion) -> None:
    """Make the entry that balances the statement, or change the one that is there. The user has seen its amount."""
    existing = _open_adjustment(session, statement)
    needed = _needed(session, statement, existing)
    if to_minor(seen.adjustment or "0.00") != needed:
        raise _changed_meanwhile()
    if needed == 0:
        if existing is not None:
            ledger.recycle(session, existing)
        return
    if seen.note is None:
        title = "An adjustment needs a reason."
        raise Problem("difference_unexplained", title, "It is shown in the register.", status=409, field="note")
    account = session.get_one(Account, statement.account_id)
    first = ledger.Line(account.ledger_account_id, account.currency_code, needed)
    other = ledger.Line(ledger.adjustments_account(session).id, account.currency_code, -needed)
    lines, rates = ledger.valued(
        session, statement.statement_end, first, [ledger.Side(other, -needed)],
        typed_rate=None, typed_for=account.currency_code, earlier=existing,
    )  # fmt: skip
    entry = ledger.Entry(
        kind="ordinary", date=statement.statement_end, lines=lines, memo=seen.note, rates=rates,
        payee_id=existing.payee_id if existing else None, reference=existing.reference if existing else None,
    )  # fmt: skip
    if existing is None:
        existing = ledger.post(session, entry, str(uuid.uuid4()))
    else:
        ledger.change(session, existing, entry)
    ledger.set_seen(session, _own_posting(session, statement, existing).id, is_seen=True)


def _forget_adjustment(session: Session, statement: Reconciliation) -> None:
    """If it was deleted, moved or explained in the meantime, the statement has none any more."""
    if statement.id not in _adjustments(session, [statement]):
        statement.adjustment_id = None


# --- Completing ---------------------------------------------------------------------------------------------------


def _changed_meanwhile() -> Problem:
    advice = "Nothing was completed. The page now shows the current state."
    return Problem("changed_meanwhile", "The entries have changed in the meantime.", advice, status=409)


def _complete(statement: Reconciliation, seen: Completion, difference: int) -> None:
    """A difference is recorded with its reason. It becomes an entry only if the user has asked for that before."""
    if difference and seen.note is None:
        title = f"There is still a difference of {to_text(difference)}."
        advice = "Look for the reason first. If you want to complete it anyway, explain the difference."
        raise Problem("difference_unexplained", title, advice, status=409, field="note")
    statement.status, statement.completed_at = "completed", now()
    statement.difference_minor, statement.difference_note = difference, seen.note if difference else None


def _missing(statement: Reconciliation, total: int) -> int:
    """Between the entries of the statement and its closing balance."""
    return statement.closing_balance_minor - statement.opening_balance_minor - total


def complete_statement(session: Session, number: int, seen: Completion) -> None:
    statement = _find(session, number, "in_progress")
    if to_minor(seen.difference) != _missing(statement, _open_entries(session, statement).ticked_sum):
        raise _changed_meanwhile()
    if seen.adjustment is not None:
        _adjust(session, statement, seen)
    used = _open_adjustment(session, statement)
    is_ticked = used is not None and _own_posting(session, statement, used).clear_status == "cleared"
    statement.adjustment_id = used.id if used is not None and is_ticked else None
    ledger.settle(session, statement, _ledger_of(session, statement))
    _, total = _entries_of(session, [statement]).get(statement.id, (0, 0))
    _complete(statement, seen, _missing(statement, total))


def confirm_review(session: Session, number: int, seen: Completion) -> None:
    """The user has looked at what has changed. The statement takes its entries as they are now."""
    statement = _find(session, number, "needs_review")
    if seen.adjustment is not None:
        title = "This statement is completed. An adjustment is only possible while you work on it."
        raise Problem("adjustment_not_possible", title, "Open the statement again first.", status=409)
    _, total = _entries_of(session, [statement]).get(statement.id, (0, 0))
    if to_minor(seen.difference) != _missing(statement, total):
        raise _changed_meanwhile()
    ledger.accept_changes(session, statement)
    _forget_adjustment(session, statement)
    _complete(statement, seen, _missing(statement, total))


def reopen_statement(session: Session, number: int) -> None:
    """Only the last one, because the next statement begins where this one ends."""
    statement = _find(session, number, "completed", "needs_review")
    others = [one for one in _statements(session, statement.account_id) if one is not statement]
    if any(one.status == "in_progress" for one in others):
        title = "The next statement is already in progress."
        raise Problem("in_progress", title, "Complete it first, or delete it.", status=409)
    if any(one.statement_end > statement.statement_end for one in others):
        title = "Only the last statement of an account can be opened again."
        raise Problem("not_the_last", title, "Open the later ones first.", status=409)
    ledger.release(session, statement)
    _forget_adjustment(session, statement)
    statement.status, statement.completed_at = "in_progress", None
    statement.difference_minor = statement.difference_note = None


def delete_statement(session: Session, number: int) -> None:
    """Only one that is not completed. The entries stay ticked, because they were seen on a statement."""
    session.delete(_find(session, number, "in_progress"))
