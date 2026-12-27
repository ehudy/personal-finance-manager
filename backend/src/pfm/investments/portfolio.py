"""What the investments are worth, and what they have earned.

Prices and exchange rates can be missing. Then a value is unknown, and the answer says why, instead of a wrong total.
The rules are in docs/INVESTMENT_RULES.md, sections 9 and 11.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.currencies import RateBook, RateDetails
from pfm.db.models import Account, Posting, Security, Transaction
from pfm.fields import to_text
from pfm.investments.prices import PriceBook
from pfm.money import EXACT, AmountError, convert, format_scaled, price_text, quantity_text, round_to_scaled
from pfm.names import quoted
from pfm.preferences import read_preferences


class Lot(BaseModel):
    acquired_on: date
    quantity: str
    cost: str
    value: str | None
    gain: str | None


class InBase(BaseModel):
    """In the base currency. The gain consists of what the price did, and of what the exchange rate did."""

    cost: str
    value: str
    gain: str
    price_effect: str
    currency_effect: str


class Holding(BaseModel):
    """One security in one account. The amounts are in the currency of the security."""

    account_id: int
    security_id: int
    currency_code: str
    quantity: str
    cost: str
    cost_per_share: str
    price: str | None
    price_date: date | None
    price_is_old: bool
    value: str | None  # None without a price
    gain: str | None
    gain_percent: str | None
    rate: RateDetails | None
    value_in_base: str | None  # known without the rates of the purchases
    in_base: InBase | None  # None if the price or a rate is missing
    lots: list[Lot]


class AccountValue(BaseModel):
    """In the base currency."""

    account_id: int
    cash: str | None
    securities: str | None
    total: str | None


class Portfolio(BaseModel):
    date: date
    base_currency: str
    holdings: list[Holding]
    accounts: list[AccountValue]
    total_cost: str | None  # in the base currency, like the others. None if something is missing
    total_value: str | None
    total_gain: str | None
    missing: list[str]  # why something is unknown
    old_prices: list[str]


def _per_share(cost: int, quantity: int, divisor: int) -> str:
    return price_text(int(Fraction(cost * divisor * 10**14, quantity) + Fraction(1, 2)))


def _percent(part: int, whole: int) -> str | None:
    if whole <= 0:
        return None
    return format_scaled(round_to_scaled(EXACT.divide(Decimal(part) * 100, Decimal(whole)), 2), 2)


@dataclass
class Books:
    """Everything that is needed to know what something is worth on a day."""

    session: Session
    base: str
    rates: RateBook
    prices: PriceBook
    securities: dict[int, Security]
    histories: dict[int, ledger.History]
    missing: dict[str, None] = field(default_factory=dict)  # in the order in which they were found

    @classmethod
    def open(cls, session: Session, until: date) -> Books:
        securities = {one.id: one for one in session.scalars(select(Security).order_by(Security.id))}
        return cls(
            session, read_preferences(session).base_currency, RateBook(session), PriceBook(session, securities),
            securities, ledger.history_of(session, *securities, until=until),
        )  # fmt: skip

    def in_base(self, amount: int, currency: str, day: date) -> int | None:
        return self.converted(amount, currency, self.base, day)

    def converted(self, amount: int, currency: str, into: str, day: date) -> int | None:
        if currency == into or amount == 0:
            return amount
        rate = self.rates.newest(currency, into, day)
        if rate is None:
            self.missing[f"There is no exchange rate for {currency} on or before {day:%d/%m/%Y}."] = None
            return None
        try:
            return convert([amount], rate.factor(currency))[0]
        except AmountError:
            self.missing["A value is too large."] = None
            return None

    def value(self, security_id: int, quantity: int, day: date) -> int | None:
        """In the currency of the security."""
        price = self.prices.newest(security_id, day)
        if price is None:
            name = quoted(self.securities[security_id].name)
            self.missing[f"There is no price for {name} on or before {day:%d/%m/%Y}."] = None
            return None
        try:
            return price.value_of(quantity)
        except AmountError:
            self.missing["A value is too large."] = None
            return None

    def worth(self, security_id: int, quantity: int, day: date) -> int | None:
        """In the base currency."""
        value = self.value(security_id, quantity, day)
        return None if value is None else self.in_base(value, self.securities[security_id].currency_code, day)

    def account_worth(
        self, account: Account, lots: Mapping[tuple[int, int], list[ledger.Lot]], day: date
    ) -> int | None:
        """Cash and securities in the base currency. An account is converted as a whole, as in the list of accounts and
        in the reports. Otherwise the results could differ by an agora."""
        amounts: list[int | None] = [cash_of(self.session, account, day)]
        for (own, security_id), held in lots.items():
            if own == account.id:
                value = self.value(security_id, sum(lot.quantity for lot in held), day)
                currency = self.securities[security_id].currency_code
                amounts.append(None if value is None else self.converted(value, currency, account.currency_code, day))
        total = add(amounts)
        return None if total is None else self.in_base(total, account.currency_code, day)

    def open_lots(self, day: date) -> dict[tuple[int, int], list[ledger.Lot]]:
        """What is held at the end of the day, by account and security."""
        found: defaultdict[tuple[int, int], list[ledger.Lot]] = defaultdict(list)
        for security_id, history in self.histories.items():
            events = [step.event for step in history.steps]
            state = history if all(one.day <= day for one in events) else ledger.replay_until(history, day)
            for lot in state.open_lots():
                found[lot.account, security_id].append(lot)
        return dict(sorted(found.items()))


def add(values: Iterable[int | None]) -> int | None:
    total = 0
    for value in values:
        if value is None:
            return None
        total += value
    return total


def shown(value: int | None) -> str | None:
    return None if value is None else to_text(value)


def difference(one: int | None, other: int | None) -> int | None:
    return None if one is None or other is None else one - other


def _holding(
    books: Books, account_id: int, security_id: int, lots: Sequence[ledger.Lot], day: date, oldest: date
) -> tuple[Holding, int | None, int | None]:  # fmt: skip
    """With its cost and value in the base currency."""
    security = books.securities[security_id]
    quantity, cost = sum(lot.quantity for lot in lots), sum(lot.cost for lot in lots)
    price, value = books.prices.newest(security_id, day), books.value(security_id, quantity, day)
    worth = None if value is None else books.in_base(value, security.currency_code, day)
    base_cost = add(lot.base_cost for lot in lots)
    if base_cost is None:
        books.missing[f"An exchange rate is missing for a purchase of {quoted(security.name)}."] = None
    cost_today = books.in_base(cost, security.currency_code, day)
    in_base = None
    if worth is not None and base_cost is not None and cost_today is not None:
        in_base = InBase(
            cost=to_text(base_cost), value=to_text(worth), gain=to_text(worth - base_cost),
            price_effect=to_text(worth - cost_today), currency_effect=to_text(cost_today - base_cost),
        )  # fmt: skip

    def lot_details(lot: ledger.Lot) -> Lot:
        own = None if price is None else price.value_of(lot.quantity)
        return Lot(
            acquired_on=lot.acquired_on, quantity=quantity_text(lot.quantity), cost=to_text(lot.cost), value=shown(own),
            gain=shown(difference(own, lot.cost)),
        )  # fmt: skip

    rate = None if security.currency_code == books.base else books.rates.newest(security.currency_code, books.base, day)
    details = Holding(
        account_id=account_id, security_id=security_id, currency_code=security.currency_code,
        quantity=quantity_text(quantity), cost=to_text(cost),
        cost_per_share=_per_share(cost, quantity, security.quote_divisor),
        price=None if price is None else price_text(price.per_share), price_date=None if price is None else price.day,
        price_is_old=price is not None and price.day < oldest, value=shown(value), gain=shown(difference(value, cost)),
        gain_percent=None if value is None else _percent(value - cost, cost),
        rate=None if rate is None else RateDetails.of(rate, day), value_in_base=shown(worth), in_base=in_base,
        lots=[lot_details(lot) for lot in lots],
    )  # fmt: skip
    return details, base_cost, worth


def investment_accounts(session: Session, account_id: int | None) -> list[Account]:
    query = select(Account).where(Account.holdings_ledger_id.is_not(None)).order_by(Account.id)
    return list(session.scalars(query if account_id is None else query.where(Account.id == account_id)))


def cash_of(session: Session, account: Account, day: date) -> int:
    """At the end of the day, in the currency of the account."""
    total = (
        select(func.sum(Posting.amount_minor))
        .join(Transaction)
        .where(Posting.ledger_account_id == account.ledger_account_id)
        .where(Transaction.deleted_at.is_(None), Transaction.txn_date <= day)
    )
    return session.scalar(total) or 0


def read_portfolio(session: Session, day: date, account_id: int | None = None) -> Portfolio:
    """The securities that were held at the end of a day, at the newest prices and rates until then."""
    books, accounts = Books.open(session, day), investment_accounts(session, account_id)
    oldest = day - timedelta(days=read_preferences(session).old_price_days)
    holdings: list[Holding] = []
    costs: list[int | None] = []
    worths: defaultdict[int, list[int | None]] = defaultdict(list)
    wanted = {account.id for account in accounts}
    open_lots = books.open_lots(day)
    for (own, security_id), lots in open_lots.items():
        if own in wanted:
            details, cost, worth = _holding(books, own, security_id, lots, day, oldest)
            holdings.append(details)
            costs.append(cost)
            worths[own].append(worth)
    values = []
    for account in accounts:
        securities, total = add(worths[account.id]), books.account_worth(account, open_lots, day)
        cash = books.in_base(cash_of(session, account, day), account.currency_code, day)
        if securities is not None and total is not None:
            cash = total - securities  # so that the parts are always the whole
        values.append(AccountValue(
            account_id=account.id, cash=shown(cash), securities=shown(securities), total=shown(total)
        ))  # fmt: skip
    total_cost, total_value = add(costs), add(worth for own in worths.values() for worth in own)
    old = {
        f"{quoted(books.securities[one.security_id].name)}: {one.price_date:%d/%m/%Y}": None
        for one in holdings if one.price_is_old
    }  # fmt: skip
    return Portfolio(
        date=day, base_currency=books.base, holdings=holdings, accounts=values, total_cost=shown(total_cost),
        total_value=shown(total_value), total_gain=shown(difference(total_value, total_cost)),
        missing=list(books.missing), old_prices=list(old),
    )  # fmt: skip


def securities_worth(session: Session, day: date) -> dict[int, tuple[int | None, bool, bool]]:
    """What the securities of each account are worth in its currency, whether a part of that is only their cost, and
    whether a price is old.

    For the list of accounts, which always has to show something: without a price, the cost is used.
    """
    accounts = {account.id: account for account in investment_accounts(session, None)}
    if not accounts:
        return {}
    books = Books.open(session, day)
    oldest = day - timedelta(days=read_preferences(session).old_price_days)
    found: dict[int, tuple[int | None, bool, bool]] = dict.fromkeys(accounts, (0, False, False))
    for (own, security_id), lots in books.open_lots(day).items():
        (before, is_at_cost, is_old), currency = found[own], books.securities[security_id].currency_code
        value = books.value(security_id, sum(lot.quantity for lot in lots), day)
        amount = sum(lot.cost for lot in lots) if value is None else value
        worth = books.converted(amount, currency, accounts[own].currency_code, day)
        price = books.prices.newest(security_id, day)
        is_old = is_old or (price is not None and price.day < oldest)
        found[own] = add([before, worth]), is_at_cost or value is None, is_old
    return found
