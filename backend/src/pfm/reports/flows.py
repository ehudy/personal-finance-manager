"""Reports on what was earned and spent: by month, by category, by year, and what moved the cash."""

from collections.abc import Collection, Sequence
from datetime import date
from decimal import Decimal
from itertools import accumulate
from typing import NamedTuple

from pfm.db.models import CategoryKind
from pfm.fields import to_minor, to_text
from pfm.money import EXACT, round_to_scaled
from pfm.reports.periods import MONTHS_IN, Span, is_whole, shown, spans_of
from pfm.reports.report import (
    EMPTY,
    Cell,
    Chart,
    ChartKind,
    Column,
    Figure,
    Reference,
    Report,
    ReportRow,
    ReportTable,
    Series,
    cell,
    change_in_percent,
    figure,
    money,
    money_columns,
    percent,
    readable,
    series,
    shares,
    text_columns,
)
from pfm.reports.sums import Count, OfCategories, changes, count_entries, moved, of_categories
from pfm.reports.values import Values
from pfm.reports.view import View
from pfm.reports.worth import explained, finished

MOST_COLUMNS = 12
MOST_YEARS = 10
LARGEST_ONES = 8


def limits(view: View) -> dict[str, object]:
    """What the user chose, for the entries behind a number."""
    return {
        "accounts": view.wish.accounts, "categories": None if view.chosen is None else sorted(view.chosen),
    }  # fmt: skip


def _of(view: View, sums: OfCategories, span: Span, place: int, **more: object) -> Cell:
    """All of these categories together."""
    return money(sums.total(place), lines=view.lines(sums.kind, span, **limits(view), **more))


def _say_what_is_not_over(view: View) -> None:
    if view.current is not None:
        name, last = view.spans[view.current].name, min(view.today, view.last)
        view.notes.note("current", None, view.last, f"{name} is not over yet. Its numbers end on {shown(last)}.")


def _seen_as(view: View, name: str, kind: ChartKind, *own: Series, is_signed: bool = False) -> Chart:
    """One way to see the months of a report. The one that is not over yet is marked."""
    return Chart(
        title=name, view=name, kind=kind, currency=view.currency, labels=[span.name for span in view.spans],
        series=list(own), current=view.current, is_signed=is_signed,
    )  # fmt: skip


def _average(view: View, amounts: Sequence[int]) -> int:
    """Of the months, quarters or years that are complete, if there are any."""
    complete = [amount for span, amount in zip(view.spans, amounts, strict=True) if is_whole(span, view.step)]
    complete = complete or list(amounts)
    return round_to_scaled(EXACT.divide(Decimal(sum(complete)), Decimal(len(complete))), 0)


def _references(view: View, earned: Sequence[int], spent: Sequence[int]) -> list[Reference]:
    """The two lines across the chart: the amounts that the user has set for a month, or else the averages."""
    own, months = view.preferences, MONTHS_IN[view.step]
    if not own.reference_lines:
        return []
    found = []
    for name, average, typed, amounts in (
        ("Upper reference", "Average income", own.upper_reference, earned),
        ("Lower reference", "Average expenses", own.lower_reference, spent),
    ):
        if typed and view.currency == own.base_currency:
            name = name if months == 1 else f"{name} for {months} months"
            found.append(Reference(name=name, amount=to_text(to_minor(typed) * months)))
        else:
            found.append(Reference(name=average, amount=to_text(_average(view, amounts))))
    return found


class _Beside(NamedTuple):
    """An amount now and before, and which entries it consists of."""

    name: str
    now: int
    before: int
    kind: str
    wanted: dict[str, object]


