"""The report by payee: what was paid to each of them, and what came from it."""

from collections.abc import Callable, Sequence

from pfm.reports.flows import LARGEST_ONES, limits, spans_to_compare
from pfm.reports.periods import Span
from pfm.reports.report import (
    Cell,
    Chart,
    Column,
    Report,
    ReportRow,
    ReportTable,
    cell,
    figure,
    money,
    money_columns,
    series,
    text_columns,
)
from pfm.reports.sums import OfPayee, of_payees
from pfm.reports.view import View
from pfm.reports.worth import finished

NOBODY = "(no payee)"


def _cells(
    view: View, spans: Sequence[Span], income: Sequence[int], expenses: Sequence[int], entries: int,
    whose: dict[str, object] | None,
) -> list[Cell]:  # fmt: skip
    """`whose` says which entries the amounts consist of, or is None if they open nothing."""

    def amount(kind: str, value: int, place: int) -> Cell:
        return money(value, lines=None if whose is None else view.lines(kind, spans[place], **(limits(view) | whose)))

    net = [own - paid for own, paid in zip(income, expenses, strict=True)]
    cells = [
        amount("income", income[0], 0), amount("expense", expenses[0], 0), amount("flows", net[0], 0),
        cell(str(entries)),
    ]  # fmt: skip
    if len(spans) > 1:
        cells += [amount("income", income[1], 1), amount("expense", expenses[1], 1), money(net[0] - net[1])]
    return cells


def _largest(
    view: View, title: str, name: str, found: Sequence[OfPayee], spans: Sequence[Span],
    amounts: Callable[[OfPayee], list[int]],
) -> list[Chart]:  # fmt: skip
    largest = sorted((one for one in found if amounts(one)[0] > 0), key=lambda one: -amounts(one)[0])[:LARGEST_ONES]
    if not largest:
        return []
    names = [name, *(span.name for span in spans[1:])]
    return [Chart(
        title=title, kind="bars", currency=view.currency, labels=[one.name or NOBODY for one in largest],
        series=[series(name, [amounts(one)[place] for one in largest]) for place, name in enumerate(names)],
    )]  # fmt: skip


def by_payee(view: View) -> Report:
    """Those that cost the most come first."""
    spans = spans_to_compare(view)
    found = of_payees(view, spans)
    found.sort(key=lambda one: (one.income[0] - one.expenses[0], one.name))
    rows = [
        ReportRow(cells=[cell(one.name or NOBODY), *_cells(
            view, spans, one.income, one.expenses, one.entries,
            {"payee_id": one.number} if one.number else {"without_payee": True},
        )])
        for one in found
    ]  # fmt: skip
    income = [sum(one.income[place] for one in found) for place in range(len(spans))]
    expenses = [sum(one.expenses[place] for one in found) for place in range(len(spans))]
    if rows:
        # The names that a search has found would be too many for an address, so their sum opens nothing.
        whose: dict[str, object] | None = None if view.wish.search else {}
        whole = _cells(view, spans, income, expenses, sum(one.entries for one in found), whose)
        rows.append(ReportRow(cells=[cell("Together"), *whole], is_sum=True))
    columns = [
        *text_columns("Payee"), *money_columns(view.currency, "Income", "Expenses", "Net amount"),
        Column(title="Entries", kind="number"),
    ]  # fmt: skip
    if len(spans) > 1:
        before = spans[1].name
        columns += money_columns(view.currency, f"Income, {before}", f"Expenses, {before}", "Change of net amount")
    words = "A refund lowers the expenses of its payee. Transfers have no category, so they are not in this report."
    view.notes.note("payees", None, view.last, words)
    return finished(
        view, "Payees",
        [
            figure("Total income", income[0]), figure("Total expenses", expenses[0]),
            figure("Net amount", income[0] - expenses[0]),
        ],
        [
            *_largest(view, "The largest expenses", "Expenses", found, spans, lambda one: one.expenses),
            *_largest(view, "The largest income", "Income", found, spans, lambda one: one.income),
        ],
        [ReportTable(title="By payee", rows=rows, columns=columns, is_list=True)],
    )  # fmt: skip
