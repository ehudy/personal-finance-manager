"""Reports on investments. Their numbers come from the same calculations as the pages about investments."""

from collections import Counter
from collections.abc import Sequence

from pfm.db.models import Account, Security
from pfm.fields import to_minor
from pfm.investments.performance import Return, Sale, SecurityEarnings, list_sales, read_performance
from pfm.investments.portfolio import Holding, read_portfolio
from pfm.reports.periods import shown
from pfm.reports.report import (
    EMPTY,
    Chart,
    Column,
    Figure,
    Report,
    ReportRow,
    ReportTable,
    Series,
    cell,
    figure,
    money,
    money_columns,
    series,
    text_columns,
)
from pfm.reports.values import Values
from pfm.reports.view import View
from pfm.reports.worth import finished, page_of


def _added(texts: Sequence[str | None]) -> int | None:
    """Unknown if one of them is unknown."""
    known = [to_minor(one) for one in texts if one is not None]
    return sum(known) if len(known) == len(texts) else None


def _less(one: str | None, other: str | None) -> int | None:
    return None if one is None or other is None else to_minor(one) - to_minor(other)


def _with_securities(view: View) -> dict[int, Account]:
    return {one.id: one for one in view.accounts if one.holdings_ledger_id is not None}


def _securities(view: View) -> dict[int, Security]:
    return {one.id: one for one in view.session.query(Security)}


def portfolio(view: View) -> Report:
    accounts = _with_securities(view)
    values = Values(view, list(accounts.values()), [view.before, *(span.last for span in view.spans)])

    def over_time(*, is_cash: bool) -> list[int]:
        return [
            sum(
                part.value
                for one in values.on(place).values()
                for part in one.parts
                if (part.security_id is None) == is_cash
            )
            for place in range(1, len(values.days))
        ]

    cash, invested = over_time(is_cash=True), over_time(is_cash=False)
    totals = [own + other for own, other in zip(cash, invested, strict=True)]
    everything = read_performance(view.session, view.wish.date_from, view.last).returns
    returns = [one for one in everything if one.account_id in accounts]
    if len(returns) > 1 and len(returns) == len(everything) - 1:
        returns.append(everything[-1])  # all of them together
    for one in returns:
        for words in one.missing:
            view.missing.note(words, None, view.last, words)
        for words in one.notes:
            view.notes.note(words, None, view.last, words)
    estimates = [values.is_estimate(place) for place in range(1, len(values.days))]
    figures = [figure(f"Value on {shown(view.last)}", totals[-1], is_estimate=estimates[-1])]
    if returns and (len(returns) == 1 or returns[-1].account_id is None):
        whole = returns[-1]
        yearly = whole.annual_return is not None
        name, rate = ("Return a year", whole.annual_return) if yearly else ("Return in this time", whole.period_return)
        figures += [
            figure("Paid in, less withdrawals", _less(whole.deposits, whole.withdrawals)),
            figure("Gain", whole.gain),
            Figure(name=name, kind="percent", text=rate),
        ]
    chart = Chart(
        title="Value of the investments", kind="lines", currency=view.currency,
        labels=[span.name for span in view.spans],
        series=[series("Together", totals), series("Securities", invested), series("Cash", cash)],
    )  # fmt: skip
    history = ReportTable(
        title="Over time",
        columns=[*text_columns("At the end of"), *money_columns(view.currency, "Cash", "Securities", "Together")],
        rows=[
            ReportRow(
                cells=[
                    cell(span.name),
                    money(own),
                    money(other, is_estimate=is_estimate),
                    money(total, is_estimate=is_estimate),
                ]
            )
            for span, own, other, total, is_estimate in zip(view.spans, cash, invested, totals, estimates, strict=True)
        ],
    )
    held = [one for one in read_portfolio(view.session, view.last).holdings if one.account_id in accounts]
    tables = [_performance(view, accounts, returns), _held(view, accounts, held), history]
    return finished(view, "Investments", figures, [chart], tables)


def _performance(view: View, accounts: dict[int, Account], returns: Sequence[Return]) -> ReportTable:
    def row(one: Return) -> ReportRow:
        name = "Together" if one.account_id is None else accounts[one.account_id].name
        # There is no yearly return for a short time, which is different from an unknown one.
        yearly = "" if one.annual_return is None and one.period_return is not None else one.annual_return
        texts = (
            name, one.start_value, one.deposits, one.withdrawals, one.end_value, one.gain, one.period_return, yearly
        )  # fmt: skip
        return ReportRow(is_sum=one.account_id is None, cells=[cell(text) for text in texts])

    return ReportTable(title="Performance", rows=[row(one) for one in returns], columns=[
        *text_columns("Account"),
        *money_columns(view.currency, "At the beginning", "Paid in", "Withdrawn", "At the end", "Gain"),
        Column(title="Return", kind="percent"), Column(title="A year", kind="percent"),
    ])  # fmt: skip


