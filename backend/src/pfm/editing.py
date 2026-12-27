"""What accounts, categories and payees have in common when the user edits them."""

from collections.abc import Sequence

from sqlalchemy import Select
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.db.models import Editable
from pfm.errors import Problem
from pfm.names import comparable, quoted


def find[Record: Editable](session: Session, kind: type[Record], number: int, version: int | None = None) -> Record:
    """The record that the user sees. It is refused if it was changed since then, for example in another tab."""
    record = session.get(kind, number)
    if record is None:
        raise Problem("not_found", "This no longer exists.", "It was deleted, perhaps in another tab.", status=404)
    if version is not None and record.version != version:
        raise Problem(
            "changed_meanwhile",
            "This was changed in the meantime, perhaps in another tab.",
            "Nothing was saved. The page now shows the current state. Begin again from there.",
            status=409,
        )
    return record


def mark_changed(record: Editable) -> None:
    record.version += 1
    record.updated_at = now()


def require_free_name(session: Session, name: str, what: str, others: Select[str, bool], if_hidden: str) -> None:
    """Refuse a name that differs from an existing one only in spaces or capital letters.

    `others` also says which of them are hidden. The user may not see those on the page, and needs an explanation.
    """
    for other, is_hidden in session.execute(others):
        if comparable(other) == comparable(name):
            title = f"There is already {what} with the name {quoted(other)}."
            raise Problem("name_taken", title, if_hidden if is_hidden else "", status=409, field="name")


def in_use(title: str, uses: Sequence[str], advice: str) -> Problem:
    return Problem("in_use", title, advice, status=409, details=uses)
