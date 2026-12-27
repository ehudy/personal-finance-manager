"""The report that compares the budget of a year with its expenses."""

from datetime import date

from pfm.budgets.budgets import read_budget
from pfm.fields import to_minor, to_text
from pfm.reports.periods import Span
from pfm.reports.report import (
    EMPTY,
    Chart,
    Column,
    Report,
    ReportRow,
    ReportTable,
    Series,
    cell,
    figure,
    money,
    money_columns,
    percent,
    text_columns,
)
from pfm.reports.view import View
from pfm.reports.worth import finished

_UNITS = {"month": "Monthly", "quarter": "Quarterly", "year": "Yearly"}


def budget(view: View) -> Report:
    """It has the numbers of the page Budgets, for the whole year in which the time of the report ends."""
    year = view.last.year
    state = read_budget(view.session, year, view.last)
    span = Span(date(year, 1, 1), date(year, 12, 31), str(year))
    view.first, view.last = span.first, span.last

    def order(category: int | None) -> tuple[bool, str]:
        return category is not None, "" if category is None else view.name_of(category)

    rows, lines = [], sorted(state.lines, key=lambda one: order(one.category_id))
    listed = {one.category_id for one in lines}
    for line in lines:
        planned, actual, category = to_minor(line.planned), to_minor(line.actual), line.category_id
        parent = None if category is None else view.categories[category].parent_id
        name = "All expenses" if category is None else view.name_of(category)
        rows.append(ReportRow(
            level=int(parent is not None and parent in listed), is_sum=category is None,
            cells=[
                cell(name), cell(_UNITS[line.unit]), money(planned),
                money(actual, lines=view.lines("expense", span, category_id=category)), money(planned - actual),
                cell(percent(actual, planned)),
            ],
        ))  # fmt: skip
    for one in sorted(state.unplanned, key=lambda one: view.name_of(one.category_id)):
        parts = [
            number for number in listed
            if number is not None and view.categories[number].parent_id == one.category_id
        ]  # fmt: skip
        name = view.name_of(one.category_id) + (", the rest" if parts else "")
        lines_behind = view.lines("expense", span, category_id=one.category_id, without=parts)
        rows.append(ReportRow(cells=[
            cell(name), cell("no budget"), EMPTY, cell(one.total, lines=lines_behind), EMPTY, EMPTY
        ]))  # fmt: skip
    if state.missing:
        words = "One expense has" if state.missing == 1 else f"{state.missing} expenses have"
        end = "is not in the numbers" if state.missing == 1 else "are not in the numbers"
        view.missing.note("values", None, view.last, f"{words} no exchange rate, and {end}.")
    if state.currency_code not in {None, state.base_currency}:
        words = f"The budget is in {state.currency_code}, and cannot be compared with values in {state.base_currency}."
        view.missing.note("currency", None, view.last, words)
    elif not state.lines:
        view.notes.note("none", None, view.last, f"There is no budget for {year}.")
    whole = next((one for one in lines if one.category_id is None), None)
    figures = [figure(f"Spent in {year}", state.total)]
    if whole is not None:
        left = to_text(to_minor(whole.planned) - to_minor(whole.actual))
        figures = [
            figure(f"Planned for {year}", whole.planned), *figures,
            figure("Remaining", left),
        ]  # fmt: skip
    compared = [
        one for one in lines if one.category_id is not None and view.categories[one.category_id].parent_id not in listed
    ]
    chart = Chart(
        title="Planned and spent", kind="bars", currency=view.currency,
        labels=[view.name_of(one.category_id) for one in compared if one.category_id is not None],
        series=[
            Series(name="Planned", amounts=[one.planned for one in compared]),
            Series(name="Spent", amounts=[one.actual for one in compared]),
        ],
    )  # fmt: skip
    return finished(view, "Budget and expenses", figures, [chart] if compared else [], [
        ReportTable(title=f"Budget for {year}", rows=rows, columns=[
            *text_columns("Category", "Budget"),
            *money_columns(view.currency, "Planned", "Spent", "Remaining"),
            Column(title="Used", kind="percent"),
        ]),
    ])  # fmt: skip
