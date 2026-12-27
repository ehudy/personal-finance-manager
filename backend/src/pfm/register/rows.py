"""Reading a register: its rows, their order, and the balance after each of them.

A row is one line of a transaction. SQLite adds up the balances, searches and sorts, and returns only the rows
that are shown (decision A40). A balance never depends on what is shown or how it is sorted.

Whatever the user typed is always a value, and never a part of a statement.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import Row, select, text
from sqlalchemy.orm import Session, selectinload

from pfm import ledger
from pfm.currencies import RateBook, RateDetails, actual_rate
from pfm.db.models import Account, AssetValuation, Category, Payee, Posting, Transaction
from pfm.editing import find
from pfm.fields import CalendarDate, Fields, MoneyText, RecordId, to_minor, to_text
from pfm.investments.details import TradeDetails, trade_details
from pfm.names import comparable
from pfm.preferences import read_preferences
from pfm.register.search import Conditions, Names, add_search

Column = Literal[
    "date", "account", "reference", "payee", "category", "transfer_account", "comment", "outgoing", "incoming",
    "clear_status",
]  # fmt: skip


class View(Fields):
    """What the user wants to see. Without anything, it is everything in its natural order."""

    search: str = Field("", max_length=200)
    date_from: CalendarDate | None = None
    date_to: CalendarDate | None = None
    payee_id: RecordId | None = None
    category_id: RecordId | None = None  # a main category includes its subcategories
    account_id: RecordId | None = None  # an account that takes part in the transaction
    amount_from: MoneyText | None = None
    amount_to: MoneyText | None = None
    direction: Literal["incoming", "outgoing"] | None = None
    rate_is_missing: bool = False  # only entries whose value in the base currency is unknown
    clear_status: Literal["none", "cleared", "reconciled"] | None = None
    unreconciled_until: CalendarDate | None = None  # everything that can still be on a statement with this end
    reconciliation_id: RecordId | None = None  # the entries of a completed statement
    sort: Column | None = None  # without it, the usual order of these rows
    descending: bool = False  # without a column, the usual order the other way around


class Page(View):
    """A part of the rows: around a transaction if it is among them, or else from a certain row, or the last ones."""

    around: RecordId | None = None
    offset: int | None = Field(None, ge=0, le=2**63 - 1)
    limit: int = Field(100, ge=1, le=500)


class LineDetails(BaseModel):
    """One of both: a category, or another account. Neither, if it adjusts the balance after a reconciliation."""

    category_id: int | None
    account_id: int | None
    is_adjustment: bool = False
    amount: str
    other_amount: str | None  # in the currency of the other account, if that is a different one
    comment: str | None


class RowDetails(BaseModel):
    """What comes into the account is positive, and what goes out is negative."""

    id: int
    transaction_id: int
    version: int
    kind: str
    date: date
    reference: str | None
    payee_id: int | None
    payee: str | None
    comment: str | None  # of the whole transaction. A line can have its own
    currency_code: str
    amount: str
    balance: str | None
    rate: RateDetails | None  # what the row shows: of an exchange, a foreign purchase, or the value of the entry
    rate_is_missing: bool  # so the value in the base currency is unknown
    recorded_rate: RateDetails | None  # the one from which that value was calculated, if it needed one
    original_currency: str | None  # of a purchase that the bank converted
    original_amount: str | None
    clear_status: str
    deleted_at: str | None
    # The whole transaction, as seen from the account in which it was entered.
    entered_in: int | None  # None for a split of a security, which belongs to no account
    total: str
    lines: list[LineDetails]
    line: int | None  # which of them this row is, or None if it belongs to the account in which it was entered
    trade: TradeDetails | None  # an investment transaction has these instead of lines
    stated_value: str | None  # what a valuation says. Its amount is only the growth that follows from it


class Rows(BaseModel):
    count: int  # of all rows that were found
    sum: str | None  # of all rows that were found, if they have the same currency
    offset: int
    rows: list[RowDetails]
    recycle_bin: str | None  # what exactly is in it, if these are its rows. Emptying it needs this


_IN_TIME = ("txn_date", "day_seq", "transaction_id", "line_no")


@dataclass(frozen=True)
class Source:
    """Where rows come from."""

    origin: str
    balance: str = "NULL"
    ledger: int | None = None
    account: int | None = None  # whose register it is, if that also contains transactions without any cash
    currency: str | None = None  # of the balances
    usual_order: tuple[str, ...] = _IN_TIME
    is_latest_first: bool = False


# One row for each transaction, as seen from the account in which it was entered.
EVERYTHING = Source("active_postings WHERE line_no = 1", is_latest_first=True)
# A transaction without a line here still has a row: a split of a security, or a purchase that another account pays.
_WITHOUT_LINE = """coalesce(p.id, -t.id) AS id, t.id AS transaction_id, coalesce(p.line_no, 0) AS line_no,
    p.ledger_account_id, p.currency_code, coalesce(p.amount_minor, 0) AS amount_minor,
    CASE WHEN p.id IS NULL THEN 0 ELSE p.base_amount_minor END AS base_amount_minor, p.memo,
    coalesce(p.clear_status, 'none') AS clear_status, t.txn_date, t.day_seq, t.kind, t.payee_id, t.reference,
    t.memo AS transaction_memo, t.deleted_at"""
RECYCLE_BIN = Source(
    f"""(SELECT {_WITHOUT_LINE} FROM transactions t LEFT JOIN postings p ON p.transaction_id = t.id AND p.line_no = 1
        WHERE t.deleted_at IS NOT NULL)""",  # noqa: S608
    usual_order=("deleted_at", "transaction_id"),
    is_latest_first=True,
)


_BALANCE = "SUM(amount_minor) OVER (ORDER BY txn_date, day_seq, transaction_id, line_no ROWS UNBOUNDED PRECEDING)"
_INVESTMENTS = f"""(SELECT {_WITHOUT_LINE} FROM transactions t
    LEFT JOIN postings p ON p.transaction_id = t.id AND p.ledger_account_id = :ledger
    WHERE t.is_posted = 1 AND t.deleted_at IS NULL AND t.id IN (
      SELECT transaction_id FROM postings WHERE ledger_account_id = :ledger UNION {ledger.TRADES_OF}))"""  # noqa: S608


def register_of(session: Session, account_id: int) -> Source:
    """The register of an investment account also contains transactions that do not touch its cash."""
    account = find(session, Account, account_id)
    cash, currency = account.ledger_account_id, account.currency_code
    if account.holdings_ledger_id is None:
        return Source("active_postings WHERE ledger_account_id = :ledger", _BALANCE, cash, currency=currency)
    return Source(_INVESTMENTS, _BALANCE, cash, account.id, currency)


# The other side that a row shows: where it was entered, the only other line, or nothing if there are several.
# The lines of the internal account for currency exchanges come last and do not count.
_OTHER_SIDE = """(SELECT o.ledger_account_id FROM postings o WHERE o.transaction_id = r.transaction_id
    AND o.line_no = CASE WHEN r.line_no > 1 THEN 1 ELSE 2 END
    AND (r.line_no > 1 OR NOT EXISTS (
      SELECT 1 FROM postings more WHERE more.transaction_id = r.transaction_id AND more.line_no = 3
        AND more.ledger_account_id <> (SELECT id FROM ledger_accounts WHERE system_code = 'currency_exchange'))))"""


@dataclass(frozen=True)
class _Order:
    """What to sort by, and perhaps a list of names that gives a `number` its place in the alphabet."""

    terms: Sequence[str]
    number: str = "NULL"
    names: Mapping[int, str] | None = None
    columns: Sequence[str] = ()  # if the order depends only on them, and all of them have the same direction
    is_descending: bool = False

    def places(self) -> str:
        """SQLite knows only the English alphabet, so the names are sorted here."""
        names = self.names or {}
        by_name = sorted(names, key=lambda number: comparable(names[number]))
        return json.dumps({number: place for place, number in enumerate(by_name)})


def _by_columns(columns: Sequence[str], is_descending: bool) -> _Order:
    terms = [f"{column} {'DESC' if is_descending else 'ASC'}" for column in columns]
    return _Order(terms, columns=columns, is_descending=is_descending)


def _sort(view: View, names: Names, source: Source) -> _Order:
    """Rows without a value come last in both directions, and rows with the same value in their usual order."""
    if view.sort is None:
        return _by_columns(source.usual_order, view.descending != source.is_latest_first)
    if view.sort == "date":
        return _by_columns(_IN_TIME, view.descending)
    if view.sort == "payee":
        # An investment transaction shows its security instead of a payee.
        known = {number: known[0] for number, known in names.payees.items()}
        known |= {-number: own[0] for number, own in names.securities.items()}
        security = "SELECT -security_id FROM security_transactions s WHERE s.transaction_id = r.transaction_id"
        order = _Order(["names.place"], f"coalesce(r.payee_id, ({security}))", known)
    elif view.sort == "account":
        order = _Order(["names.place"], "r.ledger_account_id", names.accounts)
    elif view.sort == "category":
        order = _Order(["names.place"], _OTHER_SIDE, names.categories | names.accounts)
    elif view.sort == "transfer_account":
        order = _Order(["names.place"], _OTHER_SIDE, names.accounts)
    else:
        order = _Order(
            {
                "reference": ["CAST(nullif(reference, '') AS INTEGER)", "reference COLLATE NOCASE"],
                "comment": ["coalesce(CASE WHEN line_no > 1 THEN memo END, transaction_memo) COLLATE NOCASE"],
                "outgoing": ["CASE WHEN amount_minor < 0 THEN -amount_minor END"],
                "incoming": ["CASE WHEN amount_minor > 0 THEN amount_minor END"],
                "clear_status": ["nullif(clear_status, 'none')"],
            }[view.sort]
        )
    direction, usual = "DESC" if view.descending else "ASC", _by_columns(source.usual_order, source.is_latest_first)
    terms = [f"{term} {direction} NULLS LAST" for term in order.terms]
    return _Order([*terms, *usual.terms], order.number, order.names)


def _filter(session: Session, view: View, names: Names, source: Source) -> Conditions:
    conditions = Conditions()
    add_search(view.search, names, source.ledger, conditions)
    simple = [
        ("txn_date >=", view.date_from.isoformat() if view.date_from else None),
        ("txn_date <=", view.date_to.isoformat() if view.date_to else None),
        ("payee_id =", view.payee_id),
        ("abs(amount_minor) >=", abs(to_minor(view.amount_from)) if view.amount_from else None),
        ("abs(amount_minor) <=", abs(to_minor(view.amount_to)) if view.amount_to else None),
    ]
    conditions.sql += [f"{test} {conditions.value(value)}" for test, value in simple if value is not None]
    if view.direction:
        conditions.sql.append("amount_minor > 0" if view.direction == "incoming" else "amount_minor < 0")
    if view.rate_is_missing:
        conditions.sql.append("base_amount_minor IS NULL")
    if view.clear_status:
        conditions.sql.append(f"clear_status = {conditions.value(view.clear_status)}")
    if view.unreconciled_until:
        until = conditions.value(view.unreconciled_until.isoformat())
        # Without a posting, the entry does not touch the money of the account.
        conditions.sql.append(
            f"r.id > 0 AND kind <> 'opening_balance' AND clear_status <> 'reconciled' AND txn_date <= {until}"
        )
    if view.reconciliation_id is not None:
        number = conditions.value(view.reconciliation_id)
        items = f"SELECT posting_id FROM reconciliation_items WHERE reconciliation_id = {number}"  # noqa: S608
        conditions.sql.append(f"r.id IN ({items})")
    if view.category_id is not None:
        family = (Category.id == view.category_id) | (Category.parent_id == view.category_id)
        conditions.sql.append(conditions.touches(session.scalars(select(Category.ledger_account_id).where(family))))
    if view.account_id is not None:
        conditions.sql.append(conditions.touches([find(session, Account, view.account_id).ledger_account_id]))
    return conditions


@dataclass(frozen=True)
class _Query:
    """What was asked, in the parts from which a statement is put together."""

    session: Session
    source: Source
    order: _Order
    conditions: Conditions

    @classmethod
    def prepare(cls, session: Session, source: Source, view: View) -> _Query:
        needs_names = view.search or view.sort in {"account", "payee", "category", "transfer_account"}
        names = Names.read(session) if needs_names else Names({}, {}, {})
        return cls(session, source, _sort(view, names, source), _filter(session, view, names, source))

    def run(self, statement: str, **values: int | None) -> Sequence[Row[Any]]:
        known = {"ledger": self.source.ledger, "account": self.source.account}
        own = {name: value for name, value in known.items() if value is not None}
        return self.session.execute(text(statement), own | values | self.conditions.values).all()

    def ask(self, question: str, **values: int | None) -> Sequence[Row[Any]]:
        """A question about the rows that were found. They are named `found`, and `place` is their order."""
        places = self.conditions.value(self.order.places())
        statement = f"""
            WITH names AS MATERIALIZED (
              SELECT CAST(key AS INTEGER) AS number, value AS place FROM json_each({places})
            ),
            r AS MATERIALIZED (  -- a table of its own, or else SQLite may look at every name for every row
              SELECT *, {self.source.balance} AS balance_minor FROM {self.source.origin}
            ),
            found AS MATERIALIZED (
              SELECT r.id, r.transaction_id, r.line_no, r.amount_minor, r.balance_minor,
                     ROW_NUMBER() OVER (ORDER BY {", ".join(self.order.terms)}) - 1 AS place
              FROM r LEFT JOIN names ON names.number = {self.order.number}
              WHERE {" AND ".join(["TRUE", *self.conditions.sql])}
            )
            {question}"""  # noqa: S608
        return self.run(statement, **values)


def _everything(query: _Query, page: Page) -> tuple[int, int, int, Sequence[Row[Any]]]:
    """Without any condition, and in an order that the table has. That needs only a quarter of the time."""
    source, order = query.source, ", ".join(query.order.terms)
    count, total = tuple(query.run(f"SELECT count(*), sum(amount_minor) FROM {source.origin}")[0])  # noqa: S608
    offset = last = max(0, count - page.limit)
    if page.offset is not None and page.offset < count:
        offset = page.offset
    if page.around is not None:
        columns, before = query.order.columns, ">" if query.order.is_descending else "<"
        wanted = query.run(
            f"""SELECT (SELECT count(*) FROM (SELECT * FROM {source.origin}) WHERE ({", ".join(columns)}) {before}
                         ({", ".join(f"wanted.{column}" for column in columns)})) AS place
                FROM (SELECT * FROM {source.origin}) wanted
                WHERE transaction_id = :around ORDER BY {order} LIMIT 1""",  # noqa: S608
            around=page.around,
        )
        if wanted:
            offset = max(0, min(last, wanted[0].place - page.limit // 2))
    rows = query.run(
        f"SELECT id, transaction_id, line_no, {source.balance} AS balance_minor FROM {source.origin}"  # noqa: S608
        f" ORDER BY {order} LIMIT :limit OFFSET :offset",
        limit=page.limit, offset=offset,
    )  # fmt: skip
    return count, total or 0, offset, rows


def read_rows(session: Session, source: Source, page: Page) -> Rows:
    query = _Query.prepare(session, source, page)
    if query.order.columns and not query.conditions.sql:
        count, total, offset, found = _everything(query, page)
    else:
        found = query.ask(
            """SELECT * FROM (SELECT count(*) AS row_count, sum(amount_minor) AS row_sum,
                                     min(place) FILTER (WHERE transaction_id = :around) AS wanted FROM found)
               JOIN found ON place >= CASE
                 WHEN wanted IS NOT NULL THEN min(row_count - :limit, wanted - :limit / 2)
                 WHEN :offset < row_count THEN :offset
                 ELSE row_count - :limit END
               ORDER BY place LIMIT :limit""",
            around=page.around, limit=page.limit, offset=page.offset,
        )  # fmt: skip
        count, total, offset = (found[0].row_count, found[0].row_sum, found[0].place) if found else (0, 0, 0)
    one_currency = source.ledger is not None
    return Rows(
        count=count, sum=to_text(total) if one_currency else None, offset=offset,
        rows=_details(session, found, source.currency),
        recycle_bin=recycle_bin_now(session) if source is RECYCLE_BIN else None,
    )  # fmt: skip


def recycle_bin_now(session: Session) -> str:
    """A short text that is different whenever anything else is in the recycle bin."""
    content = "SELECT group_concat(id || '.' || version ORDER BY id) FROM transactions WHERE deleted_at IS NOT NULL"
    return hashlib.sha256((session.scalar(text(content)) or "").encode()).hexdigest()[:32]


def line_details(
    first: ledger.Line, side: ledger.Side, categories: Mapping[int, int], accounts: Mapping[int, int], adjustments: int
) -> LineDetails:
    """A line as the account of the first line sees it."""
    line = side.line
    return LineDetails(
        category_id=categories.get(line.ledger_account_id), account_id=accounts.get(line.ledger_account_id),
        is_adjustment=line.ledger_account_id == adjustments,
        amount=to_text(-side.given), other_amount=None if line.currency == first.currency else to_text(-line.amount),
        comment=line.memo,
    )  # fmt: skip


def _details(session: Session, found: Sequence[Row[Any]], currency: str | None) -> list[RowDetails]:
    wanted = {row.transaction_id for row in found}
    parts = selectinload(Transaction.postings), selectinload(Transaction.rates)
    query = select(Transaction).where(Transaction.id.in_(wanted)).options(*parts)
    transactions = {transaction.id: transaction for transaction in session.scalars(query)}
    ledgers = {posting.ledger_account_id for one in transactions.values() for posting in one.postings}
    names = dict(
        session.execute(
            select(Payee.id, Payee.name).where(Payee.id.in_({one.payee_id for one in transactions.values()}))
        ).all()
    )

    def owners(kind: type[Account] | type[Category]) -> dict[int, int]:
        owner = select(kind.ledger_account_id, kind.id).where(kind.ledger_account_id.in_(ledgers))
        return dict(session.execute(owner).all())

    accounts, categories = owners(Account), owners(Category)
    holdings = select(Account.holdings_ledger_id, Account.id).where(Account.holdings_ledger_id.in_(ledgers))
    owner_of = accounts | dict(session.execute(holdings).all())  # shares without cash are in the holdings of an account
    trades = trade_details(session, transactions.values(), accounts, categories)
    valuations = select(AssetValuation.transaction_id, AssetValuation.value_minor)
    stated = dict(session.execute(valuations.where(AssetValuation.transaction_id.in_(wanted))).all())
    base, book, exchange = read_preferences(session).base_currency, RateBook(session), ledger.exchange_account(session)
    adjustments = ledger.adjustments_account(session).id

    def shown_rate(
        entry: ledger.Entry, first: ledger.Line, others: list[ledger.Side], line: int | None,
        trade: TradeDetails | None, own: Posting | None,
    ) -> RateDetails | None:  # fmt: skip
        """The two amounts of an exchange or a foreign purchase say more than any stored rate."""
        exchanges = [side for side in others if side.line.currency != first.currency]
        if trade:
            if own and own.line_no > 1:  # only the commission
                paid = (own.currency_code, own.amount_minor), (trade.currency_code, to_minor(trade.commission))
                return actual_rate(book, *paid) if own.currency_code != trade.currency_code and paid[1][1] else None
            exchanges = [side for side in exchanges if side.line.currency == trade.currency_code]
            if not exchanges:
                return recorded_rate(entry) if trade.currency_code != base else None
            others_paid = trade.currency_code, sum(side.line.amount for side in exchanges)
            return actual_rate(book, (first.currency, first.amount), others_paid) if first.amount else None
        if line is not None:
            exchanges = [side for side in exchanges if side is others[line]]
        if len(exchanges) == 1:
            [side] = exchanges
            pairs = (first.currency, side.given), (side.line.currency, side.line.amount)
        elif entry.original:
            pairs = entry.original, (first.currency, first.amount)
        else:
            return recorded_rate(entry)
        return actual_rate(book, *pairs) if pairs[0][1] and pairs[1][1] else None

    def recorded_rate(entry: ledger.Entry) -> RateDetails | None:
        return next((RateDetails.of(rate, entry.date) for rate in entry.rates if base in rate.pair), None)

    def details(row: Row[Any]) -> RowDetails:
        transaction = transactions[row.transaction_id]
        trade = trades.get(transaction.id)
        entry, own = ledger.content(transaction), transaction.postings[row.line_no - 1] if row.line_no else None
        first, others = ledger.sides(entry.lines, exchange.id) if entry.lines else (None, [])
        line = None if row.line_no < 2 or trade else row.line_no - 2
        original_currency, original_amount = entry.original or (None, None)
        return RowDetails(
            id=row.id, transaction_id=transaction.id, version=transaction.version, kind=transaction.kind,
            date=transaction.txn_date, reference=transaction.reference,
            payee_id=transaction.payee_id, payee=names.get(transaction.payee_id or 0),
            comment=transaction.memo,
            currency_code=own.currency_code if own else (currency or (trade.currency_code if trade else "")),
            amount=to_text(own.amount_minor if own else 0),
            balance=None if row.balance_minor is None else to_text(row.balance_minor),
            rate=shown_rate(entry, first, others, line, trade, own) if first else None,
            rate_is_missing=any(posting.base_amount_minor is None for posting in transaction.postings),
            recorded_rate=recorded_rate(entry), original_currency=original_currency,
            original_amount=None if original_amount is None else to_text(original_amount),
            clear_status=own.clear_status if own else "none", deleted_at=transaction.deleted_at,
            entered_in=owner_of[first.ledger_account_id] if first else None,
            total=to_text(first.amount if first else 0),
            lines=[line_details(first, side, categories, accounts, adjustments) for side in others
                   if first and transaction.kind == "ordinary"],
            line=line, trade=trade,
            stated_value=to_text(stated[transaction.id]) if transaction.id in stated else None,
        )  # fmt: skip

    return [details(row) for row in found]
