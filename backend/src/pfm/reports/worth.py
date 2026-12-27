"""Reports on what everything is worth: net worth over time, the balances of all accounts, and the allocation."""

from collections import defaultdict
from collections.abc import Callable, Iterable

from pfm.db.models import Account, Security
from pfm.reports.periods import shown
from pfm.reports.report import (
    EMPTY,
    Chart,
    Column,
    Figure,
    Report,
    ReportRow,
    ReportTable,
    cell,
    figure,
    money,
    money_columns,
    series,
    shares,
    text_columns,
)
from pfm.reports.sums import changes, without_rate
from pfm.reports.values import Part, Values
from pfm.reports.view import View

SECURITY_TYPES = {
    "stock": "Stocks", "bond": "Bonds", "etf": "Exchange-traded funds", "mutual_fund": "Mutual funds",
    "other": "Other securities",
}  # fmt: skip


def finished(view: View, title: str, figures: list[Figure], charts: list[Chart], tables: list[ReportTable]) -> Report:
    return Report(
        title=title, period=view.period, currency=view.currency, choices=view.choices(),
        figures=figures, charts=charts, tables=tables,
        missing=view.missing.words(), notes=view.notes.words(),
    )  # fmt: skip


def page_of(account: Account) -> str:
    return f"/accounts/{account.id}"


def explained(view: View, values: Values, title: str, start: str, end: str) -> ReportTable:
    """How one sum became the other. The two sums come from the balances, and all that is between them from the entries.

    `values` begins with the day before the time of the report, and ends with its last day.
    """
    last, accounts = len(values.days) - 1, values.accounts
    inside = [one.id for one in accounts]
    rows = [ReportRow(cells=[cell(start), money(values.total(0), is_estimate=values.is_estimate(0))], is_sum=True)]
    groups = changes(view, accounts, [view.whole])
    for group in groups:
        lines = view.lines(group.key, view.whole, changes_of=inside)
        rows.append(ReportRow(cells=[cell(group.name), money(group.amounts[0], lines=lines)], level=1))
    first_day, last_day = values.on(0).values(), values.on(last).values()
    price_effect = sum(one.price_effect for one in last_day) - sum(one.price_effect for one in first_day)
    currency_effect = sum(one.currency_effect for one in last_day) - sum(one.currency_effect for one in first_day)
    for name, amount in (("Change of prices", price_effect), ("Change of exchange rates", currency_effect)):
        if amount:
            rows.append(ReportRow(cells=[cell(name), money(amount)], level=1))
    whole = money(values.total(last), is_estimate=values.is_estimate(last))
    rows.append(ReportRow(cells=[cell(end), whole], is_sum=True))
    if not (values.is_complete(0) and values.is_complete(last)):
        words = "An account has no exchange rate on the first or the last day, so its change cannot be explained."
        view.missing.note("explanation", None, view.last, words)
    elif values.total(0) + sum(group.amounts[0] for group in groups) + price_effect + currency_effect != values.total(
        last
    ):
        words = "The changes do not add up. Check all data in the settings."
        view.missing.note("explanation", None, view.last, words)
    unknown = without_rate(view, accounts, view.last)
    if unknown:
        words = (
            "One entry has no exchange rate. What it"
            if unknown == 1
            else f"{unknown} entries have no exchange rate. What they"
        )
        words += " changed is a part of the line “Change of exchange rates”."
        view.notes.note("unknown", None, view.last, words)
    return ReportTable(
        title=title, columns=[*text_columns(""), *money_columns(view.currency, "Amount")],
        rows=rows,
    )  # fmt: skip


