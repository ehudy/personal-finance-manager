"""The first page: how things are today, and what needs attention."""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from pfm.budgets.budgets import BudgetPeriod, read_budget
from pfm.db.models import Account
from pfm.fields import to_text
from pfm.reconciliation.statements import list_states
from pfm.register.rows import EVERYTHING, Page, RowDetails, read_rows
from pfm.reports.flows import largest_categories
from pfm.reports.lines import LinesWanted
from pfm.reports.report import Chart, series
from pfm.reports.sums import of_categories
from pfm.reports.values import Values
from pfm.reports.view import View, Wish

MONTHS = 12
RECENT = 8
LARGEST = 6
# Statements come every month. After this time without one, the next is due.
STATEMENT_DAYS = 45


class SpendingNow(BaseModel):
    name: str
    amount: str
    before: str  # in the whole month before
    lines: LinesWanted


class BudgetNow(BaseModel):
    """A budget that is used up in its present period, or nearly."""

    name: str
    period: BudgetPeriod


class ToReconcile(BaseModel):
    account_id: int
    name: str
    reason: Literal["needs_review", "in_progress", "due"]
    last: date | None  # the end of the last statement


class Dashboard(BaseModel):
    date: date
    base_currency: str
    net_worth: str
    change: str  # of the net worth in this month
    assets: str
    debts: str
    cash: str
    investments: str
    long_term: str  # pension funds and everything else that is valued by hand
    estimates: list[Literal["net_worth", "assets", "investments", "long_term"]]  # which of them contain an estimate
    worth: Chart
    months: Chart
    spending: list[SpendingNow]
    budgets: list[BudgetNow]
    reconciliation: list[ToReconcile]
    recent: list[RowDetails]
    missing: list[str]  # today
    notes: list[str]
    earlier: list[str]  # what is missing or old at the end of the months before


def _reconciliation(session: Session, accounts: dict[int, Account], today: date) -> list[ToReconcile]:
    """Accounts that were never compared with a statement are left alone: perhaps the user does not want that."""
    found = []
    for one in list_states(session):
        account, last = accounts[one.account_id], one.last.statement_end if one.last else None
        reason: Literal["needs_review", "in_progress", "due"] | None = None
        if one.needs_review:
            reason = "needs_review"
        elif one.in_progress is not None:
            reason = "in_progress"
        elif last is not None and one.open_entries and today - last > timedelta(days=STATEMENT_DAYS):
            reason = "due"
        if reason is not None and not account.is_archived:
            found.append(ToReconcile(account_id=account.id, name=account.name, reason=reason, last=last))
    return found


def _budgets(session: Session, view: View, today: date) -> list[BudgetNow]:
    state = read_budget(session, today.year, today)
    found = []
    for line in state.lines:
        now = next(one for one in line.periods if one.date_from <= today <= one.date_to)
        if now.state != "ok":
            name = "All expenses" if line.category_id is None else view.name_of(line.category_id)
            found.append(BudgetNow(name=name, period=now))
    return sorted(found, key=lambda one: (one.period.state != "over", one.name))


def read_dashboard(session: Session, today: date) -> Dashboard:
    first = date(today.year - 1, today.month, 1)
    view = View.open(session, Wish(date_from=first, date_to=today, step="month"), today)
    values = Values(view, view.accounts, [span.last for span in view.spans])
    now = len(view.spans) - 1
    worths = values.on(now)
    missing, notes = view.missing.words(), view.notes.words()

    def worth_of(*behaviors: str, is_cash: bool | None = None) -> str:
        types = [
            one for one in view.types.values()
            if one.behavior in behaviors and (is_cash is None or one.counts_as_cash == is_cash)
        ]  # fmt: skip
        wanted = {one.id for one in types}
        return to_text(sum(worths[one.id].value or 0 for one in view.accounts if one.account_type_id in wanted))

    def is_estimate(behavior: str) -> bool:
        return any(worths[one.id].is_estimate and view.types[one.account_type_id].behavior == behavior
                   for one in view.accounts)  # fmt: skip

    estimates: list[Literal["net_worth", "assets", "investments", "long_term"]] = []
    if values.is_estimate(now):
        estimates += ["net_worth", "assets"]
    if is_estimate("investment"):
        estimates.append("investments")
    if is_estimate("valued"):
        estimates.append("long_term")

    months = view.spans[-MONTHS:]
    income, expenses = (of_categories(view, kind, months) for kind in ("income", "expense"))
    labels = [span.name for span in view.spans]
    behind = view.spans[-1]
    largest = largest_categories(view, expenses, len(months) - 1)[:LARGEST]
    history = [values.total(place) for place in range(len(view.spans))]
    return Dashboard(
        date=today, base_currency=view.currency, net_worth=to_text(values.total(now)),
        change=to_text(values.total(now) - values.total(now - 1)),
        assets=to_text(values.total(now, "asset")), debts=to_text(values.total(now, "liability")),
        cash=worth_of("standard", "investment", "valued", is_cash=True), investments=worth_of("investment"),
        long_term=worth_of("valued"), estimates=estimates,
        worth=Chart(title="Net worth", kind="lines", currency=view.currency, labels=labels, series=[
            series("Net worth", history),
        ]),
        months=Chart(
            title="Income and expenses", kind="columns", currency=view.currency, labels=[one.name for one in months],
            series=[
                series("Income", [income.total(place) for place in range(len(months))]),
                series("Expenses", [expenses.total(place) for place in range(len(months))]),
            ],
        ),
        spending=[
            SpendingNow(
                name=view.categories[main].name, amount=to_text(amount),
                before=to_text(expenses.total(len(months) - 2, own)),
                lines=view.lines("expense", behind, category_id=main),
            )
            for main, own, amount in largest
        ],
        budgets=_budgets(session, view, today),
        reconciliation=_reconciliation(session, {one.id: one for one in view.all_accounts}, today),
        recent=read_rows(session, EVERYTHING, Page(search="", date_to=today, limit=RECENT, offset=0)).rows,
        missing=missing, notes=notes,
        earlier=[one for one in (*view.missing.words(), *view.notes.words()) if one not in {*missing, *notes}],
    )  # fmt: skip
