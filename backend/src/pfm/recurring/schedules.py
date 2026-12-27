"""Recurring transactions: what the user has planned, and what becomes of it on each date.

A planned date is not a transaction. It affects no balance until it is entered: by the application on that day, if
the user wants that, and otherwise by the user.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from pfm.clock import now
from pfm.db.models import (
    Account,
    Payee,
    Posting,
    Schedule,
    ScheduleLine,
    ScheduleOccurrence,
    ScheduleStatus,
    Transaction,
    Unit,
)
from pfm.editing import find, mark_changed
from pfm.errors import Problem
from pfm.fields import CalendarDate, Comment, Fields, MoneyText, to_minor, to_text
from pfm.recurring.occurrences import already_entered, find_occurrence, key_of
from pfm.recurring.rhythm import Rhythm
from pfm.register.entries import EntryFields, LineFields, NewEntry, create_entry, to_entry
from pfm.register.rows import LineDetails

log = logging.getLogger("pfm.recurring")

_MOST_PASSED = 400  # dates that are entered afterwards when a schedule begins in the past
_AHEAD = 60  # days that the page shows


class ScheduleFields(EntryFields):
    """The entry as it will be on each date, and when that is. Its date is the first one."""

    unit: Unit
    interval: int = Field(ge=1, le=1000)
    end_date: CalendarDate | None
    times: int | None = Field(ge=1, le=10_000)
    is_variable: bool  # the amount is only an estimate
    is_automatic: bool
    remind_days: int = Field(ge=0, le=60)

    @model_validator(mode="after")
    def _only_what_repeats(self) -> Self:
        if self.original_currency is not None or self.rate is not None:
            raise ValueError("the price abroad and the rate are different each time")
        if self.end_date is not None and self.times is not None:
            raise ValueError("a schedule has one end")
        return self


class NewSchedule(ScheduleFields):
    entered_until: CalendarDate | None  # earlier dates are not entered, because the user has done that already


class ScheduleChange(ScheduleFields):
    version: int


class OccurrenceFields(Fields):
    """What is different on one date."""

    date: CalendarDate
    amount: MoneyText
    comment: Comment


class NewStatus(Fields):
    version: int
    status: ScheduleStatus


class ScheduleDetails(BaseModel):
    id: int
    version: int
    account_id: int
    payee_id: int | None
    payee: str | None
    reference: str | None
    comment: str | None
    currency_code: str
    amount: str
    lines: list[LineDetails]
    start_date: date
    unit: Unit
    interval: int
    end_date: date | None
    times: int | None
    is_variable: bool
    is_automatic: bool
    remind_days: int
    status: ScheduleStatus | Literal["finished"]
    next_date: date | None
    entered: int  # how many dates have become an entry


class OccurrenceDetails(BaseModel):
    """A date of a schedule. It is not an entry, unless it has the state "entered"."""

    key: str  # the number under which its entry will be saved
    schedule_id: int
    due_date: date
    date: date  # another one if the user has moved it
    amount: str
    comment: str | None
    state: Literal["waiting", "upcoming", "skipped", "entered"]
    is_changed: bool
    is_soon: bool
    problem: str | None  # why it could not be entered automatically
    transaction_id: int | None  # None if its entry was deleted for good
    is_deleted: bool = False  # the entry is in the recycle bin, or was deleted for good


class RecurringState(BaseModel):
    schedules: list[ScheduleDetails]
    waiting: list[OccurrenceDetails]
    upcoming: list[OccurrenceDetails]
    unseen: list[OccurrenceDetails]  # entered automatically, and the user does not know it yet


class Summary(BaseModel):
    """For every page."""

    waiting: int
    unseen: int
    soon: int


class Dates(BaseModel):
    """What a rhythm means, before it is saved."""

    passed: int
    next: list[date]


def rhythm_of(schedule: Schedule) -> Rhythm:
    return Rhythm(
        schedule.start_date, schedule.frequency_unit, schedule.frequency_interval, schedule.end_date,
        schedule.max_occurrences,
    )  # fmt: skip


def _day_of(occurrence: ScheduleOccurrence) -> date:
    return occurrence.moved_to or occurrence.due_date


# --- What the user sees


def preview_dates(rhythm: Rhythm, done: date | None, today: date) -> Dates:
    """Without the dates up to the day `done`, for which the user has already entered something."""
    yesterday, before = today - timedelta(days=1), rhythm.start - timedelta(days=1)
    coming = rhythm.after(max(yesterday, before, done or before))
    passed = sum(1 for _ in rhythm.between(done or before, yesterday))
    return Dates(passed=passed, next=[day for day, _ in zip(coming, range(4), strict=False)])


@dataclass
class _Loaded:
    schedule: Schedule
    currency: str
    payee: str | None
    occurrences: dict[date, ScheduleOccurrence]


def _load(session: Session) -> list[_Loaded]:
    rows = session.execute(
        select(Schedule, Account.currency_code, Payee.name)
        .join(Account, Account.id == Schedule.account_id)
        .outerjoin(Payee, Payee.id == Schedule.payee_id)
        .options(selectinload(Schedule.lines))
        .order_by(Schedule.id)
    ).all()
    occurrences: dict[int, dict[date, ScheduleOccurrence]] = {}
    for one in session.scalars(select(ScheduleOccurrence)):
        occurrences.setdefault(one.schedule_id, {})[one.due_date] = one
    return [_Loaded(schedule, currency, payee, occurrences.get(schedule.id, {})) for schedule, currency, payee in rows]


def _details(
    schedule: Schedule, due: date, occurrence: ScheduleOccurrence | None, today: date
) -> OccurrenceDetails:  # fmt: skip
    day = due if occurrence is None else _day_of(occurrence)
    amount = schedule.amount_minor if occurrence is None or occurrence.amount_minor is None else occurrence.amount_minor
    comment = schedule.memo if occurrence is None or occurrence.memo is None else occurrence.memo or None
    status = "pending" if occurrence is None else occurrence.status
    is_open = status == "pending"
    return OccurrenceDetails(
        key=str(key_of(schedule.id, due)),
        schedule_id=schedule.id,
        due_date=due,
        date=day,
        amount=to_text(amount),
        comment=comment,
        state=status if status != "pending" else "waiting" if day <= today else "upcoming",
        is_changed=occurrence is not None
        and is_open
        and not (occurrence.moved_to is None and occurrence.amount_minor is None and occurrence.memo is None),
        is_soon=is_open and today < day <= today + timedelta(days=schedule.remind_days),
        problem=None if occurrence is None else occurrence.problem,
        transaction_id=None if occurrence is None else occurrence.transaction_id,
    )


def _open_dates(loaded: _Loaded, today: date, until: date) -> list[OccurrenceDetails]:
    """What waits for the user or comes until a day, and what was skipped and can still be taken back."""
    schedule, rows = loaded.schedule, loaded.occurrences
    dues = {due for due, one in rows.items() if one.status == "pending" or (one.status == "skipped" and due > today)}
    if schedule.status == "active":
        dues.update(due for due in rhythm_of(schedule).between(schedule.processed_until, until) if due not in rows)
    found = [_details(schedule, due, rows.get(due), today) for due in dues]
    if schedule.status == "paused":
        found = [one for one in found if one.state == "waiting"]
    return [one for one in found if one.date <= until]


def _next_date(loaded: _Loaded, today: date) -> date | None:
    schedule, rows = loaded.schedule, loaded.occurrences
    if schedule.status != "active":
        return None
    changed = [day for one in rows.values() if one.status == "pending" and (day := _day_of(one)) > today]
    regular = next((due for due in rhythm_of(schedule).after(today) if due not in rows), None)
    return min([*changed, *([regular] if regular else [])], default=None)


def _in_order(found: Iterable[OccurrenceDetails]) -> list[OccurrenceDetails]:
    return sorted(found, key=lambda one: (one.date, one.schedule_id, one.due_date))


def read_recurring(session: Session, today: date) -> RecurringState:
    schedules, open_dates, unseen = [], [], []
    for loaded in _load(session):
        schedule = loaded.schedule
        next_date = _next_date(loaded, today)
        found = _open_dates(loaded, today, today + timedelta(days=_AHEAD))
        open_dates += found
        unseen += [
            _details(schedule, due, one, today) for due, one in loaded.occurrences.items() if one.is_unseen
        ]  # fmt: skip
        is_over = next_date is None and not any(one.state == "waiting" for one in found)
        schedules.append(
            ScheduleDetails(
                id=schedule.id, version=schedule.version, account_id=schedule.account_id, payee_id=schedule.payee_id,
                payee=loaded.payee, reference=schedule.reference, comment=schedule.memo,
                currency_code=loaded.currency, amount=to_text(schedule.amount_minor),
                lines=[_line_details(line) for line in schedule.lines],
                start_date=schedule.start_date, unit=schedule.frequency_unit, interval=schedule.frequency_interval,
                end_date=schedule.end_date, times=schedule.max_occurrences, is_variable=schedule.is_variable,
                is_automatic=schedule.is_automatic, remind_days=schedule.remind_days,
                status="finished" if schedule.status == "active" and is_over else schedule.status,
                next_date=next_date, entered=sum(one.status == "entered" for one in loaded.occurrences.values()),
            )
        )  # fmt: skip
    return RecurringState(
        schedules=schedules,
        waiting=_in_order(one for one in open_dates if one.state == "waiting"),
        upcoming=_in_order(one for one in open_dates if one.state != "waiting"),
        unseen=_in_order(unseen),
    )


def _line_details(line: ScheduleLine) -> LineDetails:
    return LineDetails(
        category_id=line.category_id,
        account_id=line.account_id,
        amount=to_text(line.amount_minor),
        other_amount=None if line.other_amount_minor is None else to_text(line.other_amount_minor),
        comment=line.memo,
    )


def read_history(session: Session, schedule_id: int, today: date) -> list[OccurrenceDetails]:
    """Every date that is done, the latest first."""
    schedule = find(session, Schedule, schedule_id)
    done = select(ScheduleOccurrence).where(
        ScheduleOccurrence.schedule_id == schedule.id, ScheduleOccurrence.status != "pending"
    )
    found = [_details(schedule, one.due_date, one, today) for one in session.scalars(done)]
    numbers = [one.transaction_id for one in found if one.transaction_id is not None]
    entries = {
        row.id: row
        for row in session.execute(
            select(Transaction.id, Transaction.txn_date, Transaction.memo, Transaction.deleted_at, Posting.amount_minor)
            .join(Posting, (Posting.transaction_id == Transaction.id) & (Posting.line_no == 1))
            .where(Transaction.id.in_(numbers))
        )
    }
    for one in found:  # what is there now, also if the user has changed the entry afterwards
        if (entry := entries.get(one.transaction_id or 0)) is not None:
            one.date, one.comment, one.amount = entry.txn_date, entry.memo, to_text(entry.amount_minor)
            one.is_deleted = entry.deleted_at is not None
        else:
            one.is_deleted = one.state == "entered"
    return _in_order(found)[::-1]


def summarize(session: Session, today: date) -> Summary:
    found = [one for loaded in _load(session) for one in _open_dates(loaded, today, today + timedelta(days=_AHEAD))]
    unseen = select(func.count()).select_from(ScheduleOccurrence).where(ScheduleOccurrence.is_unseen)
    return Summary(
        waiting=sum(one.state == "waiting" for one in found),
        soon=sum(one.is_soon for one in found),
        unseen=session.scalar(unseen) or 0,
    )


# --- What the user plans


def _fill(session: Session, schedule: Schedule, fields: ScheduleFields) -> None:
    """The planned entry has to be possible today. What becomes impossible later is said on that date."""
    entry = to_entry(session, fields)
    if fields.end_date is not None and fields.end_date < fields.date:
        raise Problem("end_too_early", "The last date is before the first one.", field="end_date")
    schedule.account_id = fields.account_id
    schedule.payee_id = entry.payee_id
    schedule.reference = fields.reference
    schedule.memo = fields.comment
    schedule.amount_minor = to_minor(fields.amount)
    schedule.is_variable = fields.is_variable
    schedule.is_automatic = fields.is_automatic
    schedule.frequency_unit = fields.unit
    schedule.frequency_interval = fields.interval
    schedule.start_date = fields.date
    schedule.end_date = fields.end_date
    schedule.max_occurrences = fields.times
    schedule.remind_days = fields.remind_days
    schedule.lines = [
        ScheduleLine(
            line_no=number, category_id=line.category_id, account_id=line.account_id,
            amount_minor=to_minor(line.amount), memo=line.comment,
            other_amount_minor=None if line.other_amount is None else to_minor(line.other_amount),
        )
        for number, line in enumerate(fields.lines, 1)
    ]  # fmt: skip


def create_schedule(session: Session, fields: NewSchedule, today: date) -> int:
    before = fields.date - timedelta(days=1)
    schedule = Schedule(processed_until=max(before, fields.entered_until or before))
    _fill(session, schedule, fields)
    passed = rhythm_of(schedule).between(schedule.processed_until, today)
    if sum(1 for _, _ in zip(passed, range(_MOST_PASSED + 1), strict=False)) > _MOST_PASSED:
        title = f"More than {_MOST_PASSED} dates have already passed."
        raise Problem("too_many_dates", title, "Choose a later first date.", field="date")
    session.add(schedule)
    session.flush()
    process(session, today, schedule)
    return schedule.id


def change_schedule(session: Session, schedule_id: int, fields: ScheduleChange, today: date) -> None:
    """From now on. What was entered or skipped stays as it is, and no earlier date comes back."""
    schedule = find(session, Schedule, schedule_id, fields.version)
    process(session, today, schedule)
    session.execute(delete(ScheduleLine).where(ScheduleLine.schedule_id == schedule.id))
    session.expire(schedule, ["lines"])
    _fill(session, schedule, fields)
    mark_changed(schedule)
    rhythm = rhythm_of(schedule)
    for occurrence in _occurrences(session, schedule):
        # A single date that was changed belongs to the old plan, if the new one has no such date.
        is_ahead = occurrence.status != "entered" and occurrence.due_date > schedule.processed_until
        if is_ahead and not rhythm.contains(occurrence.due_date):
            session.delete(occurrence)
        elif occurrence.status == "pending" and not _has_one_amount(schedule):
            occurrence.amount_minor = None
    session.flush()


def set_status(session: Session, schedule_id: int, wanted: NewStatus, today: date) -> None:
    schedule = find(session, Schedule, schedule_id, wanted.version)
    if schedule.status == "cancelled":
        advice = "Create a new one instead."
        raise Problem("schedule_ended", "This recurring transaction was ended.", advice, status=409)
    process(session, today, schedule)  # what fell due until now still belongs to the old state
    if wanted.status == "cancelled":
        for occurrence in _occurrences(session, schedule):
            if occurrence.status == "pending":
                _resolve(occurrence, "skipped")
    schedule.status = wanted.status
    mark_changed(schedule)


def delete_schedule(session: Session, schedule_id: int, version: int) -> None:
    """The entries that came from it are ordinary entries, and stay."""
    session.delete(find(session, Schedule, schedule_id, version))


def _occurrences(session: Session, schedule: Schedule) -> list[ScheduleOccurrence]:
    return list(
        session.scalars(
            select(ScheduleOccurrence)
            .where(ScheduleOccurrence.schedule_id == schedule.id)
            .order_by(ScheduleOccurrence.due_date)
        )
    )


# --- One date


def _resolve(occurrence: ScheduleOccurrence, status: Literal["pending", "skipped"]) -> None:
    occurrence.status = status
    occurrence.problem = None
    occurrence.resolved_at = None if status == "pending" else now()


def _occurrence(session: Session, schedule: Schedule, due: date) -> ScheduleOccurrence:
    """The record of a date. It exists only since something happened to that date."""
    found = find_occurrence(session, schedule.id, due)
    if found is None:
        if due <= schedule.processed_until or not rhythm_of(schedule).contains(due):
            raise Problem("not_found", "This date no longer belongs to the recurring transaction.", status=404)
        found = ScheduleOccurrence(schedule_id=schedule.id, due_date=due, status="pending")
        session.add(found)
    elif found.status == "entered":
        raise already_entered(found)
    return found


def _has_one_amount(schedule: Schedule) -> bool:
    return len(schedule.lines) == 1 and schedule.lines[0].other_amount_minor is None


def change_occurrence(session: Session, schedule_id: int, due: date, fields: OccurrenceFields) -> None:
    schedule = find(session, Schedule, schedule_id)
    occurrence, amount = _occurrence(session, schedule, due), to_minor(fields.amount)
    if amount != schedule.amount_minor and not _has_one_amount(schedule):
        advice = "Enter it now instead. There, every amount can be changed."
        raise Problem("several_amounts", "This transaction has several amounts.", advice, status=409, field="amount")
    occurrence.moved_to = None if fields.date == due else fields.date
    occurrence.amount_minor = None if amount == schedule.amount_minor else amount
    occurrence.memo = None if fields.comment == schedule.memo else fields.comment or ""
    _resolve(occurrence, "pending")


def skip_occurrence(session: Session, schedule_id: int, due: date, *, skipped: bool) -> None:
    occurrence = _occurrence(session, find(session, Schedule, schedule_id), due)
    _resolve(occurrence, "skipped" if skipped else "pending")


def _entry_of(schedule: Schedule, occurrence: ScheduleOccurrence) -> NewEntry:
    changed = occurrence.amount_minor
    return NewEntry(
        request_id=key_of(schedule.id, occurrence.due_date),
        account_id=schedule.account_id,
        date=_day_of(occurrence),
        reference=schedule.reference,
        payee_id=schedule.payee_id,
        payee_name=None,
        comment=schedule.memo if occurrence.memo is None else occurrence.memo,
        amount=to_text(schedule.amount_minor if changed is None else changed),
        original_currency=None,
        original_amount=None,
        rate=None,
        lines=[
            LineFields(
                category_id=line.category_id, account_id=line.account_id, comment=line.memo,
                amount=to_text(line.amount_minor if changed is None else changed),
                other_amount=None if line.other_amount_minor is None else to_text(line.other_amount_minor),
            )
            for line in schedule.lines
        ],
    )  # fmt: skip


def enter_occurrence(session: Session, schedule_id: int, due: date) -> int:
    """As it is planned. If the user wants to change something, the entry is saved like any other, under its key."""
    schedule = find(session, Schedule, schedule_id)
    occurrence = _occurrence(session, schedule, due)
    session.flush()
    return create_entry(session, _entry_of(schedule, occurrence))


def acknowledge(session: Session, keys: list[str]) -> None:
    """The user has seen what was entered automatically. Only what was on the screen counts."""
    unseen = session.scalars(select(ScheduleOccurrence).where(ScheduleOccurrence.is_unseen))
    for occurrence in unseen:
        if str(key_of(occurrence.schedule_id, occurrence.due_date)) in keys:
            occurrence.is_unseen = False


# --- What the application does by itself


def process(session: Session, today: date, only: Schedule | None = None) -> int:
    """Everything that fell due up to today, also while the computer was off. Returns how much was entered.

    It can be repeated at any time. Each date has one record at most, so nothing happens to it twice.
    """
    schedules = [only] if only else session.scalars(select(Schedule).where(Schedule.status != "cancelled")).all()
    return sum(_process(session, schedule, today) for schedule in schedules if schedule.status != "cancelled")


def _process(session: Session, schedule: Schedule, today: date) -> int:
    known = {one.due_date: one for one in _occurrences(session, schedule)}
    is_paused = schedule.status == "paused"
    for due in rhythm_of(schedule).between(schedule.processed_until, today):
        if due not in known:
            known[due] = ScheduleOccurrence(schedule_id=schedule.id, due_date=due, status="pending")
            session.add(known[due])
            if is_paused:
                _resolve(known[due], "skipped")
    waiting = [one for one in known.values() if one.status == "pending" and _day_of(one) <= today]
    if is_paused:  # what already waited before the pause still does
        for one in waiting:
            if _day_of(one) > schedule.processed_until:
                _resolve(one, "skipped")
    schedule.processed_until = max(schedule.processed_until, today)
    session.flush()
    if is_paused or not schedule.is_automatic:
        return 0
    return sum(_enter(session, schedule, one) for one in sorted(waiting, key=_day_of))


def _enter(session: Session, schedule: Schedule, occurrence: ScheduleOccurrence) -> bool:
    """If it is not possible, for example because the category is no longer active, the user has to decide."""
    try:
        with session.begin_nested():
            create_entry(session, _entry_of(schedule, occurrence))
            occurrence.is_unseen = True
    except Problem as problem:
        log.warning("a recurring transaction was not entered: %s", problem.code)
        occurrence.problem = problem.title
        return False
    return True
