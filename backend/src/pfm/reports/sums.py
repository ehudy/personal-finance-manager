"""Sums of entries by period. SQLite adds them up, and only the sums are read."""

import json
from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date
from typing import NamedTuple

from sqlalchemy import select, text

from pfm.db.models import Account, CategoryKind, Payee
from pfm.names import comparable
from pfm.reports.lines import INVESTING, OF_ACCOUNTS
from pfm.reports.periods import DAY, Span
from pfm.reports.view import View


class _Run(NamedTuple):
    """Spans that follow each other without a gap, so that one pass through the entries is enough for all of them."""

    begin: int  # the place of its first span
    spans: list[Span]

    @property
    def place(self) -> str:
        """The place of an entry by its date, as SQL. It halves the spans, so that few comparisons are needed."""

        def among(first: int, last: int) -> str:
            if first == last:
                return str(self.begin + first)
            middle = (first + last) // 2
            until = self.spans[middle].last.isoformat()
            return f"CASE WHEN p.txn_date <= '{until}' THEN {among(first, middle)} ELSE {among(middle + 1, last)} END"

        return among(0, len(self.spans) - 1)

    @property
    def days(self) -> dict[str, str]:
        return {"first": self.spans[0].first.isoformat(), "last": self.spans[-1].last.isoformat()}


def _runs(spans: Sequence[Span]) -> list[_Run]:
    found: list[_Run] = []
    for place, span in enumerate(spans):
        if found and found[-1].spans[-1].last + DAY == span.first:
            found[-1].spans.append(span)
        else:
            found.append(_Run(place, [span]))
    return found


def _value(view: View, values: dict[str, str]) -> tuple[str, str]:
    """What is added up, and the condition for it."""
    if view.wish.currency is None:
        return "p.base_amount_minor", ""
    values["currency"] = view.wish.currency
    return "p.amount_minor", "AND p.currency_code = :currency"


class OfCategories(NamedTuple):
    kind: CategoryKind
    amounts: dict[tuple[int, int], int]  # by category and place of the span. Without its subcategories

    def total(self, place: int, categories: Collection[int] | None = None) -> int:
        return sum(
            amount for (own, one), amount in self.amounts.items()
            if one == place and (categories is None or own in categories)
        )  # fmt: skip

    def used(self) -> set[int]:
        return {category for category, _ in self.amounts}

    def with_whole(self, count: int) -> OfCategories:
        """With one more place after these many: everything together."""
        whole = {(category, count): self._of_category(category) for category in self.used()}
        return OfCategories(self.kind, self.amounts | whole)

    def _of_category(self, category: int) -> int:
        return sum(amount for (own, _), amount in self.amounts.items() if own == category)


def of_categories(view: View, kind: CategoryKind, spans: Sequence[Span]) -> OfCategories:
    """Expenses or income, less refunds. Both are positive. Transfers and purchases of securities have no category."""
    values: dict[str, str] = {"kind": kind}
    value, conditions = "p.base_amount_minor" if view.wish.currency is None else "p.amount_minor", _chosen(view, values)
    rows = [
        row
        for run in _runs(spans)
        for row in view.session.execute(
            text(f"""
                SELECT c.id, {run.place} AS place, coalesce(sum({value}), 0) AS amount,
                       count(*) - count({value}) AS missing
                FROM active_postings p JOIN categories c ON c.ledger_account_id = p.ledger_account_id
                WHERE p.txn_date BETWEEN :first AND :last AND c.kind = :kind {conditions} GROUP BY 1, 2"""),  # noqa: S608
            values | run.days,
        )
    ]
    missing = sum(row.missing for row in rows)
    if missing:
        one, several = ("expense", "expenses") if kind == "expense" else ("income entry", "income entries")
        words = f"One {one} has" if missing == 1 else f"{missing} {several} have"
        end = "is not in the numbers" if missing == 1 else "are not in the numbers"
        view.missing.note("values", kind, view.last, f"{words} no exchange rate, and {end}.")
    sign = 1 if kind == "expense" else -1
    return OfCategories(kind, {(row.id, row.place): sign * row.amount for row in rows})


class Count(NamedTuple):
    """How many entries there are. One with several categories counts once in every sum."""

    of: dict[int, int]  # by category, or by main category with everything below it
    of_mains: dict[int, int]
    whole: int


def _chosen(view: View, values: dict[str, str]) -> str:
    """The conditions for the accounts and categories that the user chose. `c` is the category of a line."""
    conditions = ""
    if view.wish.accounts is not None:
        conditions += f" AND {OF_ACCOUNTS}"
        values["accounts"] = json.dumps(view.wish.accounts)
    if view.chosen is not None:
        conditions += " AND c.id IN (SELECT value FROM json_each(:categories))"
        values["categories"] = json.dumps(sorted(view.chosen))
    if view.wish.currency is not None:
        conditions += " AND p.currency_code = :currency"
        values["currency"] = view.wish.currency
    return conditions