def net_worth(view: View) -> Report:
    values = Values(view, view.accounts, [view.before, *(span.last for span in view.spans)])
    places = range(1, len(values.days))
    assets, debts = ([values.total(place, one) for place in places] for one in ("asset", "liability"))
    totals = [values.total(place) for place in range(len(values.days))]
    now, change = totals[-1], totals[-1] - totals[0]
    over_time = ReportTable(
        title="Over time",
        columns=[
            *text_columns("At the end of"),
            *money_columns(view.currency, "Assets", "Debts", "Net worth", "Change"),
        ],
        rows=[
            ReportRow(cells=[
                cell(span.name), money(own, is_estimate=values.is_estimate(place, "asset")), money(owed),
                money(total, is_estimate=values.is_estimate(place)), money(total - before),
            ])
            for place, span, own, owed, total, before in zip(
                places, view.spans, assets, debts, totals[1:], totals, strict=False
            )
        ],
    )  # fmt: skip
    accounts = []
    worths = values.on(len(view.spans))
    for type_, own in view.by_type(view.accounts):
        known = [(one, worths[one.id]) for one in own if worths[one.id].value != 0]
        if known:
            total = sum(worth.value or 0 for _, worth in known)
            is_estimate = any(worth.is_estimate for _, worth in known)
            accounts.append(ReportRow(cells=[cell(type_.name), money(total, is_estimate=is_estimate)], is_sum=True))
            accounts += [
                ReportRow(
                    cells=[cell(one.name, link=page_of(one)), money(worth.value, is_estimate=worth.is_estimate)],
                    level=1,
                )
                for one, worth in known
            ]
    ends = (f"Net worth on {shown(view.before)}", f"Net worth on {shown(view.last)}")
    labels = [span.name for span in view.spans]
    return finished(
        view, "Net worth",
        [
            figure("Net worth", now, is_estimate=values.is_estimate(places[-1])),
            figure("Assets", assets[-1], is_estimate=values.is_estimate(places[-1], "asset")),
            figure("Debts", debts[-1]),
            figure(f"Change since {shown(view.before)}", change),
        ],
        [Chart(title="Net worth", kind="lines", currency=view.currency, labels=labels, series=[
            series("Net worth", totals[1:]),
            series("Assets", assets),
            series("Debts", debts),
        ])],
        [
            explained(view, values, "What changed it", *ends),
            over_time,
            ReportTable(title=f"Accounts on {shown(view.last)}", rows=accounts, columns=[
                *text_columns("Account"), *money_columns(view.currency, "Value"),
            ]),
        ],
    )  # fmt: skip


def balances(view: View) -> Report:
    values = Values(view, view.accounts, [view.before, view.last])
    before, after = values.on(0), values.on(1)
    rows: list[ReportRow] = []
    for type_, accounts in view.by_type(view.accounts):
        own_rows = []
        for one in accounts:
            old, new = before[one.id], after[one.id]
            if view.wish.currency is not None and not new.parts and not old.parts:
                continue
            if not old.own and not new.own and new.own is not None and one.is_archived:
                continue
            change = None if old.own is None or new.own is None else new.own - old.own
            is_cash = one.holdings_ledger_id is None
            behind = {"accounts": [one.id], "currency": one.currency_code}
            changed = view.lines("account", view.whole, **behind) if is_cash else None
            since_ever = view.lines("account", view.whole, **behind | {"date_from": None}) if is_cash else None
            cells = [
                cell(one.name, link=page_of(one)), cell(one.currency_code), money(old.own, is_estimate=old.is_estimate),
                money(change, lines=changed), money(new.own, lines=since_ever, is_estimate=new.is_estimate),
                money(new.value, is_estimate=new.is_estimate),
            ]  # fmt: skip
            own_rows.append(ReportRow(cells=cells, level=1, currency=one.currency_code))
            if not is_cash:
                own_rows += [
                    ReportRow(
                        cells=[
                            cell(_security(view, part)), cell(part.currency), EMPTY,
                            EMPTY, money(part.amount, is_estimate=part.is_estimate),
                            money(part.value, is_estimate=part.is_estimate),
                        ],
                        level=2, currency=part.currency,
                    )
                    for part in new.parts if part.amount
                ]  # fmt: skip
        if own_rows:
            total = sum(after[one.id].value or 0 for one in accounts)
            value = money(total, is_estimate=any(after[one.id].is_estimate for one in accounts))
            rows.append(ReportRow(cells=[cell(type_.name), EMPTY, EMPTY, EMPTY, EMPTY, value], is_sum=True))
            rows += own_rows
    is_estimate = values.is_estimate(1)
    everything = money(values.total(1), is_estimate=is_estimate)
    rows.append(ReportRow(cells=[cell("Net worth"), EMPTY, EMPTY, EMPTY, EMPTY, everything], is_sum=True))
    parts = [part for one in after.values() for part in one.parts if part.amount]
    own_amounts: defaultdict[str, int] = defaultdict(int)
    in_total: defaultdict[str, int] = defaultdict(int)
    for part in parts:
        own_amounts[part.currency] += part.amount
        in_total[part.currency] += part.value
    order, estimated = (
        sorted(in_total, key=lambda one: -in_total[one]),
        {one.currency for one in parts if one.is_estimate},
    )
    currencies = [
        ReportRow(
            cells=[
                cell(one),
                money(own_amounts[one], is_estimate=one in estimated),
                money(in_total[one], is_estimate=one in estimated),
                cell(share),
            ],
            currency=one,
        )
        for one, share in zip(order, shares([in_total[one] for one in order]), strict=True)
    ]
    if order:
        whole = [cell("Net worth"), EMPTY, money(sum(in_total.values()), is_estimate=is_estimate), EMPTY]
        currencies.append(ReportRow(cells=whole, is_sum=True))
    return finished(
        view, "Balances of accounts",
        [
            figure("Net worth", values.total(1), is_estimate=is_estimate),
            figure("Assets", values.total(1, "asset"), is_estimate=values.is_estimate(1, "asset")),
            figure("Debts", values.total(1, "liability")),
        ],
        [],
        [
            ReportTable(title="By account", rows=rows, columns=[
                *text_columns("Account", "Currency"),
                *money_columns(None, f"On {shown(view.before)}", "Change", f"On {shown(view.last)}"),
                *money_columns(view.currency, "Value"),
            ]),
            ReportTable(title="By currency", rows=currencies, columns=[
                *text_columns("Currency"), *money_columns(None, "Amount"),
                *money_columns(view.currency, "Value"), Column(title="Share", kind="percent"),
            ]),
        ],
    )  # fmt: skip


