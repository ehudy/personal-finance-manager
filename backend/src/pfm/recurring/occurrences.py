"""One date of a recurring transaction, and the entry that belongs to it.

Each occurrence has a number of its own, made of the schedule and the date. It is also the number under which its
entry is saved. So it cannot be entered twice, no matter who does it: the start of the application, or the user in
two tabs at once.
"""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.db.models import Account, Category, Payee, Schedule, ScheduleLine, ScheduleOccurrence
from pfm.errors import Problem
from pfm.names import quoted

_MARK = 0x5C4  # tells such a number apart from any other


def key_of(schedule_id: int, due: date) -> uuid.UUID:
    return uuid.uuid8(schedule_id, _MARK, due.toordinal())


def _read_key(key: uuid.UUID) -> tuple[int, date] | None:
    if key.version != 8 or (key.int >> 64) & 0xFFF != _MARK:
        return None
    ordinal = key.int & (2**62 - 1)
    return (key.int >> 80, date.fromordinal(ordinal)) if 1 <= ordinal <= date.max.toordinal() else None


def find_occurrence(session: Session, schedule_id: int, due: date) -> ScheduleOccurrence | None:
    return session.scalar(
        select(ScheduleOccurrence).where(
            ScheduleOccurrence.schedule_id == schedule_id, ScheduleOccurrence.due_date == due
        )
    )


def note_entry(session: Session, request_id: uuid.UUID, transaction_id: int) -> None:
    """A new entry was saved. If it belongs to a date of a recurring transaction, that date is done."""
    parts = _read_key(request_id)
    if parts is None or session.get(Schedule, parts[0]) is None:
        return  # an entry like any other, also if its schedule was deleted in the meantime
    occurrence = find_occurrence(session, *parts)
    if occurrence is None:
        occurrence = ScheduleOccurrence(schedule_id=parts[0], due_date=parts[1])
        session.add(occurrence)
    elif occurrence.status == "entered":
        raise already_entered(occurrence)
    occurrence.status = "entered"
    occurrence.transaction_id = transaction_id
    occurrence.problem = None
    occurrence.resolved_at = now()
    session.flush()


def already_entered(occurrence: ScheduleOccurrence) -> Problem:
    title = f"The transaction of {occurrence.due_date:%d/%m/%Y} was already entered."
    advice = "If you have deleted it, you can restore it from the recycle bin."
    return Problem("already_entered", title, advice, status=409)


def describe_schedules(
    session: Session, *, account_id: int | None = None, category_id: int | None = None, payee_id: int | None = None
) -> list[str]:
    """The recurring transactions that need something, before it is deleted. One name for each."""
    needed = select(Schedule.id)
    if account_id is not None:
        lines = select(ScheduleLine.schedule_id).where(ScheduleLine.account_id == account_id)
        needed = needed.where((Schedule.account_id == account_id) | Schedule.id.in_(lines))
    if category_id is not None:
        needed = needed.where(
            Schedule.id.in_(select(ScheduleLine.schedule_id).where(ScheduleLine.category_id == category_id))
        )
    if payee_id is not None:
        needed = needed.where(Schedule.payee_id == payee_id)
    return [f"The recurring transaction {quoted(name_of(session, number))}" for number in session.scalars(needed)]


def name_of(session: Session, schedule_id: int) -> str:
    """What the user calls it: the payee, or else the first category or the account of its first line."""
    first = (ScheduleLine.schedule_id == schedule_id) & (ScheduleLine.line_no == 1)
    names = session.execute(
        select(func.coalesce(Payee.name, Category.name, Account.name))
        .select_from(Schedule)
        .join(ScheduleLine, first)
        .outerjoin(Payee, Payee.id == Schedule.payee_id)
        .outerjoin(Category, Category.id == ScheduleLine.category_id)
        .outerjoin(Account, Account.id == ScheduleLine.account_id)
        .where(Schedule.id == schedule_id)
    )
    return str(names.scalar_one())
