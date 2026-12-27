"""Payees, and the other names under which they are known."""

from collections import defaultdict
from datetime import date

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from pfm.db.models import Payee, PayeeAlias, Schedule, Transaction
from pfm.editing import find, in_use, mark_changed
from pfm.errors import Problem
from pfm.fields import Fields, Name, RecordId
from pfm.ledger import describe_transactions, move_payee
from pfm.names import LONGEST, comparable, quoted
from pfm.recurring.occurrences import describe_schedules


class PayeeFields(Fields):
    name: Name
    is_active: bool


class PayeeChange(PayeeFields):
    version: int


class AliasDetails(BaseModel):
    id: int
    name: str


class PayeeDetails(BaseModel):
    id: int
    version: int
    name: str
    is_active: bool
    last_used: date | None
    aliases: list[AliasDetails]


class MergeFields(Fields):
    version: int
    into_id: RecordId
    into_version: int


def list_payees(session: Session) -> list[PayeeDetails]:
    aliases = defaultdict(list)
    for alias in session.scalars(select(PayeeAlias).order_by(PayeeAlias.id)):
        aliases[alias.payee_id].append(AliasDetails(id=alias.id, name=alias.alias))
    last = select(Transaction.payee_id, func.max(Transaction.txn_date)).group_by(Transaction.payee_id)
    last_used = dict(session.execute(last).all())
    return [
        PayeeDetails(
            id=payee.id, version=payee.version, name=payee.name, is_active=payee.is_active,
            last_used=last_used.get(payee.id), aliases=aliases[payee.id],
        )
        for payee in session.scalars(select(Payee).order_by(Payee.id))
    ]  # fmt: skip


def find_payee(session: Session, name: str) -> Payee | None:
    """The payee that the user means, also if the name is written a little differently or was merged into another."""
    wanted = comparable(name)
    payee = session.scalar(select(Payee).where(Payee.normalized_name == wanted))
    return payee or session.scalar(
        select(Payee).join(PayeeAlias, PayeeAlias.payee_id == Payee.id).where(PayeeAlias.normalized_alias == wanted)
    )


def _require_free_name(session: Session, name: str, own: Payee | None = None) -> None:
    existing = find_payee(session, name)
    if existing is None or existing is own:
        return
    title = f"The payee {quoted(existing.name)} already exists."
    if existing.normalized_name != comparable(name):
        title = f"{quoted(name)} is another name of the payee {quoted(existing.name)}."
    advice = "" if existing.is_active else "It is inactive. You can activate it again."
    raise Problem("payee_exists", title, advice, status=409, field="name")


def create_payee(session: Session, fields: PayeeFields) -> int:
    _require_free_name(session, fields.name)
    payee = Payee(name=fields.name, normalized_name=comparable(fields.name), is_active=fields.is_active)
    session.add(payee)
    session.flush()
    return payee.id


def payee_named(session: Session, name: str) -> int:
    """The payee that is known under this name. If there is none, it is created."""
    known = find_payee(session, name)
    return known.id if known else create_payee(session, PayeeFields(name=name, is_active=True))


def change_payee(session: Session, payee_id: int, change: PayeeChange) -> None:
    payee = find(session, Payee, payee_id, change.version)
    _require_free_name(session, change.name, payee)
    payee.name = change.name
    payee.normalized_name = comparable(change.name)
    payee.is_active = change.is_active
    # A name is never both: if one of its other names becomes the main name, it is no longer another name.
    for alias in session.scalars(select(PayeeAlias).where(PayeeAlias.normalized_alias == payee.normalized_name)):
        session.delete(alias)
    mark_changed(payee)


def delete_payee(session: Session, payee_id: int, version: int) -> None:
    payee = find(session, Payee, payee_id, version)
    uses = describe_transactions(session, Transaction.payee_id == payee.id)
    if uses := uses + describe_schedules(session, payee_id=payee.id):
        title = f"{quoted(payee.name)} cannot be deleted, because it is in use."
        raise in_use(title, uses, "You can deactivate it, or merge it into another payee.")
    session.delete(payee)


def merge_payees(session: Session, payee_id: int, merge: MergeFields) -> int:
    """Everything of the payee goes to the other one, and its name leads there from now on.

    Returns the number of transactions that moved.
    """
    payee = find(session, Payee, payee_id, merge.version)
    target = find(session, Payee, merge.into_id, merge.into_version)
    if payee is target:
        raise Problem("same_payee", "Choose another payee.", field="into_id")
    moved = move_payee(session, payee.id, target.id)
    session.execute(update(Schedule).where(Schedule.payee_id == payee.id).values(payee_id=target.id))
    session.execute(update(PayeeAlias).where(PayeeAlias.payee_id == payee.id).values(payee_id=target.id))
    alias = PayeeAlias(payee_id=target.id, alias=payee.name, normalized_alias=payee.normalized_name)
    session.delete(payee)
    session.flush()
    session.add(alias)
    mark_changed(target)
    return moved


def know_as(session: Session, payee_id: int, name: str) -> None:
    """From now on, this other name leads to the payee. A name that is already known stays as it is."""
    if name and len(name) <= LONGEST and find_payee(session, name) is None:
        session.add(PayeeAlias(payee_id=payee_id, alias=name, normalized_alias=comparable(name)))
        session.flush()


def delete_alias(session: Session, alias_id: int) -> None:
    alias = session.get(PayeeAlias, alias_id)
    if alias is not None:
        session.delete(alias)
