"""Entries that were typed but not saved. They are kept while the user types, and offered again later.

Saving an entry removes its draft in the same step, so nothing can be both.
"""

import json
import logging
import uuid
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pfm.db.models import Account, Draft, Transaction
from pfm.editing import find
from pfm.fields import Fields, RecordId

log = logging.getLogger("pfm.register")


Typed = Annotated[str, Field(max_length=100_000)]  # also something long that was pasted by mistake


class DraftLine(Fields):
    """What was typed, and what was chosen for it."""

    text: Typed
    category_id: RecordId | None
    account_id: RecordId | None
    comment: Typed
    amount: Typed
    other_amount: Typed = ""  # missing in drafts of version 0.3.0


class DraftContent(Fields):
    """The text of every field exactly as it was typed, so it can be wrong or incomplete."""

    date: Typed
    reference: Typed
    payee: Typed
    comment: Typed
    outgoing: Typed
    incoming: Typed
    original_currency: Typed = ""
    original_amount: Typed = ""
    rate: Typed = ""
    lines: list[DraftLine] = Field(max_length=500)


class DraftFields(Fields):
    account_id: RecordId
    transaction_id: RecordId | None  # the entry that is being changed, or None for a new one
    version: int | None  # the state of that entry when the change began
    content: DraftContent


class DraftDetails(BaseModel):
    id: str
    account_id: int
    transaction_id: int | None
    version: int | None
    content: DraftContent
    updated_at: str


def list_drafts(session: Session) -> list[DraftDetails]:
    """The latest first. One that cannot be read is left out, because it must not make the register unusable."""
    drafts = []
    for draft in session.scalars(select(Draft).order_by(Draft.updated_at.desc(), Draft.id)):
        try:
            stored = json.loads(draft.content_json)
            drafts.append(
                DraftDetails(
                    id=draft.id, account_id=draft.account_id, transaction_id=draft.transaction_id,
                    version=stored["version"], content=DraftContent(**stored["content"]), updated_at=draft.updated_at,
                )
            )  # fmt: skip
        except KeyError, TypeError, ValidationError:
            log.warning("a draft could not be read")
    return drafts


def keep_draft(session: Session, draft_id: uuid.UUID, fields: DraftFields) -> None:
    number = str(draft_id)
    if session.scalar(select(Transaction.id).where(Transaction.request_id == number)):
        return  # it was saved in the meantime
    find(session, Account, fields.account_id)
    if fields.transaction_id is not None:
        find(session, Transaction, fields.transaction_id)
    draft = session.get(Draft, number) or Draft(id=number)
    draft.account_id = fields.account_id
    draft.transaction_id = fields.transaction_id
    draft.content_json = json.dumps(fields.model_dump(include={"version", "content"}), ensure_ascii=False)
    session.add(draft)


def drop_draft(session: Session, draft_id: uuid.UUID) -> None:
    session.execute(delete(Draft).where(Draft.id == str(draft_id)))