def count_entries(view: View, kind: CategoryKind, span: Span) -> Count:
    values = {"kind": kind, "first": span.first.isoformat(), "last": span.last.isoformat()}
    conditions = _chosen(view, values)

    def counted(group: str) -> dict[int, int]:
        rows = view.session.execute(
            text(f"""
                SELECT {group} AS number, count(DISTINCT p.transaction_id) AS entries
                FROM active_postings p JOIN categories c ON c.ledger_account_id = p.ledger_account_id
                WHERE p.txn_date BETWEEN :first AND :last AND c.kind = :kind {conditions} GROUP BY 1"""),  # noqa: S608
            values,
        )
        return {row.number: row.entries for row in rows}

    return Count(counted("c.id"), counted("coalesce(c.parent_id, c.id)"), counted("0").get(0, 0))


class OfPayee(NamedTuple):
    number: int | None  # None for entries without a payee
    name: str
    income: list[int]  # one for each span
    expenses: list[int]
    entries: int  # in the first span


def of_payees(view: View, spans: Sequence[Span]) -> list[OfPayee]:
    """Income and expenses, less refunds, by payee. The same lines as in the reports about categories."""
    names: dict[int, str] = dict(view.session.execute(select(Payee.id, Payee.name)).all())
    wanted = view.wish.search and comparable(view.wish.search)
    found: dict[int, OfPayee] = {}
    missing = 0
    for place, span in enumerate(spans):
        values = {"first": span.first.isoformat(), "last": span.last.isoformat()}
        conditions = _chosen(view, values)
        value = "p.base_amount_minor" if view.wish.currency is None else "p.amount_minor"
        rows = view.session.execute(
            text(f"""
                SELECT coalesce(p.payee_id, 0) AS payee, count(DISTINCT p.transaction_id) AS entries,
                       coalesce(-sum({value}) FILTER (WHERE c.kind = 'income'), 0) AS income,
                       coalesce(sum({value}) FILTER (WHERE c.kind = 'expense'), 0) AS expenses,
                       count(*) - count({value}) AS missing
                FROM active_postings p JOIN categories c ON c.ledger_account_id = p.ledger_account_id
                WHERE p.txn_date BETWEEN :first AND :last {conditions} GROUP BY 1"""),  # noqa: S608
            values,
        )
        for row in rows:
            name = names.get(row.payee, "")
            if wanted and wanted not in comparable(name):
                continue
            nothing = [0] * len(spans)
            own = found.get(row.payee) or OfPayee(row.payee or None, name, nothing, list(nothing), 0)
            own.income[place], own.expenses[place] = row.income, row.expenses
            found[row.payee] = own._replace(entries=row.entries) if place == 0 else own
            missing += row.missing
    if missing:
        words = "One entry has no exchange rate, and is" if missing == 1 else f"{missing} entries have no rate, and are"
        view.missing.note("values", "payees", view.last, f"{words} not in the numbers.")
    return list(found.values())


def ledgers_of(accounts: Collection[Account]) -> set[int]:
    return {
        number for one in accounts for number in (one.ledger_account_id, one.holdings_ledger_id) if number is not None
    }


def _from_outside(view: View, accounts: Sequence[Account], spans: Sequence[Span]) -> dict[int, defaultdict[int, int]]:
    """Why the balances of some accounts changed: the other lines of all entries that touch them.

    By ledger account and place of the span. What comes in is positive. Every entry adds up to zero, so all of these
    together are exactly the change of the balances. Transfers between the accounts are not among them.
    """
    values = {"inside": json.dumps(sorted(ledgers_of(accounts)))}
    value, condition = _value(view, values)
    found: dict[int, defaultdict[int, int]] = {}
    for run in _runs(spans):
        rows = view.session.execute(
            text(f"""
                WITH inside AS (SELECT value AS id FROM json_each(:inside))
                SELECT p.ledger_account_id AS ledger, {run.place} AS place, -coalesce(sum({value}), 0) AS amount
                FROM active_postings p
                WHERE p.txn_date BETWEEN :first AND :last {condition}
                  AND p.ledger_account_id NOT IN (SELECT id FROM inside)
                  AND EXISTS (SELECT 1 FROM postings own
                    WHERE own.transaction_id = p.transaction_id AND own.ledger_account_id IN (SELECT id FROM inside))
                GROUP BY 1, 2"""),  # noqa: S608
            values | run.days,
        )
        for row in rows:
            found.setdefault(row.ledger, defaultdict(int))[row.place] = row.amount
    return found


class Moved(NamedTuple):
    """What came into some accounts and what left them, one amount for each span. What left is negative."""

    came_in: list[int]
    went_out: list[int]