def _security(view: View, part: Part) -> str:
    return "Cash" if part.security_id is None else view.session.get_one(Security, part.security_id).name


def _allocated(
    view: View, title: str, parts: Iterable[Part], key: Callable[[Part], str]
) -> tuple[ReportTable, Chart]:  # fmt: skip
    sums: defaultdict[str, int] = defaultdict(int)
    estimated = set()
    for part in parts:
        sums[key(part)] += part.value
        if part.is_estimate:
            estimated.add(key(part))
    names = sorted((one for one in sums if sums[one]), key=lambda one: (-sums[one], one))
    amounts = [sums[one] for one in names]
    rows = [
        ReportRow(cells=[cell(name), money(amount, is_estimate=name in estimated), cell(share)])
        for name, amount, share in zip(names, amounts, shares(amounts), strict=True)
    ]
    whole = money(sum(amounts), is_estimate=bool(estimated))
    rows.append(ReportRow(cells=[cell("Together"), whole, EMPTY], is_sum=True))
    table = ReportTable(title=title, rows=rows, columns=[
        *text_columns(""), *money_columns(view.currency, "Value"),
        Column(title="Share", kind="percent"),
    ])  # fmt: skip
    chart = Chart(title=title, kind="bars", currency=view.currency, labels=names, series=[
        series("Value", amounts)
    ])  # fmt: skip
    return table, chart


def allocation(view: View) -> Report:
    """Only of what the user owns. Debts are not a part of it."""
    accounts = [one for one in view.accounts if view.types[one.account_type_id].ledger_class == "asset"]
    values = Values(view, accounts, [view.last])
    parts = [part for one in values.on(0).values() for part in one.parts]
    kinds = {one.id: SECURITY_TYPES[one.security_type] for one in view.session.query(Security)}
    invested = [part for part in parts if part.account.holdings_ledger_id is not None]
    found = [
        _allocated(view, "By type of account", parts, lambda part: view.types[part.account.account_type_id].name),
        _allocated(view, "By currency", parts, lambda part: part.currency),
        _allocated(view, "Investments by type of security", invested,
                   lambda part: "Cash" if part.security_id is None else kinds[part.security_id]),
        _allocated(view, "By account", parts, lambda part: part.account.name),
    ]  # fmt: skip
    if not invested:
        del found[2]
    return finished(
        view, "Allocation of assets", [figure("Assets", values.total(0), is_estimate=values.is_estimate(0))],
        [chart for _, chart in found[:-1]], [table for table, _ in found],
    )  # fmt: skip
