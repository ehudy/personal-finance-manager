"""What accounts were worth at the end of a day.

The rules are those of the list of accounts: the newest price and the newest exchange rate until this day. Without a
price, the cost is used, and the report says so. An account without any exchange rate is left out, and the report says
so too. For today, the sum is therefore the total in the sidebar.

A value is called an estimate if it does not come from a present price or statement: the cost of a security without a
price, an old price, what was paid into an account whose value was never stated, or an old stated value. So is every sum
that contains one.
"""

from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import date
from functools import partial
from typing import Literal, NamedTuple

from pfm import ledger
from pfm.db.models import Account
from pfm.investments.portfolio import Books
from pfm.money import AmountError, convert
from pfm.names import quoted
from pfm.reports.periods import shown
from pfm.reports.sums import balances_on
from pfm.reports.view import View


class Part(NamedTuple):
    """The cash of an account, or one of its securities."""

    account: Account
    security_id: int | None
    currency: str
    amount: int  # in this currency
    value: int  # in the currency of the report
    is_estimate: bool


class Worth(NamedTuple):
    """One account at the end of a day. The amounts are in the currency of the report, except for `own`."""

    own: int | None  # in the currency of the account. None if there is no rate for one of its securities
    value: int | None  # None if there is no rate
    parts: list[Part]
    price_effect: int  # what the securities are worth more than they cost, at the rate of this day
    currency_effect: int  # what the change of exchange rates since each entry has added

    @property
    def is_estimate(self) -> bool:
        return any(part.is_estimate for part in self.parts)


