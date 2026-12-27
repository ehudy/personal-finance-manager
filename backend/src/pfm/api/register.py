"""The addresses for registers, transactions, drafts and the recycle bin."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.fields import Fields, RecordId
from pfm.register import columns, drafts, entries, memory, rows

router = APIRouter()


class Moved(BaseModel):
    moved: bool


class Restoring(Fields):
    version: int
    confirmed: str | None = None


@router.get("/accounts/{account_id}/register")
def read_register(account_id: RecordId, page: Annotated[rows.Page, Query()], context: InContext) -> rows.Rows:
    """The visible part of a register. Its balances always count every entry of the account."""
    with context.database.read() as session:
        return rows.read_rows(session, rows.register_of(session, account_id), page)


@router.get("/accounts/{account_id}/columns")
def read_columns(account_id: RecordId, context: InContext) -> columns.Columns | None:
    with context.database.read() as session:
        return columns.read_columns(session, account_id)


@router.put("/accounts/{account_id}/columns", status_code=204)
def save_columns(account_id: RecordId, layout: columns.Columns, context: InContext) -> None:
    with context.database.write() as session:
        columns.save_columns(session, account_id, layout)


@router.delete("/accounts/{account_id}/columns", status_code=204)
def reset_columns(account_id: RecordId, context: InContext) -> None:
    with context.database.write() as session:
        columns.reset_columns(session, account_id)


@router.get("/accounts/{account_id}/remembered")
def remember(account_id: RecordId, payee_id: RecordId, context: InContext) -> memory.Remembered:
    with context.database.read() as session:
        return memory.remember(session, account_id, payee_id)


@router.get("/transactions")
def list_transactions(page: Annotated[rows.Page, Query()], context: InContext) -> rows.Rows:
    """The entries of all accounts. A transfer is one of them, and not two."""
    with context.database.read() as session:
        return rows.read_rows(session, rows.EVERYTHING, page)


@router.post("/transactions", status_code=201)
def create_transaction(fields: entries.NewEntry, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=entries.create_entry(session, fields))


@router.put("/transactions/{transaction_id}", status_code=204)
def change_transaction(transaction_id: RecordId, change: entries.EntryChange, context: InContext) -> None:
    with context.database.write() as session:
        entries.change_entry(session, transaction_id, change)


@router.post("/transactions/{transaction_id}/move")
def move_transaction(transaction_id: RecordId, move: entries.Move, context: InContext) -> Moved:
    with context.database.write() as session:
        return Moved(moved=entries.move_entry(session, transaction_id, move))


@router.delete("/transactions/{transaction_id}", status_code=204)
def delete_transaction(
    transaction_id: RecordId, version: int, context: InContext, confirmed: str | None = None
) -> None:  # fmt: skip
    """Into the recycle bin."""
    with context.database.write() as session:
        entries.delete_entry(session, transaction_id, version, confirmed)


@router.get("/recycle-bin")
def list_recycle_bin(page: Annotated[rows.Page, Query()], context: InContext) -> rows.Rows:
    with context.database.read() as session:
        return rows.read_rows(session, rows.RECYCLE_BIN, page)


@router.post("/recycle-bin/{transaction_id}/restore", status_code=204)
def restore_transaction(transaction_id: RecordId, seen: Restoring, context: InContext) -> None:
    with context.database.write() as session:
        entries.restore_entry(session, transaction_id, seen.version, seen.confirmed)


@router.delete("/recycle-bin/{transaction_id}", status_code=204)
def erase_transaction(transaction_id: RecordId, version: int, context: InContext) -> None:
    """For good."""
    with context.database.write() as session:
        entries.erase_entry(session, transaction_id, version)


@router.delete("/recycle-bin", status_code=204)
def empty_recycle_bin(seen: str, context: InContext) -> None:
    with context.database.write() as session:
        entries.empty_recycle_bin(session, seen)


@router.get("/drafts")
def list_drafts(context: InContext) -> list[drafts.DraftDetails]:
    with context.database.read() as session:
        return drafts.list_drafts(session)


@router.put("/drafts/{draft_id}", status_code=204)
def keep_draft(draft_id: uuid.UUID, draft: drafts.DraftFields, context: InContext) -> None:
    with context.database.write() as session:
        drafts.keep_draft(session, draft_id, draft)


@router.delete("/drafts/{draft_id}", status_code=204)
def drop_draft(draft_id: uuid.UUID, context: InContext) -> None:
    with context.database.write() as session:
        drafts.drop_draft(session, draft_id)
