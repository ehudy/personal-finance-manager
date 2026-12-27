"""All addresses of the API. Here are the session, the status, and the launcher's own requests."""

from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from pfm.api import (
    backups,
    budgets,
    household,
    imports,
    investments,
    quicken,
    rates,
    reconciliation,
    recurring,
    register,
    reports,
    settings,
)
from pfm.api.context import InContext
from pfm.backup.safety import list_safety_copies
from pfm.backup.service import Reminder
from pfm.budgets.budgets import count_alerts
from pfm.clock import standard
from pfm.db.connection import Database
from pfm.db.models import DatabaseInfo
from pfm.errors import Problem
from pfm.recurring.schedules import Summary, summarize
from pfm.system import describe_system
from pfm.version import APP_NAME, VERSION


class ProblemAnswer(BaseModel):
    code: str
    title: str
    advice: str
    details: list[str]
    field: str | None
    confirmation: str | None  # sent back by the interface if the user agrees


router = APIRouter(
    prefix="/api", responses={"default": {"model": ProblemAnswer, "description": "A problem, explained to the user"}}
)


class OneTimeKey(BaseModel):
    key: str = Field(min_length=20, max_length=100)


class SessionKey(BaseModel):
    session: str


class DatabaseStatus(BaseModel):
    revision: str
    sqlite_version: str
    created_at: str
    size_bytes: int


class SafetyCopyStatus(BaseModel):
    created_at: str
    reason: str


class Status(BaseModel):
    application: str
    version: str
    environment: Literal["production", "development", "test", "demo"]
    system: str
    started_at: str
    data_folder: str
    database: DatabaseStatus
    last_safety_copy: SafetyCopyStatus | None
    backup: Reminder
    recurring: Summary
    budget_alerts: int  # budgets of this period that are used up, or nearly


class Health(BaseModel):
    version: str
    revision: str
    environment: str


class Stopping(BaseModel):
    stopping: bool


class Remaining(BaseModel):
    seconds_left: int | None  # until the application stops because nobody uses it. None if it never does


def _database_status(database: Database) -> DatabaseStatus:
    """Read from the database now. Its complete check runs at every start, because it takes longer."""
    with database.read() as session:
        info = session.scalars(select(DatabaseInfo)).one()
        return DatabaseStatus(
            revision=str(session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()),
            sqlite_version=str(session.execute(text("SELECT sqlite_version()")).scalar_one()),
            created_at=info.created_at,
            size_bytes=database.path.stat().st_size,
        )


@router.post("/session")
def exchange_key(body: OneTimeKey, context: InContext) -> SessionKey:
    """Exchange the one-time key from the launcher for a session key."""
    session = context.keys.exchange(body.key)
    if session is None:
        raise Problem(
            "key_expired",
            "This link was already used or is too old.",
            "Open the application from its shortcut.",
            status=401,
        )
    return SessionKey(session=session)


@router.get("/status")
def status(context: InContext) -> Status:
    """Version, environment and state of the database."""
    copies = list_safety_copies(context.settings.safety)
    newest = copies[0] if copies else None
    with context.database.read() as session:
        reminder = context.backups.reminder(session)
        today = date.today()  # noqa: DTZ011 - the day of this computer
        coming, alerts = summarize(session, today), count_alerts(session, today)
    return Status(
        application=APP_NAME,
        version=VERSION,
        environment=context.settings.environment.value,
        system=describe_system(),
        started_at=context.started_at,
        data_folder=str(context.settings.data),
        database=_database_status(context.database),
        last_safety_copy=SafetyCopyStatus(created_at=standard(newest.created_at), reason=newest.reason)
        if newest
        else None,
        backup=reminder,
        recurring=coming,
        budget_alerts=alerts,
    )


@router.get("/launcher/health", include_in_schema=False)
def health(context: InContext) -> Health:
    """Really asks the database, so that a running but broken server is not called healthy."""
    revision = _database_status(context.database).revision
    return Health(version=VERSION, revision=revision, environment=context.settings.environment.value)


@router.post("/launcher/key", include_in_schema=False)
def new_key(context: InContext) -> OneTimeKey:
    return OneTimeKey(key=context.keys.new_one_time_key())


@router.post("/launcher/stop", include_in_schema=False)
def stop(context: InContext) -> Stopping:
    context.stop()
    return Stopping(stopping=True)


@router.post("/stop")
def stop_from_page(context: InContext) -> Stopping:
    """For the button on the page Settings. The answer still arrives, then the server ends as usual."""
    context.stop()
    return Stopping(stopping=True)


@router.get("/activity")
def time_left(context: InContext) -> Remaining:
    """Pages ask this by themselves, so it does not count as use."""
    return Remaining(seconds_left=context.when_unused.seconds_left())


@router.post("/activity")
def still_here(context: InContext) -> Remaining:
    """Somebody uses the keyboard or the mouse in one of the pages. The gate has already noted it."""
    return Remaining(seconds_left=context.when_unused.seconds_left())


router.include_router(household.router)
router.include_router(register.router)
router.include_router(investments.router)
router.include_router(reconciliation.router)
router.include_router(recurring.router)
router.include_router(budgets.router)
router.include_router(reports.router)
router.include_router(imports.router)
router.include_router(quicken.router)
router.include_router(rates.router)
router.include_router(settings.router)
router.include_router(backups.router)
