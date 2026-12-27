"""Account types and subtypes. Some types are predefined, the user can add others."""

from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, not_, select
from sqlalchemy.orm import Session

from pfm.db.models import Account, AccountClass, AccountSubtype, AccountType, Behavior
from pfm.editing import find, in_use, mark_changed, require_free_name
from pfm.errors import Problem
from pfm.fields import Fields, Name
from pfm.names import quoted

_IF_HIDDEN = "It is hidden from new accounts. You can offer it again."


class SubtypeFields(Fields):
    name: Name
    is_active: bool


class SubtypeChange(SubtypeFields):
    version: int


class SubtypeDetails(BaseModel):
    id: int
    version: int
    name: str
    is_active: bool
    in_use: bool


class TypeFields(Fields):
    """`valued` accounts, such as a pension fund, get their value from a statement that the user types in."""

    name: Name
    ledger_class: AccountClass
    behavior: Behavior
    is_active: bool


class TypeChange(TypeFields):
    version: int


class AccountTypeDetails(BaseModel):
    id: int
    version: int
    name: str
    ledger_class: AccountClass
    behavior: Behavior
    is_active: bool
    is_system: bool
    in_use: bool
    subtypes: list[SubtypeDetails]


def list_account_types(session: Session) -> list[AccountTypeDetails]:
    used_types = set(session.scalars(select(Account.account_type_id).distinct()))
    used_subtypes = set(session.scalars(select(Account.account_subtype_id).distinct()))
    subtypes = session.scalars(select(AccountSubtype).order_by(AccountSubtype.id)).all()
    return [
        AccountTypeDetails(
            id=type_.id, version=type_.version, name=type_.name,
            ledger_class=type_.ledger_class, behavior=type_.behavior,
            is_active=type_.is_active, is_system=type_.is_system, in_use=type_.id in used_types,
            subtypes=[
                SubtypeDetails(
                    id=subtype.id, version=subtype.version, name=subtype.name,
                    is_active=subtype.is_active, in_use=subtype.id in used_subtypes,
                )
                for subtype in subtypes if subtype.account_type_id == type_.id
            ],
        )
        for type_ in session.scalars(select(AccountType).order_by(AccountType.sort_order, AccountType.id))
    ]  # fmt: skip


def _accounts_with(session: Session, condition: ColumnElement[bool]) -> list[str]:
    return [f"The account {quoted(name)}" for name in session.scalars(select(Account.name).where(condition))]


def _check_type(session: Session, fields: TypeFields, own: AccountType | None = None) -> None:
    others = select(AccountType.name, not_(AccountType.is_active)).where(AccountType.id != (own.id if own else 0))
    require_free_name(session, fields.name, "an account type", others, _IF_HIDDEN)
    if fields.behavior == "investment" and fields.ledger_class == "liability":
        raise Problem("debt_with_investments", "A debt cannot contain investments.", field="behavior")


def create_account_type(session: Session, fields: TypeFields) -> int:
    _check_type(session, fields)
    last = session.scalar(select(func.max(AccountType.sort_order))) or 0
    type_ = AccountType(**fields.model_dump(), sort_order=last + 1)
    session.add(type_)
    session.flush()
    return type_.id


def change_account_type(session: Session, type_id: int, change: TypeChange) -> None:
    type_ = find(session, AccountType, type_id, change.version)
    meaning_changes = (change.ledger_class, change.behavior) != (type_.ledger_class, type_.behavior)
    if type_.is_system and (meaning_changes or change.name != type_.name):
        raise Problem("predefined_type", "A predefined account type can only be hidden.", status=409)
    _check_type(session, change, type_)
    if meaning_changes and (uses := _accounts_with(session, Account.account_type_id == type_.id)):
        raise in_use("The kind of this type can no longer be changed.", uses, "Create another type instead.")
    type_.name = change.name
    type_.ledger_class = change.ledger_class
    type_.behavior = change.behavior
    type_.is_active = change.is_active
    mark_changed(type_)


def delete_account_type(session: Session, type_id: int, version: int) -> None:
    """Its subtypes go with it. They cannot be in use if the type is not."""
    type_ = find(session, AccountType, type_id, version)
    if type_.is_system:
        raise Problem("predefined_type", "A predefined account type can only be hidden.", status=409)
    if uses := _accounts_with(session, Account.account_type_id == type_.id):
        raise in_use(f"{quoted(type_.name)} cannot be deleted, because it is in use.", uses, "You can hide it instead.")
    for subtype in session.scalars(select(AccountSubtype).where(AccountSubtype.account_type_id == type_.id)):
        session.delete(subtype)
    session.flush()
    session.delete(type_)


def _check_subtype(session: Session, fields: SubtypeFields, type_id: int, own_id: int = 0) -> None:
    others = select(AccountSubtype.name, not_(AccountSubtype.is_active)).where(
        AccountSubtype.account_type_id == type_id, AccountSubtype.id != own_id
    )
    require_free_name(session, fields.name, "a subtype", others, _IF_HIDDEN)


def create_subtype(session: Session, type_id: int, fields: SubtypeFields) -> int:
    type_ = find(session, AccountType, type_id)
    _check_subtype(session, fields, type_.id)
    subtype = AccountSubtype(account_type_id=type_.id, name=fields.name, is_active=fields.is_active)
    session.add(subtype)
    session.flush()
    return subtype.id


def change_subtype(session: Session, subtype_id: int, change: SubtypeChange) -> None:
    subtype = find(session, AccountSubtype, subtype_id, change.version)
    _check_subtype(session, change, subtype.account_type_id, subtype.id)
    subtype.name = change.name
    subtype.is_active = change.is_active
    mark_changed(subtype)


def delete_subtype(session: Session, subtype_id: int, version: int) -> None:
    subtype = find(session, AccountSubtype, subtype_id, version)
    if uses := _accounts_with(session, Account.account_subtype_id == subtype.id):
        title = f"{quoted(subtype.name)} cannot be deleted, because it is in use."
        raise in_use(title, uses, "You can hide it instead.")
    session.delete(subtype)