def _comparison(view: View, before: Span, *rows: _Beside) -> tuple[ReportTable, Chart]:
    """Two times beside each other. The last row is the sum of the others."""
    now = view.whole
    table = ReportTable(
        title="Comparison",
        columns=[
            *text_columns(""), *money_columns(view.currency, now.name, before.name, "Change"),
            Column(title="In percent", kind="percent"),
        ],
        rows=[
            ReportRow(is_sum=one is rows[-1], cells=[
                cell(one.name), money(one.now, lines=view.lines(one.kind, now, **one.wanted)),
                money(one.before, lines=view.lines(one.kind, before, **one.wanted)), money(one.now - one.before),
                # What left is negative, and is compared by its size.
                cell(change_in_percent(-one.before, -one.now) if one.now < 0 and one.before < 0 else
                     change_in_percent(one.before, one.now)),
            ])
            for one in rows
        ],
    )  # fmt: skip
    chart = Chart(
        title="Comparison", view="Comparison", kind="columns", currency=view.currency,
        labels=[one.name for one in rows],
        series=[series(now.name, [one.now for one in rows]), series(before.name, [one.before for one in rows])],
    )  # fmt: skip
    return table, chart


def income_and_expenses(view: View) -> Report:
    income, expenses = (of_categories(view, kind, view.spans) for kind in ("income", "expense"))
    earned, spent = ([one.total(place) for place in range(len(view.spans))] for one in (income, expenses))
    # Results of investments are no income: they are shown beside it.
    others = []
    if view.chosen is None:
        others = [one for one in changes(view, view.accounts, view.spans) if one.key in _RESULTS]
    inside = [one.id for one in view.accounts]

    def row(name: str, span: Span, places: Sequence[int], *, is_sum: bool = False) -> ReportRow:
        own, paid = (sum(one[place] for place in places) for one in (earned, spent))
        return ReportRow(is_sum=is_sum, cells=[
            cell(name), money(own, lines=view.lines("income", span, **limits(view))),
            money(paid, lines=view.lines("expense", span, **limits(view))), money(own - paid),
            *(
                money(sum(one.amounts[place] for place in places), lines=view.lines(one.key, span, changes_of=inside))
                for one in others
            ),
        ])  # fmt: skip

    rows, years = [], sorted({span.first.year for span in view.spans})
    for year in years:
        places = [place for place, span in enumerate(view.spans) if span.first.year == year]
        rows += [row(view.name_at(place), view.spans[place], [place]) for place in places]
        if view.step != "year" and len(years) > 1:
            span = Span(view.spans[places[0]].first, view.spans[places[-1]].last, str(year))
            rows.append(row(f"Together in {year}", span, places, is_sum=True))
    if len(view.spans) > 1:
        rows.append(row("Together", view.whole, range(len(view.spans)), is_sum=True))
    saved = sum(earned) - sum(spent)
    if any(one.key == "realized_gains" for one in others):
        words = "Gains of sales are without the effect of exchange rates. The report “Gains and losses” shows both."
        view.notes.note("gains", None, view.last, words)
    if any(one.key == "reconciliation_adjustments" for one in others):
        words = "Reconciliation adjustments are neither income nor expenses, so they have a column of their own."
        view.notes.note("adjustments", None, view.last, words)
    _say_what_is_not_over(view)
    net = [own - paid for own, paid in zip(earned, spent, strict=True)]
    references = _references(view, earned, spent)
    if references:
        words = " and ".join(f"{one.name.lower()} {readable(one.amount)}" for one in references)
        view.notes.note("references", None, view.last, f"The lines across the chart: {words}.")
    together = [list(accumulate(one)) for one in (earned, spent, net)]
    names = ("Income", "Expenses", "Net income")
    charts = [
        _seen_as(view, f"By {view.step}", "columns", series("Income", earned), series("Expenses", spent)),
        _seen_as(view, "Cumulative", "lines", *map(series, names, together, strict=True)),
        _seen_as(view, "Net income", "columns", series("Net income", net), is_signed=True),
    ]
    charts[0].references = references
    tables = [ReportTable(title=f"By {view.step}", rows=rows, columns=[
        *text_columns(""),
        *money_columns(view.currency, "Income", "Expenses", "Net income", *(one.name for one in others)),
    ])]  # fmt: skip
    if view.compared is not None:
        before = [of_categories(view, kind, [view.compared]).total(0) for kind in _KINDS]
        table, chart = _comparison(
            view, view.compared,
            _Beside("Total income", sum(earned), before[0], "income", limits(view)),
            _Beside("Total expenses", sum(spent), before[1], "expense", limits(view)),
            _Beside("Net income", saved, before[0] - before[1], "flows", limits(view)),
        )  # fmt: skip
        tables.insert(0, table)
        charts.append(chart)
    if len(view.spans) > 1:
        tables.append(ReportTable(title="Cumulative", columns=[
            *text_columns(""), *money_columns(view.currency, *names),
        ], rows=[
            ReportRow(cells=[cell(view.name_at(place)), *(money(one[place]) for one in together)])
            for place in range(len(view.spans))
        ]))  # fmt: skip
    return finished(
        view, "Income and expenses",
        [
            figure("Total income", sum(earned)),
            figure("Total expenses", sum(spent)),
            figure("Net income", saved),
            Figure(name="Savings rate", kind="percent", text=percent(saved, sum(earned))),
        ],
        charts, tables,
    )  # fmt: skip


