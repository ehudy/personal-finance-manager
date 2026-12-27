"""All reports, and which of the choices of the user each of them follows."""

from collections.abc import Callable
from datetime import date
from typing import Literal, NamedTuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from pfm.reports import flows, invested, payees, plans, worth
from pfm.reports.report import Report
from pfm.reports.view import View, Wish

Name = Literal[
    "net-worth", "balances", "income-expenses", "categories", "expenses", "income", "payees", "cash-flow",
    "investments", "gains", "allocation", "years", "budget",
]  # fmt: skip
Choice = Literal["date_from", "step", "accounts", "categories", "currency", "compare", "search"]


class _Known(NamedTuple):
    title: str
    make: Callable[[View], Report]
    follows: tuple[Choice, ...]


_REPORTS: dict[Name, _Known] = {
    "net-worth": _Known("Net worth", worth.net_worth, ("date_from", "step", "accounts", "currency")),
    "balances": _Known("Balances of accounts", worth.balances, ("date_from", "accounts", "currency")),
    "income-expenses": _Known(
        "Income and expenses", flows.income_and_expenses,
        ("date_from", "step", "accounts", "categories", "currency", "compare"),
    ),
    "categories": _Known(
        "Categories", flows.by_category, ("date_from", "accounts", "categories", "currency", "compare")
    ),
    "expenses": _Known(
        "Expenses by category", flows.expenses_by_category,
        ("date_from", "step", "accounts", "categories", "currency", "compare"),
    ),
    "income": _Known(
        "Income by category", flows.income_by_category,
        ("date_from", "step", "accounts", "categories", "currency", "compare"),
    ),
    "payees": _Known(
        "Payees", payees.by_payee, ("date_from", "accounts", "categories", "currency", "compare", "search")
    ),
    "cash-flow": _Known("Cash flow", flows.cash_flow, ("date_from", "step", "accounts", "currency", "compare")),
    "years": _Known("Comparison of years", flows.years, ("date_from", "accounts", "categories", "currency")),
    "budget": _Known("Budget and expenses", plans.budget, ()),
    "investments": _Known("Investments", invested.portfolio, ("date_from", "step", "accounts")),
    "gains": _Known("Gains and losses", invested.gains, ("date_from", "accounts")),
    "allocation": _Known("Allocation of assets", worth.allocation, ("accounts", "currency")),
}  # fmt: skip


class ReportName(BaseModel):
    name: Name
    title: str
    follows: list[Choice]


def list_reports() -> list[ReportName]:
    return [ReportName(name=name, title=one.title, follows=list(one.follows)) for name, one in _REPORTS.items()]


def make_report(session: Session, name: Name, wish: Wish, today: date | None = None) -> Report:
    """A choice that does not apply to this report changes nothing in it."""
    report = _REPORTS[name]
    kept = {*report.follows, "date_from", "date_to"}
    if "compare" in kept:
        kept |= {"compare_from", "compare_to"}
    others: dict[str, object] = {field: None for field in Wish.model_fields if field not in kept}
    if "date_from" not in report.follows:
        others["date_from"] = wish.date_to
    now = today or date.today()  # noqa: DTZ011 - the day of this computer
    return report.make(View.open(session, wish.model_copy(update=others), now))
