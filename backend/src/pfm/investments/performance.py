"""What the investments have earned in a period: the parts of it, and the return on the money that was in them.

The return is money-weighted: the steady yearly rate that explains all deposits, withdrawals and the final value.
It is only calculated if every price and rate that it needs is known. The rules are in docs/INVESTMENT_RULES.md,
section 11.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.db.models import Account, LedgerAccount, Posting, SecurityTransaction, Transaction
from pfm.fields import to_text
from pfm.investments.portfolio import Books, add, difference, investment_accounts, shown
from pfm.money import EXACT, convert, format_scaled, quantity_text, round_to_scaled

_YEAR = 365


class Earnings(BaseModel):
    """The parts of the result. Each is shown on its own, because they are not the same kind of money."""

    realized: str | None  # of what was sold, after commissions
    unrealized: str | None  # of what is held at the end of the period
    dividends: str | None  # before tax
    interest: str | None  # before tax
    fees: str | None
    tax_withheld: str | None
    commissions: str | None  # for information, because they are already inside the gains


class EarningsInBase(Earnings):
    """The gain of a sale also depends on the exchange rates of the purchase and of the sale."""

    realized_price_effect: str | None
    realized_currency_effect: str | None


class SecurityEarnings(BaseModel):
    account_id: int
    security_id: int | None  # None for interest and fees of the whole account
    currency_code: str
    earned: Earnings  # in the currency of the security
    in_base: EarningsInBase


class Return(BaseModel):
    """In the base currency, so changes of exchange rates are a part of it."""

    account_id: int | None  # None for all of them together
    start: date | None  # None if there was never anything in it
    days: int
    start_value: str | None
    deposits: str | None
    withdrawals: str | None
    end_value: str | None
    gain: str | None
    period_return: str | None  # in percent
    annual_return: str | None  # in percent, and only for a year or more
    missing: list[str]  # why something is unknown
    notes: list[str]


class Performance(BaseModel):
    date_from: date | None
    date_to: date
    base_currency: str
    securities: list[SecurityEarnings]
    total: EarningsInBase
    returns: list[Return]


_PARTS = ("realized", "unrealized", "dividends", "interest", "fees", "tax_withheld", "commissions")
_EFFECTS = ("realized_price_effect", "realized_currency_effect")
_FEE = "fee"  # the line of an account that pays only the commission


class _Sums(defaultdict[str, "int | None"]):
    """Parts that are added up. If one of the numbers is unknown, so is its sum."""

    def __init__(self) -> None:
        super().__init__(int)

    def add(self, name: str, value: int | None) -> None:
        self[name] = add([self[name], value])

    def texts(self, *names: str) -> dict[str, str | None]:
        return {name: shown(self[name]) for name in names}


@dataclass
class _Trade:
    transaction: Transaction
    facts: SecurityTransaction
    postings: dict[str, Posting]  # by what they are for

    def base(self, name: str) -> int | None:
        """The value of a line in the base currency. A line that does not exist is worth nothing."""
        return self.postings[name].base_amount_minor if name in self.postings else 0

    def amount(self, name: str) -> int:
        return self.postings[name].amount_minor if name in self.postings else 0


def _trades(session: Session, accounts: Sequence[Account], until: date) -> list[_Trade]:
    codes = dict(session.execute(select(LedgerAccount.id, LedgerAccount.system_code)).all())
    roles = dict(session.execute(select(LedgerAccount.id, LedgerAccount.role)).all())
    wanted = {account.id for account in accounts}
    ledger_of = dict(session.execute(select(Account.id, Account.ledger_account_id)).all())
    query = (
        select(SecurityTransaction, Transaction)
        .join(Transaction, Transaction.id == SecurityTransaction.transaction_id)
        .where(Transaction.deleted_at.is_(None), Transaction.txn_date <= until)
        .order_by(Transaction.txn_date, Transaction.day_seq, Transaction.id)
    )
    found = {
        transaction.id: _Trade(transaction, facts, {})
        for facts, transaction in session.execute(query)
        if facts.account_id in wanted or facts.to_account_id in wanted
    }
    concerned = select(SecurityTransaction.transaction_id)
    for posting in session.scalars(
        select(Posting).where(Posting.transaction_id.in_(concerned)).order_by(Posting.transaction_id, Posting.line_no)
    ):
        if posting.transaction_id in found and codes[posting.ledger_account_id] != "currency_exchange":
            trade, name = found[posting.transaction_id], codes[posting.ledger_account_id]
            if posting.line_no > 1 and ledger_of.get(trade.facts.fee_account_id or 0) == posting.ledger_account_id:
                name = _FEE  # another account pays the commission
            trade.postings.setdefault(name or roles[posting.ledger_account_id], posting)
    return list(found.values())


class Sale(BaseModel):
    """The amounts are in the currency of the security, except for the last three."""

    date: date
    account_id: int
    security_id: int
    quantity: str
    cost: str
    proceeds: str  # after the commission
    gain: str
    price_effect: str | None  # in the base currency, like the others
    currency_effect: str | None
    gain_in_base: str | None


def _effects(trade: _Trade, step: ledger.Step) -> tuple[int | None, int | None]:
    """What the price did, and what the exchange rate did between the purchase and the sale."""
    posted, at_sale = trade.base("realized_gains"), trade.base("holdings")
    price_effect = None if posted is None else -posted
    return price_effect, None if at_sale is None or step.base_cost is None else -at_sale - step.base_cost


def list_sales(session: Session, since: date | None, until: date) -> list[Sale]:
    """In the order of time. Together, they are the realized gains of `read_performance`."""
    books, found = Books.open(session, until), []
    steps = {step.event.number: step for history in books.histories.values() for step in history.steps}
    for trade in _trades(session, investment_accounts(session, None), until):
        day, facts = trade.transaction.txn_date, trade.facts
        if trade.transaction.kind != "sell" or (since and day < since):
            continue
        step = steps[trade.transaction.id]
        price_effect, currency_effect = _effects(trade, step)
        found.append(Sale(
            date=day, account_id=facts.account_id or 0, security_id=facts.security_id or 0,
            quantity=quantity_text(facts.quantity_e8 or 0), cost=to_text(step.cost),
            proceeds=to_text(step.event.proceeds), gain=to_text(step.gain),
            price_effect=shown(price_effect), currency_effect=shown(currency_effect),
            gain_in_base=shown(add([price_effect, currency_effect])),
        ))  # fmt: skip
    return found


def _commission_in_base(trade: _Trade) -> int | None:
    commission, apart = trade.facts.commission_minor, trade.postings.get(_FEE)
    if apart is not None:
        return None if apart.base_amount_minor is None else -apart.base_amount_minor
    largest = max(
        (one for name, one in trade.postings.items() if name != "account"), key=lambda one: abs(one.amount_minor)
    )
    if commission == 0 or largest.base_amount_minor is None or largest.amount_minor == 0:
        return 0 if commission == 0 else None
    return convert([commission], Fraction(abs(largest.base_amount_minor), abs(largest.amount_minor)))[0]


def _earnings(
    books: Books, trades: Sequence[_Trade], accounts: Sequence[Account], since: date | None, until: date
) -> tuple[list[SecurityEarnings], _Sums]:
    own: defaultdict[tuple[int, int], _Sums] = defaultdict(_Sums)
    base: defaultdict[tuple[int, int], _Sums] = defaultdict(_Sums)
    steps = {step.event.number: step for history in books.histories.values() for step in history.steps}
    wanted = {account.id: account for account in accounts}
    for trade in trades:
        facts, kind = trade.facts, trade.transaction.kind
        if facts.account_id not in wanted or (since and trade.transaction.txn_date < since):
            continue
        key = facts.account_id, facts.security_id or 0
        if kind == "sell":
            step = steps[trade.transaction.id]
            price_effect, currency_effect = _effects(trade, step)
            own[key].add("realized", step.gain)
            base[key].add("realized", add([price_effect, currency_effect]))
            base[key].add("realized_price_effect", price_effect)
            base[key].add("realized_currency_effect", currency_effect)
        for name, line, sign in (
            ("dividends", "dividends", -1), ("tax_withheld", "tax_withheld", 1),
            ("interest" if kind == "interest" else "fees", "category", -1 if kind == "interest" else 1),
        ):  # fmt: skip
            value = trade.base(line)
            own[key].add(name, sign * trade.amount(line))
            base[key].add(name, None if value is None else sign * value)
        if facts.commission_minor:
            own[key].add("commissions", facts.commission_minor)
            base[key].add("commissions", _commission_in_base(trade))
    for (account_id, security_id), lots in books.open_lots(until).items():
        if account_id in wanted:
            quantity, cost = sum(lot.quantity for lot in lots), sum(lot.cost for lot in lots)
            key = account_id, security_id
            own[key].add("unrealized", difference(books.value(security_id, quantity, until), cost))
            worth, base_cost = books.worth(security_id, quantity, until), add(lot.base_cost for lot in lots)
            base[key].add("unrealized", difference(worth, base_cost))
    total = _Sums()
    for sums in base.values():
        for name in (*_PARTS, *_EFFECTS):
            total.add(name, sums[name])
    details = [
        SecurityEarnings(
            account_id=account_id, security_id=security_id or None,
            currency_code=books.securities[security_id].currency_code if security_id
            else wanted[account_id].currency_code,
            earned=Earnings(**own[account_id, security_id].texts(*_PARTS)),
            in_base=EarningsInBase(**base[account_id, security_id].texts(*_PARTS, *_EFFECTS)),
        )
        for account_id, security_id in sorted(own)
    ]  # fmt: skip
    return details, total


@dataclass
class _Flows:
    """The money that went into the investments, and came out of them again."""

    by_day: defaultdict[date, int] = field(default_factory=lambda: defaultdict(int))
    deposits: int = 0
    withdrawals: int = 0
    is_complete: bool = True

    def add(self, day: date, amount: int | None) -> None:
        if amount is None:
            self.is_complete = False
        elif amount:
            self.by_day[day] += amount
            if amount > 0:
                self.deposits += amount
            else:
                self.withdrawals -= amount


def _flows(
    books: Books, account: Account, trades: Sequence[_Trade], since: date | None, until: date, notes: dict[str, None]
) -> _Flows:  # fmt: skip
    """Everything except what happens inside: purchases, sales, dividends, interest and fees in its own cash."""
    flows, base = _Flows(), Posting.base_amount_minor
    cash = (
        select(
            Transaction.txn_date, func.sum(case((base > 0, base), else_=0)), func.sum(case((base < 0, base), else_=0)),
            func.count() - func.count(base),
        )
        .join(Transaction, Transaction.id == Posting.transaction_id)
        .where(Posting.ledger_account_id == account.ledger_account_id, Transaction.deleted_at.is_(None))
        .where(Transaction.kind.in_(("ordinary", "opening_balance")), Transaction.txn_date <= until)
        .group_by(Transaction.txn_date)
    )  # fmt: skip
    for day, paid_in, taken_out, unknown in books.session.execute(cash):
        if since is None or day >= since:
            flows.add(day, paid_in)
            flows.add(day, taken_out)
            if unknown:
                flows.is_complete = False
                books.missing[f"An exchange rate is missing for an entry on {day:%d/%m/%Y}."] = None
    for trade in trades:
        facts, day, kind = trade.facts, trade.transaction.txn_date, trade.transaction.kind
        if account.id not in {facts.account_id, facts.to_account_id} or (since and day < since):
            continue
        paid = [trade.postings[name] for name in ("account", _FEE) if name in trade.postings]
        for posting in paid:
            if posting.ledger_account_id == account.ledger_account_id:
                continue  # it stays inside
            if posting.base_amount_minor is None:
                books.missing[f"An exchange rate is missing for an entry on {day:%d/%m/%Y}."] = None
            flows.add(day, None if posting.base_amount_minor is None else -posting.base_amount_minor)
        if not paid and kind in {"shares_in", "shares_out", "share_transfer"} and facts.security_id is not None:
            worth, known = None, dict(books.missing)
            if books.prices.newest(facts.security_id, day) is not None:
                worth = books.worth(facts.security_id, facts.quantity_e8 or 0, day)
            else:  # the only value that is known
                at_cost = trade.base("holdings")
                worth = None if at_cost is None else abs(at_cost)
                notes[f"Shares that were moved on {day:%d/%m/%Y} count with their cost, because no price is known."] = (
                    None
                )
            books.missing = known if worth is not None else books.missing
            comes_in = kind == "shares_in" or facts.to_account_id == account.id
            flows.add(day, None if worth is None else worth if comes_in else -worth)
    return flows


def yearly_growth(flows: Sequence[tuple[int, int]], end_value: int) -> Decimal | None:
    """The factor by which money grows in a year, if all of it grows at the same rate.

    Each flow is an amount and the number of days until the end. None if no rate explains the result.
    """
    parts = [(Decimal(amount), EXACT.divide(Decimal(days), Decimal(_YEAR))) for amount, days in flows]

    def result(factor: Decimal) -> Decimal:
        """How much more there would be at the end."""
        grown = (EXACT.multiply(amount, EXACT.power(factor, years)) for amount, years in parts)
        return EXACT.subtract(sum(grown, Decimal(0)), Decimal(end_value))

    step = Decimal("1.25")
    lower = upper = Decimal(1)
    at_lower = at_upper = result(lower)
    for _ in range(45):  # from the most likely rates to the most unlikely ones
        if at_lower == 0:
            return lower
        next_lower, next_upper = EXACT.divide(lower, step), EXACT.multiply(upper, step)
        at_next_lower, at_next_upper = result(next_lower), result(next_upper)
        if (at_upper < 0) != (at_next_upper < 0):
            return _between(result, upper, next_upper)
        if (at_lower < 0) != (at_next_lower < 0):
            return _between(result, next_lower, lower)
        lower, upper, at_lower, at_upper = next_lower, next_upper, at_next_lower, at_next_upper
    return None


def _between(result, low: Decimal, high: Decimal) -> Decimal:  # type: ignore[no-untyped-def]
    """Halving, until the difference no longer matters."""
    is_negative = result(low) < 0
    for _ in range(50):
        middle = EXACT.divide(EXACT.add(low, high), Decimal(2))
        if (result(middle) < 0) == is_negative:
            low = middle
        else:
            high = middle
    return EXACT.divide(EXACT.add(low, high), Decimal(2))


def _percent(factor: Decimal) -> str:
    return format_scaled(round_to_scaled(EXACT.multiply(EXACT.subtract(factor, Decimal(1)), Decimal(100)), 2), 2)


def _value(books: Books, accounts: Sequence[Account], day: date) -> int | None:
    """Cash and securities at the end of the day."""
    lots = books.open_lots(day)
    return add([books.account_worth(one, lots, day) for one in accounts])


def _return(
    books: Books, accounts: Sequence[Account], trades: Sequence[_Trade], since: date | None, until: date
) -> Return:  # fmt: skip
    books.missing = {}
    notes: dict[str, None] = {}
    everything, flows = [_flows(books, one, trades, since, until, notes) for one in accounts], _Flows()
    for one in everything:
        flows.is_complete = flows.is_complete and one.is_complete
        for day, amount in one.by_day.items():
            flows.by_day[day] += amount
    if len(accounts) == 1:
        flows.deposits, flows.withdrawals = everything[0].deposits, everything[0].withdrawals
    else:  # what moves from one account to another is neither
        flows.deposits = sum(amount for amount in flows.by_day.values() if amount > 0)
        flows.withdrawals = -sum(amount for amount in flows.by_day.values() if amount < 0)
    before = None if since is None else since - timedelta(days=1)
    start_value = 0 if before is None else _value(books, accounts, before)
    end_value = _value(books, accounts, until)
    begun = [day for day, amount in flows.by_day.items() if amount]
    start = before if start_value else min(begun, default=None)
    days = 0 if start is None else (until - start).days
    is_known = start_value is not None and end_value is not None and flows.is_complete
    result = Return(
        account_id=accounts[0].id if len(accounts) == 1 else None, start=start, days=days,
        start_value=shown(start_value), deposits=to_text(flows.deposits) if flows.is_complete else None,
        withdrawals=to_text(flows.withdrawals) if flows.is_complete else None, end_value=shown(end_value), gain=None,
        period_return=None, annual_return=None, missing=list(books.missing), notes=list(notes),
    )  # fmt: skip
    if not is_known or start_value is None or end_value is None:
        return result
    result.gain = to_text(end_value - start_value - flows.deposits + flows.withdrawals)
    if start is None or days == 0:
        result.missing.append("There were no investments in this period.")
        return result
    paid = [(amount, (until - day).days) for day, amount in sorted(flows.by_day.items()) if amount]
    growth = yearly_growth([(start_value, days), *paid] if start_value else paid, end_value)
    if growth is None:
        result.missing.append("No single rate explains these deposits, withdrawals and values.")
        return result
    result.period_return = _percent(EXACT.power(growth, EXACT.divide(Decimal(days), Decimal(_YEAR))))
    if days >= _YEAR:
        result.annual_return = _percent(growth)
    else:
        result.notes.append("There is no annual return, because the period is shorter than a year.")
    return result


def read_performance(
    session: Session, since: date | None, until: date, account_id: int | None = None
) -> Performance:  # fmt: skip
    books, accounts = Books.open(session, until), investment_accounts(session, account_id)
    trades = _trades(session, accounts, until)
    details, total = _earnings(books, trades, accounts, since, until)
    returns = [_return(books, [account], trades, since, until) for account in accounts]
    if len(accounts) > 1:
        returns.append(_return(books, accounts, trades, since, until))
    return Performance(
        date_from=since, date_to=until, base_currency=books.base, securities=details,
        total=EarningsInBase(**total.texts(*_PARTS, *_EFFECTS)), returns=returns,
    )  # fmt: skip