class Values:
    """For several days, in their order."""

    def __init__(self, view: View, accounts: Sequence[Account], days: Sequence[date]) -> None:
        self.view, self.accounts, self.days = view, accounts, days
        self._books = Books.open(view.session, days[-1])
        self._balances = balances_on(view, accounts, days)
        self._known: dict[int, dict[int, Worth]] = {}

    def on(self, place: int) -> dict[int, Worth]:
        """By account."""
        if place not in self._known:
            held: defaultdict[int, list[tuple[int, int, int]]] = defaultdict(list)
            for (account_id, security_id), lots in self._books.open_lots(self.days[place]).items():
                quantity, cost = sum(lot.quantity for lot in lots), sum(lot.cost for lot in lots)
                held[account_id].append((security_id, quantity, cost))
            by_hand = self._doubtful_values(self.days[place])
            self._known[place] = {
                one.id: self._worth(one, held[one.id], place, by_hand.get(one.id)) for one in self.accounts
            }
        return self._known[place]

    def total(self, place: int, of_class: Literal["asset", "liability"] | None = None) -> int:
        """Of everything that is known."""
        worths, types = self.on(place), self.view.types
        return sum(
            worths[one.id].value or 0 for one in self.accounts
            if of_class in {None, types[one.account_type_id].ledger_class}
        )  # fmt: skip

    def is_estimate(self, place: int, of_class: Literal["asset", "liability"] | None = None) -> bool:
        """Whether this is true for a part of the total."""
        worths, types = self.on(place), self.view.types
        return any(
            worths[one.id].is_estimate for one in self.accounts
            if of_class in {None, types[one.account_type_id].ledger_class}
        )  # fmt: skip

    def is_complete(self, place: int) -> bool:
        return all(one.value is not None for one in self.on(place).values())

    def _converted(self, amount: int, currency: str, into: str, day: date) -> int | None:
        if currency == into or amount == 0:
            return amount
        view, rate = self.view, self._books.rates.newest(currency, into, day)
        if rate is None:
            words = f"There is no exchange rate for {currency} on or before {shown(day)}. What needs it is left out."
            view.missing.note("rate", currency, day, words)
            return None
        if rate.is_old(day):
            words = f"The exchange rate for {currency} on {shown(day)} is an old one, of {shown(rate.date)}."
            view.notes.note("old rate", currency, day, words)
        try:
            return convert([amount], rate.factor(currency))[0]
        except AmountError:
            view.missing.note("large", currency, day, "A value is too large, and is left out.")
            return None

    def _price(self, security_id: int, quantity: int, cost: int, day: date) -> tuple[int, bool]:
        """In the currency of the security, and whether it is an estimate."""
        view, price = self.view, self._books.prices.newest(security_id, day)
        name = quoted(self._books.securities[security_id].name)
        if price is None:
            words = f"There is no price for {name} on or before {shown(day)}. Its cost is used instead."
            view.missing.note("price", security_id, day, words)
            return cost, True
        is_old = (day - price.day).days > view.preferences.old_price_days
        if is_old:
            words = f"The price of {name} on {shown(day)} is an old one, of {shown(price.day)}."
            view.notes.note("old price", security_id, day, words)
        try:
            return price.value_of(quantity), is_old
        except AmountError:
            view.missing.note("price", security_id, day, f"The value of {name} is too large. Its cost is used instead.")
            return cost, True

    def _doubtful_values(self, day: date) -> dict[int, Callable[[], None]]:
        """The accounts whose value was not stated, or long ago, each with what has to be said about it."""
        view, found = self.view, dict[int, Callable[[], None]]()
        by_hand = ledger.last_valued(view.session, day)
        for one in self.accounts:
            if one.id not in by_hand:
                continue
            valued_on, name = by_hand[one.id], quoted(one.name)
            if valued_on is None:
                words = f"The value of {name} was not stated on or before {shown(day)}. Only its payments are used."
                found[one.id] = partial(view.missing.note, "value", one.id, day, words)
            elif ledger.state_of(valued_on, day, view.preferences.old_valuation_months) == "old":
                words = f"The value of {name} on {shown(day)} is an old one, of {shown(valued_on)}."
                found[one.id] = partial(view.notes.note, "value", one.id, day, words)
        return found

    def _worth(
        self, account: Account, held: Sequence[tuple[int, int, int]], place: int, doubt: Callable[[], None] | None
    ) -> Worth:
        """`doubt` belongs to a value that was never stated, or long ago. It says so, if there is any value."""
        view, day, balances = self.view, self.days[place], self._balances[place]
        only, target = view.wish.currency, view.currency
        cash, stored = balances.get((account.ledger_account_id, account.currency_code), (0, 0))
        if account.holdings_ledger_id is not None:
            stored += sum(base for (number, _), (_, base) in balances.items() if number == account.holdings_ledger_id)
        amounts: list[tuple[int | None, str, int, int, bool]] = []
        if only in {None, account.currency_code}:
            is_doubtful = doubt is not None and cash != 0
            amounts.append((None, account.currency_code, cash, cash, is_doubtful))
            if doubt is not None and is_doubtful:
                doubt()
        for security_id, quantity, cost in held:
            currency = self._books.securities[security_id].currency_code
            if only in {None, currency}:
                worth, is_estimate = self._price(security_id, quantity, cost, day)
                amounts.append((security_id, currency, worth, cost, is_estimate))
        if only is not None:
            parts = [
                Part(account, security, currency, amount, amount, is_estimate)
                for security, currency, amount, _, is_estimate in amounts
            ]
            total = sum(part.value for part in parts)
            return Worth(total, total, parts, sum(amount - cost for _, _, amount, cost, _ in amounts), 0)
        in_own = [self._converted(one[2], one[1], account.currency_code, day) for one in amounts]
        if None in in_own:
            return Worth(None, None, [], 0, 0)
        own = sum(amount or 0 for amount in in_own)
        value = self._converted(own, account.currency_code, target, day)
        values = [self._converted(one[2], one[1], target, day) for one in amounts]
        costs = [self._converted(one[3], one[1], target, day) for one in amounts]
        if value is None or None in values or None in costs:
            return Worth(own, None, [], 0, 0)
        known = [one or 0 for one in values]
        price_effect = sum(known) - sum(one or 0 for one in costs)
        # Each part is rounded on its own. The largest one takes the difference, so that they add up to the account.
        largest = max(range(len(known)), key=lambda one: abs(known[one]))
        known[largest] += value - sum(known)
        parts = [
            Part(account, security, currency, amount, one, is_estimate)
            for (security, currency, amount, _, is_estimate), one in zip(amounts, known, strict=True)
        ]
        return Worth(own, value, parts, price_effect, value - price_effect - stored)