_KINDS: tuple[CategoryKind, ...] = ("income", "expense")
_RESULTS = ("dividends", "tax_withheld", "realized_gains", "valuation_changes", "reconciliation_adjustments")


def _tree(view: View, sums: OfCategories, place: int) -> list[tuple[int, list[int | None]]]:
    """Main categories with the parts that they have, the largest first. None is for entries without a subcategory."""
    used = sums.used()
    mains = {view.main_of(one) for one in used}

    def size(main: int) -> int:
        return sums.total(place, _family(view, main))

    found = []
    for main in sorted(mains, key=lambda one: (-size(one), view.categories[one].name)):
        parts: list[int | None] = []
        below = (one for one in used if view.categories[one].parent_id == main)
        parts += sorted(below, key=lambda one: (-sums.total(place, {one}), view.categories[one].name))
        if parts and main in used:
            parts.append(None)
        found.append((main, parts))
    return found


def _family(view: View, main: int) -> set[int]:
    return {one.id for one in view.categories.values() if main in {one.id, one.parent_id}}


def _rows_by_category(
    view: View, sums: OfCategories, spans: Sequence[Span], place: int, further: Sequence[tuple[int, int]] = ()
) -> list[tuple[ReportRow, Collection[int]]]:
    """One amount for each span, with the categories that a row contains."""
    subcategories = [one.id for one in view.categories.values() if one.parent_id is not None]
    found: list[tuple[ReportRow, Collection[int]]] = []

    def add(name: str, level: int, own: Collection[int], **wanted: object) -> None:
        cells = [
            money(sums.total(at, own), lines=view.lines(sums.kind, span, **(limits(view) | wanted)))
            for at, span in enumerate(spans)
        ]
        found.append((ReportRow(cells=[cell(name), *cells], level=level), own))

    for main, parts in _tree(view, sums, place):
        add(view.categories[main].name, 0, _family(view, main), category_id=main)
        for part in parts:
            if part is None:
                add("(no subcategory)", 1, {main}, category_id=main, without=subcategories)
            else:
                add(view.categories[part].name, 1, {part}, category_id=part)
    return found