def _held(view: View, accounts: dict[int, Account], holdings: Sequence[Holding]) -> ReportTable:
    securities = _securities(view)

    def row(one: Holding) -> ReportRow:
        account, price_date = accounts[one.account_id], None if one.price_date is None else one.price_date.isoformat()
        gain = None if one.in_base is None else one.in_base.gain
        return ReportRow(currency=one.currency_code, cells=[
            cell(securities[one.security_id].name), cell(account.name, link=page_of(account)), cell(one.quantity),
            cell(one.price), cell(price_date), cell(one.cost), cell(one.value), cell(one.value_in_base), cell(gain),
        ])  # fmt: skip

    ordered = sorted(holdings, key=lambda one: (accounts[one.account_id].name, securities[one.security_id].name))
    return ReportTable(title=f"Holdings on {shown(view.last)}", rows=[row(one) for one in ordered], columns=[
        *text_columns("Security", "Account"), Column(title="Quantity", kind="number"),
        Column(title="Price", kind="number"), Column(title="Date of price", kind="date"),
        *money_columns(None, "Cost", "Worth"), *money_columns(view.currency, "Value", "Gain"),
    ])  # fmt: skip


_EARNED = (
    ("realized", "Realized gains"), ("unrealized", "Unrealized gains"), ("dividends", "Dividends"),
    ("interest", "Interest"), ("fees", "Fees"), ("tax_withheld", "Tax withheld"),
)  # fmt: skip


def gains(view: View) -> Report:
    accounts, securities = _with_securities(view), _securities(view)
    every = read_performance(view.session, view.wish.date_from, view.last).securities
    found = sorted(
        (one for one in every if one.account_id in accounts),
        key=lambda one: (
            accounts[one.account_id].name, securities[one.security_id].name if one.security_id else "\uffff"
        ),
    )  # fmt: skip

    def total(name: str) -> int | None:
        return _added([getattr(one.in_base, name) for one in found])

    def row(one: SecurityEarnings) -> ReportRow:
        account = accounts[one.account_id]
        name = securities[one.security_id].name if one.security_id else "Interest and fees of the account"
        earned = [cell(getattr(one.in_base, part)) for part, _ in _EARNED]
        return ReportRow(cells=[cell(name), cell(account.name, link=page_of(account)), *earned])

    rows, totals = [row(one) for one in found], {name: total(name) for name, _ in _EARNED}
    if found:
        rows.append(ReportRow(cells=[cell("Together"), EMPTY, *map(money, totals.values())], is_sum=True))
    if None in totals.values():
        missing = read_portfolio(view.session, view.last).missing
        for words in missing or ["An exchange rate is missing for an entry about a security."]:
            view.missing.note(words, None, view.last, words)
    words = f"Unrealized gains are those of everything that was held on {shown(view.last)}, since it was bought."
    view.notes.note("unrealized", None, view.last, words)
    in_accounts = Counter(one.security_id for one in found)
    of_securities = [(one.in_base, one.account_id, one.security_id) for one in found if one.security_id]
    chart = Chart(
        title="Gains by security", kind="bars", currency=view.currency,
        labels=[
            securities[number].name if in_accounts[number] == 1 else f"{securities[number].name}, {accounts[own].name}"
            for _, own, number in of_securities
        ],
        series=[
            Series(name="Realized", amounts=[one.realized for one, _, _ in of_securities]),
            Series(name="Unrealized", amounts=[one.unrealized for one, _, _ in of_securities]),
        ],
    )  # fmt: skip
    tax, dividends = totals["tax_withheld"], totals["dividends"]
    return finished(
        view, "Gains and losses",
        [
            figure("Realized gains", totals["realized"]), figure("Unrealized gains", totals["unrealized"]),
            figure("Dividends after tax", None if tax is None or dividends is None else dividends - tax),
        ],
        [chart] if of_securities else [],
        [
            ReportTable(title="By security", rows=rows, columns=[
                *text_columns("Security", "Account"), *money_columns(view.currency, *(title for _, title in _EARNED)),
            ]),
            _sales(view, accounts, [
                one for one in list_sales(view.session, view.wish.date_from, view.last) if one.account_id in accounts
            ]),
        ],
    )  # fmt: skip


def _sales(view: View, accounts: dict[int, Account], sales: Sequence[Sale]) -> ReportTable:
    """These are what the realized gains consist of."""
    securities = _securities(view)

    def row(one: Sale) -> ReportRow:
        account, security = accounts[one.account_id], securities[one.security_id]
        texts = (
            one.quantity, one.cost, one.proceeds, one.gain, one.price_effect, one.currency_effect, one.gain_in_base
        )  # fmt: skip
        names = [cell(one.date.isoformat()), cell(security.name), cell(account.name, link=page_of(account))]
        return ReportRow(currency=security.currency_code, cells=[*names, *map(cell, texts)])

    rows = [row(one) for one in sales]
    if rows:
        sums = [
            _added([getattr(one, name) for one in sales])
            for name in ("price_effect", "currency_effect", "gain_in_base")
        ]  # fmt: skip
        rows.append(ReportRow(cells=[cell("Together"), *([EMPTY] * 6), *map(money, sums)], is_sum=True))
    return ReportTable(title="Sales", rows=rows, columns=[
        Column(title="Date", kind="date"), *text_columns("Security", "Account"),
        Column(title="Quantity", kind="number"), *money_columns(None, "Cost", "Proceeds", "Gain"),
        *money_columns(view.currency, "By the price", "By exchange rates", "Realized gain"),
    ])  # fmt: skip
