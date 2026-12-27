"""The addresses for preferences, and for checking the data on request."""

import sqlite3
from dataclasses import asdict
from typing import Literal, cast

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pfm import ledger, updates
from pfm.accounts.accounts import UsualMethod
from pfm.api.context import InContext
from pfm.backup.safety import make_safety_copy
from pfm.clock import now
from pfm.db.checks import integrity_problems
from pfm.db.models import Currency
from pfm.errors import Problem
from pfm.fields import Fields, MoneyText, to_minor
from pfm.preferences import read_preferences, save_preferences
from pfm.version import VERSION

router = APIRouter()


class PreferenceDetails(BaseModel):
    base_currency: str
    show_archived: bool
    cost_method: UsualMethod  # of sales, for accounts without a method of their own
    old_price_days: int
    old_valuation_months: int
    reference_lines: bool
    upper_reference: str  # an amount for a month, or an empty text for the average
    lower_reference: str
    stop_after_minutes: int  # without anybody using the application. 0 is never


class PreferenceChange(Fields):
    """Only what the user changes. The base currency has an address of its own."""

    show_archived: bool | None = None
    cost_method: UsualMethod | None = None
    old_price_days: int | None = Field(None, ge=1, le=3650)
    old_valuation_months: int | None = Field(None, ge=1, le=120)
    reference_lines: bool | None = None
    upper_reference: Literal[""] | MoneyText | None = None
    lower_reference: Literal[""] | MoneyText | None = None
    stop_after_minutes: Literal[0, 10, 20, 30, 60] | None = None


class NewBaseCurrency(Fields):
    currency: str


class CheckResult(BaseModel):
    problems: list[str]
    checked_at: str


@router.get("/settings")
def preferences(context: InContext) -> PreferenceDetails:
    with context.database.read() as session:
        return PreferenceDetails.model_validate(asdict(read_preferences(session)))


@router.put("/settings", status_code=204)
def change_preferences(change: PreferenceChange, context: InContext) -> None:
    with context.database.write() as session:
        save_preferences(session, **change.model_dump(exclude_none=True))
        now_saved = read_preferences(session)
        upper, lower = now_saved.upper_reference, now_saved.lower_reference
        if upper and lower and to_minor(upper) <= to_minor(lower):
            title = "The upper line has to be above the lower one."
            raise Problem("wrong_order", title, field="upper_reference")


def _available(session: Session, code: str) -> str:
    currency = session.get(Currency, code)
    if currency is None or not currency.is_active:
        raise Problem("currency_unavailable", "Choose another currency.", status=409, field="currency")
    return code


@router.get("/settings/base-currency/preview")
def preview_base_currency(currency: str, context: InContext) -> ledger.Revaluation:
    """What a change would mean, and which rates are missing for it. Changes nothing."""
    with context.database.read() as session:
        return ledger.revalue(session, _available(session, currency), only_missing=False, save=False)


@router.put("/settings/base-currency")
def change_base_currency(wanted: NewBaseCurrency, context: InContext) -> ledger.Revaluation:
    """Calculate the value of every entry again, after a safety copy. Amounts and recorded rates never change."""
    with context.database.read() as session:
        base = _available(session, wanted.currency)
    make_safety_copy(context.settings.database, context.settings.safety, "currency")
    with context.database.write() as session:
        save_preferences(session, base_currency=base)
        return ledger.revalue(session, base, only_missing=False, save=True)


@router.post("/check")
def check_data(context: InContext) -> CheckResult:
    """Look for damage, broken links and violated accounting rules. Changes nothing."""
    with context.database.read() as session:
        connection = cast(sqlite3.Connection, session.connection().connection.driver_connection)
        problems = integrity_problems(connection) + ledger.accounting_problems(connection)
    return CheckResult(problems=problems, checked_at=now())


@router.post("/updates/check")
def check_for_updates(context: InContext) -> updates.UpdateCheck:
    """Ask GitHub for the newest version. Nothing about the user or the data is sent."""
    return updates.check(context.settings.repository, VERSION)