def moved(view: View, accounts: Sequence[Account], spans: Sequence[Span]) -> Moved:
    """Every entry counts with what it changed in all of these accounts together.

    So a transfer between two of them is neither, and of a salary only the part that arrives comes in.
    """
    values = {"inside": json.dumps(sorted(ledgers_of(accounts)))}
    value, condition = _value(view, values)
    came_in, went_out = [0] * len(spans), [0] * len(spans)
    for run in _runs(spans):
        rows = view.session.execute(
            text(f"""
                WITH inside AS (SELECT value AS id FROM json_each(:inside)),
                changed AS (
                  SELECT {run.place} AS place, -coalesce(sum({value}), 0) AS amount FROM active_postings p
                  WHERE p.txn_date BETWEEN :first AND :last {condition}
                    AND p.ledger_account_id NOT IN (SELECT id FROM inside)
                    AND EXISTS (SELECT 1 FROM postings own WHERE own.transaction_id = p.transaction_id
                      AND own.ledger_account_id IN (SELECT id FROM inside))
                  GROUP BY p.transaction_id)
                SELECT place, coalesce(sum(amount) FILTER (WHERE amount > 0), 0) AS came_in,
                       coalesce(sum(amount) FILTER (WHERE amount < 0), 0) AS went_out FROM changed GROUP BY 1"""),  # noqa: S608
            values | run.days,
        )
        for row in rows:
            came_in[row.place], went_out[row.place] = row.came_in, row.went_out
    return Moved(came_in, went_out)


def without_rate(view: View, accounts: Sequence[Account], until: date) -> int:
    """How many entries of these accounts have no value in the base currency."""
    if view.wish.currency is not None:
        return 0
    query = """SELECT count(DISTINCT transaction_id) FROM active_postings WHERE base_amount_minor IS NULL
        AND txn_date <= :until AND ledger_account_id IN (SELECT value FROM json_each(:inside))"""
    values = {"until": until.isoformat(), "inside": json.dumps(sorted(ledgers_of(accounts)))}
    return view.session.scalar(text(query), values) or 0


class Group(NamedTuple):
    key: str  # as in LinesWanted.kind
    name: str
    amounts: list[int]  # one for each span


_NAMES = {
    "opening_balances": "Opening balances of accounts",
    "income": "Income",
    "expense": "Expenses",
    "dividends": "Dividends",
    "tax_withheld": "Tax withheld",
    "realized_gains": "Gains and losses of sales",
    "valuation_changes": "Growth of stated values",
    "share_movements": "Shares added or removed",
    "investments": "Investments",
    "reconciliation_adjustments": "Reconciliation adjustments",
    "currency_exchange": "Exchanged for other currencies",
}


def changes(view: View, accounts: Sequence[Account], spans: Sequence[Span]) -> list[Group]:
    """Why the balances of some accounts changed, by what it was. What comes in is positive.

    Dividends and gains are shown on their own, unless securities are also bought for accounts that are not among them.
    """
    inside, amounts = {one.id for one in accounts}, _from_outside(view, accounts, spans)
    investing_together = any(one.holdings_ledger_id and one.id not in inside for one in view.all_accounts)
    keys: dict[int, str] = {}
    for number, role, code in view.session.execute(text("SELECT id, role, system_code FROM ledger_accounts")):
        if role == "holdings" or (investing_together and code in INVESTING):
            keys[number] = "investments"
        elif role == "system":
            keys[number] = code
    for category in view.categories.values():
        keys[category.ledger_account_id] = category.kind
    for account in view.all_accounts:
        is_investment = account.holdings_ledger_id is not None
        keys[account.ledger_account_id] = "investments" if is_investment else f"type:{account.account_type_id}"
    names = _NAMES | {f"type:{one.id}": f"Transfers: {one.name}" for one in view.types.values()}
    totals: dict[str, list[int]] = {}
    for ledger, own in amounts.items():
        total = totals.setdefault(keys[ledger], [0] * len(spans))
        for place, amount in own.items():
            total[place] += amount
    order = list(names)
    return [
        Group(key, names[key], totals[key]) for key in sorted(totals, key=order.index) if any(totals[key])
    ]  # fmt: skip


def balances_on(
    view: View, accounts: Sequence[Account], days: Sequence[date]
) -> list[dict[tuple[int, str], tuple[int, int]]]:
    """At the end of each of these days, in their order: by ledger account and currency, the balance and its value.

    The value is the sum of what each entry was worth in the base currency on its own day.
    """
    spans = [
        Span(date.min if place == 0 else days[place - 1] + DAY, day, "") for place, day in enumerate(days)
    ]  # fmt: skip
    [run] = _runs(spans)
    rows = view.session.execute(
        text(f"""
            SELECT {run.place} AS place, p.ledger_account_id AS ledger, p.currency_code AS currency,
                   sum(p.amount_minor) AS amount, coalesce(sum(p.base_amount_minor), 0) AS base
            FROM active_postings p
            WHERE p.ledger_account_id IN (SELECT value FROM json_each(:inside)) AND p.txn_date <= :last
            GROUP BY 1, 2, 3"""),  # noqa: S608
        {"last": run.days["last"], "inside": json.dumps(sorted(ledgers_of(accounts)))},
    )
    changes: list[list[tuple[tuple[int, str], int, int]]] = [[] for _ in days]
    for row in rows:
        changes[row.place].append(((row.ledger, row.currency), row.amount, row.base))
    found: list[dict[tuple[int, str], tuple[int, int]]] = []
    now: dict[tuple[int, str], tuple[int, int]] = {}
    for own in changes:
        now = dict(now)
        for key, amount, base in own:
            before = now.get(key, (0, 0))
            now[key] = before[0] + amount, before[1] + base
        found.append(now)
    return found
