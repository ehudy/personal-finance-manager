"""What the user wants to see in a report, and what every report needs to know for it."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from pfm.db.models import Account, AccountType, Category, Currency
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import CalendarDate, Fields, RecordId
from pfm.preferences import Preferences, read_preferences
from pfm.reports.lines import LinesWanted
from pfm.reports.periods import DAY, Comparison, Span, Step, between, compared, natural_end, shown, spans_of, usual_step


class Wish(Fields):
    date_from: CalendarDate | None = None  # None from the first entry on
    date_to: CalendarDate
    step: Step | None = None  # None for the usual one
    accounts: list[RecordId] | None = Field(default=None, max_length=1000)
    categories: list[RecordId] | None = Field(default=None, max_length=1000)  # with their subcategories
    # Only what is in this currency, with its original amounts. None for everything, in the base currency.
    currency: str | None = None
    compare: Comparison | None = None
    compare_from: CalendarDate | None = None  # only for "custom"
    compare_to: CalendarDate | None = None
    search: str | None = Field(default=None, max_length=200)  # a part of a name


class Gaps:
    """What is missing or old. If the same thing is missing on several days, only the last of them is told."""

    def __init__(self) -> None:
        self._found: dict[tuple[str, object], tuple[date, str]] = {}

    def note(self, kind: str, subject: object, day: date, words: str) -> None:
        known = self._found.get((kind, subject))
        if known is None or known[0] <= day:
            self._found[kind, subject] = day, words

    def words(self) -> list[str]:
        return [words for _, words in self._found.values()]


@dataclass
class View:
    session: Session
    wish: Wish
    preferences: Preferences
    first: date
    last: date
    step: Step
    spans: list[Span]
    types: dict[int, AccountType]
    all_accounts: list[Account]
    accounts: list[Account]  # that the user chose, or all of them
    categories: dict[int, Category]
    chosen: set[int] | None  # categories with their subcategories, or None for all of them
    today: date
    missing: Gaps = field(default_factory=Gaps)  # what is not in the numbers
    notes: Gaps = field(default_factory=Gaps)  # what else has to be known

    @classmethod
    def open(cls, session: Session, wish: Wish, today: date) -> View:
        accounts = list(session.scalars(select(Account).order_by(Account.id)))
        categories = {one.id: one for one in session.scalars(select(Category).order_by(Category.id))}
        for number in wish.accounts or []:
            find(session, Account, number)
        for number in wish.categories or []:
            find(session, Category, number)
        if wish.currency is not None and session.get(Currency, wish.currency) is None:
            raise Problem("currency_unavailable", "Choose another currency.", field="currency")
        first = wish.date_from
        if first is None:
            begun = session.scalar(text("SELECT min(txn_date) FROM active_postings"))
            first = min(date.fromisoformat(begun), wish.date_to) if begun else wish.date_to
        elif first > wish.date_to:
            raise Problem("wrong_period", "The first day is after the last day.", field="date_from")
        if wish.compare == "custom":
            if wish.compare_from is None or wish.compare_to is None:
                raise Problem("wrong_period", "Choose the time to compare with.", field="compare_from")
            if wish.compare_from > wish.compare_to:
                raise Problem("wrong_period", "The time to compare with ends before it begins.", field="compare_from")
        step = wish.step or usual_step(first, wish.date_to)
        chosen = None
        if wish.categories is not None:
            wanted = set(wish.categories)
            chosen = {one.id for one in categories.values() if one.id in wanted or one.parent_id in wanted}
        return cls(
            session, wish, read_preferences(session), first, wish.date_to, step, spans_of(first, wish.date_to, step),
            {one.id: one for one in session.scalars(select(AccountType).order_by(AccountType.sort_order))}, accounts,
            [one for one in accounts if wish.accounts is None or one.id in wish.accounts], categories, chosen, today,
        )  # fmt: skip

    @property
    def currency(self) -> str:
        """Of the totals."""
        return self.wish.currency or self.preferences.base_currency

    @property
    def before(self) -> date:
        """At the end of this day, the time of the report begins."""
        return self.first - DAY

    @property
    def period(self) -> str:
        return shown(self.last) if self.first == self.last else f"{shown(self.first)} to {shown(self.last)}"

    @property
    def whole(self) -> Span:
        return Span(self.first, self.last, self.period)

    @property
    def compared(self) -> Span | None:
        """The time that the user wants to see beside this one."""
        wish = self.wish
        if wish.compare == "custom" and wish.compare_from is not None and wish.compare_to is not None:
            return between(wish.compare_from, wish.compare_to)
        return None if wish.compare in {None, "custom"} else compared(self.first, self.last, wish.compare)

    @property
    def current(self) -> int | None:
        """The place of the month, quarter or year that is not over yet."""
        for place, span in enumerate(self.spans):
            if span.first <= self.today < natural_end(span.first, self.step):
                return place
        return None

    def name_at(self, place: int) -> str:
        """The name of a span. One that is not over yet says so."""
        return f"{self.spans[place].name} (so far)" if place == self.current else self.spans[place].name

    def choices(self) -> list[str]:
        """What the user has chosen besides the dates, for the exported files."""
        wish, found = self.wish, []
        if wish.accounts is not None:
            found.append("Accounts: " + ", ".join(one.name for one in self.accounts))
        if wish.categories is not None:
            found.append("Categories: " + ", ".join(self.name_of(one) for one in wish.categories))
        if wish.search:
            found.append(f"Only names with: {wish.search}")
        if wish.currency is not None:
            found.append(f"Only what is in {wish.currency}, in its original amounts")
        if self.compared is not None:
            found.append(f"Compared with: {self.compared.name}")
        return found

    def lines(self, kind: str, span: Span, **more: object) -> LinesWanted:
        """The entries behind a number of this report."""
        wanted = {"kind": kind, "date_from": span.first, "date_to": span.last, "currency": self.wish.currency} | more
        return LinesWanted.model_validate(wanted)

    def name_of(self, category_id: int) -> str:
        own = self.categories[category_id]
        main = self.categories.get(own.parent_id or 0)
        return own.name if main is None else f"{main.name}: {own.name}"

    def main_of(self, category_id: int) -> int:
        return self.categories[category_id].parent_id or category_id

    def by_type(self, accounts: Sequence[Account]) -> list[tuple[AccountType, list[Account]]]:
        """In the order of the account types, and by name within each."""
        found = [
            (type_, sorted((one for one in accounts if one.account_type_id == type_.id), key=lambda one: one.name))
            for type_ in self.types.values()
        ]
        return [(type_, own) for type_, own in found if own]
