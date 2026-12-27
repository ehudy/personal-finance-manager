"""Preferences of the user. They are in the database, so every backup contains them."""

import json
from dataclasses import dataclass, fields

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.db.models import AppSetting


@dataclass(frozen=True)
class Preferences:
    """The names are the keys in the database. A preference that was never changed is not stored."""

    base_currency: str = "ILS"
    show_archived: bool = False
    cost_method: str = "fifo"  # for accounts without a method of their own
    old_price_days: int = 30  # an older price is marked
    old_valuation_months: int = 6  # the value of an asset is an estimate if it was stated longer ago
    reference_lines: bool = True  # across the chart of income and expenses
    upper_reference: str = ""  # an amount for a month, in the base currency. Empty for the average income
    lower_reference: str = ""  # the same, or empty for the average expenses
    stop_after_minutes: int = 20  # without anybody using the application. 0 is never


def read_preferences(session: Session) -> Preferences:
    known = {field.name for field in fields(Preferences)}
    stored = session.scalars(select(AppSetting).where(AppSetting.key.in_(known)))
    return Preferences(**{setting.key: json.loads(setting.value_json) for setting in stored})


def save_preferences(session: Session, **changes: str | bool | int) -> None:
    for key, value in changes.items():
        if key not in {field.name for field in fields(Preferences)}:
            raise ValueError(f"unknown preference {key}")
        session.merge(AppSetting(key=key, value_json=json.dumps(value), updated_at=now()))
