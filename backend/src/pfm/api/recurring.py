"""The addresses for recurring transactions."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.db.models import Unit
from pfm.fields import CalendarDate, Fields, RecordId
from pfm.recurring import schedules
from pfm.recurring.rhythm import Rhythm

router = APIRouter()


class RhythmFields(Fields):
    start_date: CalendarDate
    unit: Unit
    interval: int = Field(ge=1, le=1000)
    end_date: CalendarDate | None = None
    times: int | None = Field(default=None, ge=1, le=10_000)
    after: CalendarDate | None = None  # earlier dates and this one are already entered


class Skipping(Fields):
    skipped: bool


class Seen(Fields):
    keys: list[str] = Field(max_length=10_000)


def _today() -> date:
    return date.today()  # noqa: DTZ011 - the day of this computer


@router.get("/schedules")
def read_recurring(context: InContext) -> schedules.RecurringState:
    """Every recurring transaction, what waits for the user, and what comes in the next weeks."""
    with context.database.read() as session:
        return schedules.read_recurring(session, _today())


@router.get("/schedules/dates")
def preview_dates(fields: Annotated[RhythmFields, Query()]) -> schedules.Dates:
    rhythm = Rhythm(fields.start_date, fields.unit, fields.interval, fields.end_date, fields.times)
    return schedules.preview_dates(rhythm, fields.after, _today())


@router.post("/schedules", status_code=201)
def create_schedule(fields: schedules.NewSchedule, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=schedules.create_schedule(session, fields, _today()))


@router.post("/schedules/seen", status_code=204)
def acknowledge(seen: Seen, context: InContext) -> None:
    """The user knows what was entered automatically."""
    with context.database.write() as session:
        schedules.acknowledge(session, seen.keys)


@router.put("/schedules/{schedule_id}", status_code=204)
def change_schedule(schedule_id: RecordId, fields: schedules.ScheduleChange, context: InContext) -> None:
    with context.database.write() as session:
        schedules.change_schedule(session, schedule_id, fields, _today())


@router.put("/schedules/{schedule_id}/status", status_code=204)
def set_schedule_status(schedule_id: RecordId, wanted: schedules.NewStatus, context: InContext) -> None:
    """Pause, continue or end it."""
    with context.database.write() as session:
        schedules.set_status(session, schedule_id, wanted, _today())


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: RecordId, version: int, context: InContext) -> None:
    """Its entries stay."""
    with context.database.write() as session:
        schedules.delete_schedule(session, schedule_id, version)


@router.get("/schedules/{schedule_id}/history")
def read_history(schedule_id: RecordId, context: InContext) -> list[schedules.OccurrenceDetails]:
    with context.database.read() as session:
        return schedules.read_history(session, schedule_id, _today())


@router.put("/schedules/{schedule_id}/dates/{due}", status_code=204)
def change_occurrence(
    schedule_id: RecordId, due: CalendarDate, fields: schedules.OccurrenceFields, context: InContext
) -> None:  # fmt: skip
    """Only this one date."""
    with context.database.write() as session:
        schedules.change_occurrence(session, schedule_id, due, fields)


@router.put("/schedules/{schedule_id}/dates/{due}/skipped", status_code=204)
def skip_occurrence(schedule_id: RecordId, due: CalendarDate, wanted: Skipping, context: InContext) -> None:
    with context.database.write() as session:
        schedules.skip_occurrence(session, schedule_id, due, skipped=wanted.skipped)


@router.post("/schedules/{schedule_id}/dates/{due}/entry", status_code=201)
def enter_occurrence(schedule_id: RecordId, due: CalendarDate, context: InContext) -> Saved:
    """As planned, without any change."""
    with context.database.write() as session:
        return Saved(id=schedules.enter_occurrence(session, schedule_id, due))
