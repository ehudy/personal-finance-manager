"""Income and expense categories, in exactly two levels."""

from pydantic import BaseModel
from sqlalchemy import not_, select
from sqlalchemy.orm import Session

from pfm.budgets.uses import describe_budgets
from pfm.db.models import Category, CategoryKind
from pfm.editing import find, in_use, mark_changed, require_free_name
from pfm.errors import Problem
from pfm.fields import Fields, Name, RecordId
from pfm.ledger import close_ledger_account, describe_transactions, open_ledger_account, touches
from pfm.names import quoted
from pfm.recurring.occurrences import describe_schedules


class CategoryFields(Fields):
    """A subcategory has a `parent_id`."""

    name: Name
    kind: CategoryKind
    parent_id: RecordId | None
    is_active: bool


class CategoryChange(CategoryFields):
    version: int


class CategoryDetails(BaseModel):
    id: int
    version: int
    name: str
    kind: CategoryKind
    parent_id: int | None
    is_active: bool


def list_categories(session: Session) -> list[CategoryDetails]:
    return [
        CategoryDetails(
            id=category.id,
            version=category.version,
            name=category.name,
            kind=category.kind,
            parent_id=category.parent_id,
            is_active=category.is_active,
        )
        for category in session.scalars(select(Category).order_by(Category.id))
    ]


def _check(session: Session, fields: CategoryFields, own_id: int = 0) -> None:
    if ":" in fields.name:
        advice = 'It separates a category from its subcategory, as in "Food: Groceries".'
        raise Problem("colon_in_name", "The name cannot contain a colon.", advice, field="name")
    if fields.parent_id is not None:
        parent = session.get(Category, fields.parent_id)
        if parent is None or parent.id == own_id:
            raise Problem("parent_unavailable", "Choose another main category.", status=409, field="parent_id")
        if parent.level != 1:
            title = f"{quoted(parent.name)} is a subcategory, so it cannot have subcategories."
            raise Problem("third_level", title, "There are exactly two levels.", status=409, field="parent_id")
        if parent.kind != fields.kind:
            title = f"{quoted(parent.name)} is an {parent.kind} category, so its subcategories are too."
            raise Problem("different_kind", title, status=409, field="kind")
    siblings = select(Category.name, not_(Category.is_active)).where(
        Category.id != own_id, Category.kind == fields.kind, Category.parent_id.is_not_distinct_from(fields.parent_id)
    )
    what = "a category" if fields.parent_id is None else "a subcategory"
    require_free_name(session, fields.name, what, siblings, "It is inactive. You can activate it again.")


def create_category(session: Session, fields: CategoryFields) -> int:
    _check(session, fields)
    category = Category(
        level=1 if fields.parent_id is None else 2,
        parent_id=fields.parent_id,
        kind=fields.kind,
        name=fields.name,
        is_active=fields.is_active,
        ledger_account_id=open_ledger_account(session, fields.kind, "category").id,
    )
    session.add(category)
    session.flush()
    return category.id


def _uses(session: Session, category: Category) -> tuple[list[str], list[str]]:
    subcategories = session.scalars(select(Category.name).where(Category.parent_id == category.id))
    return (
        [f"The subcategory {quoted(name)}" for name in subcategories],
        describe_transactions(session, touches(category.ledger_account_id))
        + describe_schedules(session, category_id=category.id)
        + describe_budgets(session, category.id),
    )


def change_category(session: Session, category_id: int, change: CategoryChange) -> None:
    """Moving it to another main category also moves its history, so that old reports stay complete."""
    category = find(session, Category, category_id, change.version)
    _check(session, change, category.id)
    subcategories, transactions = _uses(session, category)
    if subcategories and change.parent_id is not None:
        title = f"{quoted(category.name)} has subcategories, so it cannot become one itself."
        raise Problem("third_level", title, status=409, details=subcategories, field="parent_id")
    old_ledger = None
    if change.kind != category.kind:
        if subcategories or transactions:
            title = "The kind can no longer be changed, because the category is in use."
            raise Problem("kind_fixed", title, status=409, details=subcategories + transactions, field="kind")
        old_ledger = category.ledger_account_id
        category.ledger_account_id = open_ledger_account(session, change.kind, "category").id
    category.level = 1 if change.parent_id is None else 2
    category.parent_id = change.parent_id
    category.kind = change.kind
    category.name = change.name
    category.is_active = change.is_active
    mark_changed(category)
    session.flush()
    if old_ledger is not None:
        close_ledger_account(session, old_ledger)


def delete_category(session: Session, category_id: int, version: int) -> None:
    category = find(session, Category, category_id, version)
    subcategories, transactions = _uses(session, category)
    if uses := subcategories + transactions:
        title = f"{quoted(category.name)} cannot be deleted, because it is in use."
        raise in_use(title, uses, "You can deactivate it instead. Then it is no longer offered for new entries.")
    ledger = category.ledger_account_id
    session.delete(category)
    session.flush()
    close_ledger_account(session, ledger)
