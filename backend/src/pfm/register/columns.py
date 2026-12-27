"""How the user has arranged the columns of a register. Each account has its own arrangement."""

from typing import Annotated, Literal

from pydantic import Field, ValidationError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from pfm.db.models import Account, RegisterPreference
from pfm.editing import find
from pfm.fields import Fields

ColumnName = Literal[
    "date", "reference", "payee", "category", "transfer_account", "comment", "outgoing", "incoming", "currency",
    "exchange_rate", "clear_status", "balance", "action", "quantity", "price", "commission",
]  # fmt: skip


class Columns(Fields):
    order: list[ColumnName] = Field(max_length=50)
    hidden: list[ColumnName] = Field(max_length=50)
    widths: dict[ColumnName, Annotated[int, Field(ge=20, le=2000)]]


def read_columns(session: Session, account_id: int) -> Columns | None:
    """None if the user has never changed them."""
    stored = session.get(RegisterPreference, account_id)
    try:
        return Columns.model_validate_json(stored.layout_json) if stored else None
    except ValidationError:  # from another version of the application
        return None


def save_columns(session: Session, account_id: int, columns: Columns) -> None:
    find(session, Account, account_id)
    stored = session.get(RegisterPreference, account_id) or RegisterPreference(account_id=account_id)
    stored.layout_json = columns.model_dump_json()
    session.add(stored)


def reset_columns(session: Session, account_id: int) -> None:
    session.execute(delete(RegisterPreference).where(RegisterPreference.account_id == account_id))