def _category_table(
    view: View, kind: CategoryKind, title: str, what: str, spans: Sequence[Span]
) -> tuple[ReportTable, Chart, list[int]]:
    """Every category with its parts, how much of the whole it is, and how many entries it has."""
    sums, counts = of_categories(view, kind, spans), count_entries(view, kind, spans[0])
    totals = [sums.total(place) for place in range(len(spans))]
    found = _rows_by_category(view, sums, spans, 0)
    mains = [(row, own) for row, own in found if row.level == 0]
    part_of_main = dict(
        zip([id(row) for row, _ in mains], shares([sums.total(0, own) for _, own in mains]), strict=True)
    )
    rows = []
    for row, own in found:
        now = sums.total(0, own)
        row.cells.insert(2, cell(part_of_main.get(id(row), percent(now, totals[0]))))
        row.cells.insert(3, cell(str(_entries(view, counts, row, own))))
        if len(spans) > 1:
            before = sums.total(1, own)
            row.cells += [money(now - before), cell(change_in_percent(before, now))]
        rows.append(row)
    whole = [cell("Together"), _of(view, sums, spans[0], 0), EMPTY, cell(str(counts.whole))]
    columns = [
        *text_columns("Category"), *money_columns(view.currency, "Amount"),
        Column(title="Share", kind="percent"), Column(title="Entries", kind="number"),
    ]  # fmt: skip
    if len(spans) > 1:
        whole += [
            _of(view, sums, spans[1], 1),
            money(totals[0] - totals[1]),
            cell(change_in_percent(totals[1], totals[0])),
        ]
        columns += [
            *money_columns(view.currency, spans[1].name),
            *money_columns(view.currency, "Change"), Column(title="In percent", kind="percent"),
        ]  # fmt: skip
    rows.append(ReportRow(cells=whole, is_sum=True))
    chart = _largest(view, sums, what, spans, mains)
    return ReportTable(title=title, rows=rows, columns=columns, is_list=True), chart, totals


def _entries(view: View, counts: Count, row: ReportRow, own: Collection[int]) -> int:
    if row.level == 0:
        return counts.of_mains.get(view.main_of(next(iter(own))), 0)
    return counts.of.get(next(iter(own)), 0)


def spans_to_compare(view: View) -> list[Span]:
    return [view.whole, *([view.compared] if view.compared else [])]


def _by_category(view: View, kind: CategoryKind, title: str) -> Report:
    spans = spans_to_compare(view)
    table, chart, totals = _category_table(view, kind, "By category", title, spans)
    figures = [figure(title, totals[0])]
    if len(spans) > 1:
        figures += [
            figure(spans[1].name, totals[1]),
            figure("Change", totals[0] - totals[1]),
        ]
    tables = [table]
    if 1 < len(view.spans) <= MOST_COLUMNS:
        tables.append(_in_time(view, kind))
    return finished(view, title, figures, [chart], tables)


def by_category(view: View) -> Report:
    """Income and expenses with all their categories, on one page."""
    spans, tables, charts, totals = spans_to_compare(view), [], [], {}
    for kind, name in (("expense", "Expenses"), ("income", "Income")):
        table, chart, totals[name] = _category_table(view, kind, name, name, spans)  # type: ignore[arg-type]
        if len(table.rows) > 1 or view.chosen is None:
            tables.append(table)
            charts.append(chart.model_copy(update={"title": f"The largest categories: {name.lower()}"}))
    net = [own - paid for own, paid in zip(totals["Income"], totals["Expenses"], strict=True)]
    figures = [
        figure("Total income", totals["Income"][0]), figure("Total expenses", totals["Expenses"][0]),
        figure("Net income", net[0]),
    ]  # fmt: skip
    if len(spans) > 1:
        figures.append(figure(f"Net income, {spans[1].name}", net[1]))
    return finished(view, "Categories", figures, charts, tables)


def largest_categories(view: View, sums: OfCategories, place: int) -> list[tuple[int, set[int], int]]:
    """Main categories with everything below them, and their sum."""
    found = [(main, _family(view, main)) for main, _ in _tree(view, sums, place)]
    return [(main, own, sums.total(place, own)) for main, own in found if sums.total(place, own) > 0]


def _largest(
    view: View,
    sums: OfCategories,
    title: str,
    spans: Sequence[Span],
    mains: Sequence[tuple[ReportRow, Collection[int]]],
) -> Chart:
    shown_ones, rest = mains[:LARGEST_ONES], mains[LARGEST_ONES:]
    labels = [row.cells[0].text or "" for row, _ in shown_ones]
    amounts = [[sums.total(place, own) for _, own in shown_ones] for place in range(len(spans))]
    if rest:
        labels.append("All others")
        for place, own in enumerate(amounts):
            own.append(sum(sums.total(place, one) for _, one in rest))
    names = [title, *(span.name for span in spans[1:])]
    return Chart(title="The largest categories", kind="bars", currency=view.currency, labels=labels, series=[
        series(name, own) for name, own in zip(names, amounts, strict=True)
    ])  # fmt: skip


