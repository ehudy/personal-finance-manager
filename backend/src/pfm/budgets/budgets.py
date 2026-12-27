"""Budgets: how much the user wants to spend in a year, and how much it really was.

The rules are in docs/ACCOUNTING_RULES.md, section 12.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from pfm.db.models import Budget, BudgetAmount, BudgetLine, BudgetUnit, Category
from pfm.editing import find, mark_changed
from pfm.errors import Problem
from pfm.fields import Fields, PositiveMoney, RecordId, to_minor, to_text
from pfm.names import quoted
from pfm.preferences import read_preferences
from pfm.reports.spending import Sum, sums_by_month

Year = Annotated[int, Field(ge=1900, le=2199)]
MONTHS: Mapping[str, int] = {"month": 1, "quarter": 3, "year": 12}  # in one period


class BudgetLineFields(Fields):
    """Without a category, it is the limit for all expenses together."""

    category_id: RecordId | None
    unit: BudgetUnit
    carry_forward: bool
    amounts: list[PositiveMoney] = Field(min_length=1, max_length=12)  # one for each period of the year


class BudgetLineChange(BudgetLineFields):
    version: int


class BudgetChange(Fields):
    version: int
    alert_percent: int = Field(ge=1, le=100)


class BudgetPeriod(BaseModel):
    date_from: date
    date_to: date
    planned: str
    carried: str  # what was left over in the period before
    actual: str
    remaining: str
    percent: int | None  # of what is available, rounded down. None if nothing is
    state: Literal["ok", "near", "over"]


class BudgetLineDetails(BaseModel):
    id: int
    version: int
    category_id: int | None
    unit: BudgetUnit
    carry_forward: bool
    periods: list[BudgetPeriod]
    planned: str  # in the whole year
    actual: str
    is_exceeded: bool  # the parts of this budget are more than the whole


class Spending(BaseModel):
    category_id: int
    months: list[str]
    total: str


class BudgetState(BaseModel):
    year: int
    base_currency: str
    # Without a budget for this year, these three are empty.
    version: int | None
    currency_code: str | None
    alert_percent: int
    lines: list[BudgetLineDetails]  # none if the budget has another currency than the base currency
    # Expenses that belong to no budget, by main category. If one of its subcategories has a budget, it is the rest.
    unplanned: list[Spending]
    # Every category with expenses in this year. A main category contains its subcategories.
    spending: list[Spending]
    total: str  # all expenses of the year
    missing: int  # lines without a value, because an exchange rate is missing


class BudgetYear(BaseModel):
    year: int
    currency_code: str
    lines: int


def list_budgets(session: Session) -> list[BudgetYear]:
    budgets = session.scalars(select(Budget).options(selectinload(Budget.lines)).order_by(Budget.budget_year))
    return [BudgetYear(year=one.budget_year, currency_code=one.currency_code, lines=len(one.lines)) for one in budgets]


def _find_budget(session: Session, year: int) -> Budget | None:
    parts = selectinload(Budget.lines).selectinload(BudgetLine.amounts)
    return session.scalar(select(Budget).where(Budget.budget_year == year).options(parts))


def _planned(line: BudgetLine) -> list[int]:
    return [one.amount_minor for one in line.amounts]


def _in_periods(months: Sequence[int], unit: str) -> list[int]:
    size = MONTHS[unit]
    return [sum(months[start : start + size]) for start in range(0, 12, size)]


def _period(year: int, unit: str, number: int) -> tuple[date, date]:
    size = MONTHS[unit]
    after = number * size + size
    end = date(year, 12, 31) if after == 12 else date(year, after + 1, 1) - timedelta(days=1)
    return date(year, number * size + 1, 1), end


def periods_of(
    year: int, unit: str, planned: Sequence[int], actual: Sequence[int], *, carries: bool, alert: int, today: date
) -> list[BudgetPeriod]:
    """Compare the plan with what was spent. What is left over moves on as soon as its period has ended."""
    carried, result = 0, []
    for number, (plan, spent) in enumerate(zip(planned, actual, strict=True)):
        start, end = _period(year, unit, number)
        available = plan + carried
        is_near = spent > 0 and spent * 100 >= available * alert
        result.append(
            BudgetPeriod(
                date_from=start, date_to=end, planned=to_text(plan), carried=to_text(carried), actual=to_text(spent),
                remaining=to_text(available - spent),
                percent=max(0, spent) * 100 // available if available else None,
                state="over" if spent > max(0, available) else "near" if is_near else "ok",
            )
        )  # fmt: skip
        carried = max(0, available - spent) if carries and end < today else 0
    return result


@dataclass(frozen=True)
class _Tree:
    """The expense categories, and what was spent on each of them, with its subcategories."""

    parents: Mapping[int, int | None]
    own: Mapping[int, list[int]]  # by month, without subcategories
    missing: int

    @classmethod
    def read(cls, session: Session, year: int) -> _Tree:
        parents = dict(session.execute(select(Category.id, Category.parent_id)).all())
        sums: Iterable[Sum] = sums_by_month(session, date(year, 1, 1), date(year, 12, 31), kind="expense")
        own: dict[int, list[int]] = defaultdict(lambda: [0] * 12)
        missing = 0
        for one in sums:
            own[one.category_id][one.month - 1] += one.amount
            missing += one.missing
        return cls(parents, dict(own), missing)

    def spent(self, category_id: int | None, without: Iterable[int] = ()) -> list[int]:
        """By month. Without a category, it is everything."""
        left_out = set(without)
        family = [
            months for number, months in self.own.items()
            if number not in left_out and (category_id is None or category_id in (number, self.parents[number]))
        ]  # fmt: skip
        return [sum(months[place] for months in family) for place in range(12)]


def _spending(category_id: int, months: Sequence[int]) -> Spending:
    return Spending(category_id=category_id, months=[to_text(one) for one in months], total=to_text(sum(months)))


def _is_exceeded(line: BudgetLine, parts: Sequence[BudgetLine]) -> bool:
    """Compared in the longest period that one of them has, because a year cannot be compared with a month."""
    if not parts:
        return False
    unit = max((one.period_unit for one in [line, *parts]), key=MONTHS.__getitem__)

    def in_unit(one: BudgetLine) -> list[int]:
        size = MONTHS[unit] // MONTHS[one.period_unit]
        planned = _planned(one)
        return [sum(planned[start : start + size]) for start in range(0, len(planned), size)]

    whole = in_unit(line)
    return any(sum(amounts) > limit for limit, *amounts in zip(whole, *map(in_unit, parts), strict=True))


def read_budget(session: Session, year: int, today: date) -> BudgetState:
    base, budget, tree = read_preferences(session).base_currency, _find_budget(session, year), _Tree.read(session, year)
    is_usable = budget is not None and budget.currency_code == base
    lines = budget.lines if budget is not None and is_usable else []
    alert = budget.alert_percent if budget else 90
    planned = {line.category_id for line in lines}

    def parent(line: BudgetLine) -> int | None:
        """The next larger budget that contains this one. The one for everything contains all others."""
        above = tree.parents.get(line.category_id or 0)
        return above if above in planned else None

    details = []
    for line in lines:
        parts = [one for one in lines if one.category_id is not None and one is not line
                 and parent(one) == line.category_id]  # fmt: skip
        months, plan = tree.spent(line.category_id), _planned(line)
        details.append(
            BudgetLineDetails(
                id=line.id, version=line.version, category_id=line.category_id, unit=line.period_unit,
                carry_forward=line.carry_forward,
                periods=periods_of(
                    year, line.period_unit, plan, _in_periods(months, line.period_unit),
                    carries=line.carry_forward, alert=alert, today=today,
                ),
                planned=to_text(sum(plan)), actual=to_text(sum(months)), is_exceeded=_is_exceeded(line, parts),
            )
        )  # fmt: skip

    used = {category for number in tree.own for category in (number, tree.parents[number]) if category is not None}
    main = sorted(one for one in used if tree.parents[one] is None)
    rest = [
        (one, tree.spent(one, [sub for sub in planned if sub is not None and tree.parents[sub] == one]))
        for one in main if one not in planned
    ]  # fmt: skip
    return BudgetState(
        year=year, base_currency=base, version=budget.version if budget else None,
        currency_code=budget.currency_code if budget else None, alert_percent=alert, lines=details,
        unplanned=[_spending(one, months) for one, months in rest if any(months)],
        spending=[_spending(one, tree.spent(one)) for one in sorted(used)],
        total=to_text(sum(tree.spent(None))), missing=tree.missing,
    )  # fmt: skip


def count_alerts(session: Session, today: date) -> int:
    """How many budgets are used up now, or nearly."""
    if session.scalar(select(Budget.id).where(Budget.budget_year == today.year)) is None:
        return 0
    return sum(
        period.state != "ok"
        for line in read_budget(session, today.year, today).lines
        for period in line.periods
        if period.date_from <= today <= period.date_to
    )


def _budget_for_change(session: Session, year: int) -> Budget:
    base, budget = read_preferences(session).base_currency, _find_budget(session, year)
    if budget is None:
        budget = Budget(budget_year=year, currency_code=base)
        session.add(budget)
        session.flush()
    if budget.currency_code != base:
        title = f"This budget is in {budget.currency_code}, but the base currency is {base} now."
        advice = "Change the base currency back, or delete this budget and make a new one."
        raise Problem("other_currency", title, advice, status=409)
    return budget


def _check(session: Session, fields: BudgetLineFields, budget: Budget, own: BudgetLine | None) -> None:
    if len(fields.amounts) != 12 // MONTHS[fields.unit]:
        raise Problem("wrong_count", "There must be one amount for each period.", field="amounts")
    if any(line.category_id == fields.category_id for line in budget.lines if line is not own):
        title = "There is already a budget for this in this year."
        raise Problem("budget_exists", title, "Change the existing one.", status=409, field="category_id")
    if fields.category_id is not None:
        category = session.get(Category, fields.category_id)
        if category is None:
            raise Problem("category_unavailable", "Choose another category.", status=409, field="category_id")
        if category.kind != "expense":
            title = f"{quoted(category.name)} is an income category."
            raise Problem("not_an_expense", title, "A budget is for expenses.", field="category_id")


def _set(line: BudgetLine, fields: BudgetLineFields) -> None:
    line.category_id, line.period_unit, line.carry_forward = fields.category_id, fields.unit, fields.carry_forward
    line.amounts = [
        BudgetAmount(period_no=number, amount_minor=to_minor(amount))
        for number, amount in enumerate(fields.amounts, start=1)
    ]


def create_line(session: Session, year: int, fields: BudgetLineFields) -> int:
    budget = _budget_for_change(session, year)
    _check(session, fields, budget, None)
    line = BudgetLine(budget_id=budget.id)
    _set(line, fields)
    session.add(line)
    session.flush()
    return line.id


def change_line(session: Session, line_id: int, fields: BudgetLineChange) -> None:
    line = find(session, BudgetLine, line_id, fields.version)
    budget = _budget_for_change(session, session.get_one(Budget, line.budget_id).budget_year)
    _check(session, fields, budget, line)
    line.amounts.clear()
    session.flush()  # the numbers of the periods are used again
    _set(line, fields)
    mark_changed(line)
    session.flush()


def delete_line(session: Session, line_id: int, version: int) -> None:
    session.delete(find(session, BudgetLine, line_id, version))
    session.flush()


def change_budget(session: Session, year: int, fields: BudgetChange) -> None:
    budget = _existing(session, year, fields.version)
    budget.alert_percent = fields.alert_percent
    mark_changed(budget)
    session.flush()


def delete_budget(session: Session, year: int, version: int) -> None:
    session.delete(_existing(session, year, version))
    session.flush()


def _existing(session: Session, year: int, version: int) -> Budget:
    budget = _find_budget(session, year)
    return find(session, Budget, budget.id if budget else 0, version)


def copy_budget(session: Session, year: int, source_year: int) -> int:
    """Take over what another year has and this one does not. Inactive categories stay behind."""
    source, budget = _find_budget(session, source_year), _budget_for_change(session, year)
    if source is None or source is budget or not source.lines:
        raise Problem("nothing_to_copy", f"There is no budget for {source_year}.", status=409)
    if source.currency_code != budget.currency_code:
        title = f"The budget for {source_year} is in {source.currency_code}."
        raise Problem("other_currency", title, f"This one is in {budget.currency_code}.", status=409)
    if not budget.lines:
        budget.alert_percent = source.alert_percent
    present = {line.category_id for line in budget.lines}
    inactive = set(session.scalars(select(Category.id).where(Category.is_active.is_(False))))
    copied = [line for line in source.lines if line.category_id not in present | inactive]
    for line in copied:
        session.add(
            BudgetLine(
                budget_id=budget.id, category_id=line.category_id, period_unit=line.period_unit,
                carry_forward=line.carry_forward,
                amounts=[BudgetAmount(period_no=one.period_no, amount_minor=one.amount_minor) for one in line.amounts],
            )
        )  # fmt: skip
    session.flush()
    return len(copied)