def _in_time(view: View, kind: CategoryKind) -> ReportTable:
    """All periods beside each other."""
    whole = len(view.spans)
    spans = [*view.spans, view.whole]
    sums = of_categories(view, kind, view.spans).with_whole(whole)
    rows = [row for row, _ in _rows_by_category(view, sums, spans, whole)]
    rows.append(ReportRow(is_sum=True, cells=[
        cell("Together"), *(_of(view, sums, span, place) for place, span in enumerate(spans))
    ]))  # fmt: skip
    return ReportTable(title="In time", rows=rows, columns=[
        *text_columns("Category"),
        *money_columns(view.currency, *(span.name for span in view.spans)),
        *money_columns(view.currency, "Together"),
    ])  # fmt: skip


def expenses_by_category(view: View) -> Report:
    return _by_category(view, "expense", "Expenses")


def income_by_category(view: View) -> Report:
    return _by_category(view, "income", "Income")


def cash_flow(view: View) -> Report:
    """The accounts that count as cash, unless the user chose others."""
    accounts = view.accounts
    if view.wish.accounts is None:
        accounts = [one for one in view.accounts if view.types[one.account_type_id].counts_as_cash]
    values = Values(view, accounts, [view.before, *(span.last for span in view.spans)])
    groups = changes(view, accounts, view.spans)
    inside = [one.id for one in accounts]
    places = range(len(view.spans))
    came_in, went_out = moved(view, accounts, view.spans)
    net = [own + gone for own, gone in zip(came_in, went_out, strict=True)]
    together = list(accumulate(net))
    ends = [values.total(place) for place in range(len(values.days))]
    rates = [ends[place + 1] - ends[place] - came_in[place] - went_out[place] for place in places]
    start, end = f"Cash on {shown(view.before)}", f"Cash on {shown(view.last)}"
    table = explained(view, values, "Where it came from, and where it went", start, end)
    has_rates = any(rates)
    in_time = ReportTable(
        title="Over time",
        columns=[
            *text_columns(""),
            *money_columns(
                view.currency, *(one.name for one in groups), *(["Change of exchange rates"] if has_rates else []),
                "At the end",
            ),
        ],
        rows=[
            ReportRow(cells=[
                cell(view.name_at(place)),
                *(money(one.amounts[place], lines=view.lines(one.key, span, changes_of=inside)) for one in groups),
                *([money(rates[place])] if has_rates else []), money(ends[place + 1]),
            ])
            for place, span in enumerate(view.spans)
        ],
    )  # fmt: skip

    def amounts(name: str, span: Span, own: Sequence[int], *further: Cell, is_sum: bool = False) -> ReportRow:
        """Money in, money out and both together, with the entries behind them."""
        return ReportRow(is_sum=is_sum, cells=[cell(name), *(
            money(amount, lines=view.lines("everything", span, changes_of=inside, direction=direction))
            for amount, direction in zip(own, ("in", "out", None), strict=True)
        ), *further])  # fmt: skip

    whole = sum(came_in), sum(went_out), sum(net)
    by_step = ReportTable(
        title=f"By {view.step}",
        columns=[
            *text_columns(""), *money_columns(view.currency, "Money in", "Money out", "Net cash flow", "Cumulative"),
        ],
        rows=[
            amounts(view.name_at(place), span, (came_in[place], went_out[place], net[place]), money(together[place]))
            for place, span in enumerate(view.spans)
        ],
    )  # fmt: skip
    if len(view.spans) > 1:
        by_step.rows.append(amounts("Together", view.whole, whole, money(together[-1]), is_sum=True))
    charts = [
        _seen_as(view, f"By {view.step}", "columns", series("Money in", came_in), series("Money out", went_out)),
        _seen_as(view, "Net cash flow", "columns", series("Net cash flow", net), is_signed=True),
        _seen_as(view, "Cumulative", "lines", series("Cumulative net cash flow", together)),
    ]
    tables = [by_step, table, in_time]
    if view.compared is not None:
        [gained], [lost] = moved(view, accounts, [view.compared])
        beside, chart = _comparison(
            view, view.compared,
            _Beside("Money in", whole[0], gained, "everything", {"changes_of": inside, "direction": "in"}),
            _Beside("Money out", whole[1], lost, "everything", {"changes_of": inside, "direction": "out"}),
            _Beside("Net cash flow", whole[2], gained + lost, "everything", {"changes_of": inside}),
        )  # fmt: skip
        tables.insert(0, beside)
        charts.append(chart)
    _say_what_is_not_over(view)
    words = "Each entry counts with what it changed in all of these accounts together. So a transfer between them is"
    view.notes.note("movements", None, view.last, f"{words} neither money in nor money out.")
    names = ", ".join(one.name for one in accounts) if len(accounts) <= LARGEST_ONES else f"{len(accounts)} accounts"
    view.notes.note("accounts", None, view.last, f"Cash means here: {names or 'no account'}.")
    return finished(
        view, "Cash flow",
        [
            figure("Money in", whole[0]),
            figure("Money out", whole[1]),
            figure("Net cash flow", whole[2]),
            figure(start, ends[0]),
            figure(end, ends[-1]),
        ],
        charts, tables,
    )  # fmt: skip


def years(view: View) -> Report:
    """Whole years beside each other, except for the last one if it is not over yet."""
    first = min(view.first.year, view.last.year - 1)
    if view.last.year - first >= MOST_YEARS:
        first = view.last.year - MOST_YEARS + 1
        view.notes.note("years", None, view.last, f"Only the last {MOST_YEARS} years are shown.")
    spans = spans_of(date(first, 1, 1), view.last, "year")
    view.first = spans[0].first
    if spans[-1].last < date(view.last.year, 12, 31):
        words = f"The numbers of {view.last.year} end on {shown(view.last)}. The other years are complete."
        view.notes.note("end", None, view.last, words)
    last = len(spans) - 1
    rows: list[ReportRow] = []
    totals: dict[str, list[int]] = {}

    def with_change(cells: list[Cell], amounts: Sequence[int]) -> list[Cell]:
        change = amounts[-1] - amounts[-2]
        return [*cells, money(change), cell(change_in_percent(amounts[-2], amounts[-1]))]

    for kind, title in (("income", "Income"), ("expense", "Expenses")):
        sums = of_categories(view, kind, spans)  # type: ignore[arg-type]
        totals[kind] = [sums.total(place) for place in range(len(spans))]
        whole = [cell(title), *(_of(view, sums, span, place) for place, span in enumerate(spans))]
        rows.append(ReportRow(cells=with_change(whole, totals[kind]), is_sum=True))
        for row, own in _rows_by_category(view, sums, spans, last):
            row.level += 1
            row.cells = with_change(row.cells, [sums.total(place, own) for place in range(len(spans))])
            rows.append(row)
    saved = [own - spent for own, spent in zip(totals["income"], totals["expense"], strict=True)]
    rows.append(ReportRow(cells=with_change([cell("Net income"), *(money(one) for one in saved)], saved), is_sum=True))
    if view.chosen is None:
        values = Values(view, view.accounts, [span.last for span in spans])
        ends = [values.total(place) for place in range(len(spans))]
        whole = [cell("Net worth at the end")]
        whole += [money(one, is_estimate=values.is_estimate(place)) for place, one in enumerate(ends)]
        rows.append(ReportRow(cells=with_change(whole, ends), is_sum=True))
    return finished(
        view, "Comparison of years", [],
        [Chart(
            title="Income and expenses", kind="columns", currency=view.currency, labels=[span.name for span in spans],
            series=[
                series("Income", totals["income"]),
                series("Expenses", totals["expense"]),
            ],
        )],
        [ReportTable(title="Year by year", rows=rows, columns=[
            *text_columns(""),
            *money_columns(view.currency, *(span.name for span in spans), f"Change to {spans[-1].name}"),
            Column(title="In percent", kind="percent"),
        ])],
    )  # fmt: skip
