"""Finding the exchange rate for a day.

Two currencies always have the same order, as banks quote them: 1 USD = 3.65 ILS, and never the other way around.
So there are never two rates that could disagree. For the opposite direction, an amount is divided by the rate.
"""

import datetime
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.db.models import Currency, ExchangeRate
from pfm.money import LARGEST, RATE_PLACES, format_scaled

# Rates are not published on weekends and holidays. An older one is only used if the user agrees.
FRESH_DAYS = 7
# The rate between two other currencies is calculated through this one.
MIDDLE = "ILS"
MANUAL, CALCULATED, ACTUAL = "manual", "calculated", "actual"
# Typed for one entry only, and never stored for others.
TYPED = "typed"
_UNIT = 10**RATE_PLACES
_SHORT = 6  # decimal places of a rate that is only shown


@dataclass(frozen=True)
class Rate:
    """How much of `to_currency` one unit of `from_currency` costs, as a scaled number."""

    from_currency: str
    to_currency: str
    scaled: int
    date: datetime.date
    source: str

    @property
    def pair(self) -> tuple[str, str]:
        return self.from_currency, self.to_currency

    def factor(self, currency: str) -> Fraction:
        """An amount in this currency, multiplied by this, is its value in the other one."""
        rate = Fraction(self.scaled, _UNIT)
        return rate if currency == self.from_currency else 1 / rate

    def is_old(self, day: datetime.date) -> bool:
        return (day - self.date).days > FRESH_DAYS


class RateDetails(BaseModel):
    from_currency: str
    to_currency: str
    rate: str
    date: datetime.date | None  # None if it follows from two amounts
    source: str  # "typed", "manual", "calculated", "actual" or a provider
    is_old: bool

    @classmethod
    def of(cls, rate: Rate, day: datetime.date) -> RateDetails:
        """As a transaction or a total of this day sees it."""
        return cls(
            from_currency=rate.from_currency, to_currency=rate.to_currency, rate=rate_text(rate.scaled),
            date=rate.date, source=rate.source, is_old=rate.is_old(day),
        )  # fmt: skip


def rate_text(scaled: int, places: int = RATE_PLACES) -> str:
    """With at least four decimal places, and more only if they are needed."""
    whole, _, decimals = format_scaled(scaled, places).partition(".")
    return f"{whole}.{decimals.rstrip('0').ljust(4, '0')}"


def _scaled(rate: Fraction, places: int = RATE_PLACES) -> int:
    return int(rate * 10**places + Fraction(1, 2))


class RateBook:
    """The stored rates, for as long as one question or one change takes."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._order = dict(session.execute(select(Currency.code, Currency.sort_order)).all())
        self._known: dict[tuple[str, str, datetime.date], Rate | None] = {}

    def pair(self, one: str, other: str) -> tuple[str, str]:
        """In the order in which rates are quoted."""
        return (one, other) if self._order[one] > self._order[other] else (other, one)

    def _stored(self, one: str, other: str, day: datetime.date) -> Rate | None:
        from_currency, to_currency = self.pair(one, other)
        newest = self._session.scalar(
            select(ExchangeRate)
            .where(ExchangeRate.from_currency == from_currency, ExchangeRate.to_currency == to_currency)
            .where(ExchangeRate.rate_date <= day)
            .order_by(ExchangeRate.rate_date.desc())
            .limit(1)
        )
        if newest is None:
            return None
        return Rate(from_currency, to_currency, newest.rate_e10, newest.rate_date, newest.source)

    def _calculated(self, one: str, other: str, day: datetime.date) -> Rate | None:
        first, second = self.pair(one, other)
        if MIDDLE in {first, second}:
            return None
        first_rate, second_rate = self.newest(first, MIDDLE, day), self.newest(second, MIDDLE, day)
        if first_rate is None or second_rate is None:
            return None
        scaled = _scaled(first_rate.factor(first) / second_rate.factor(second))
        if not 0 < scaled <= LARGEST:
            return None
        return Rate(first, second, scaled, min(first_rate.date, second_rate.date), CALCULATED)

    def newest(self, one: str, other: str, day: datetime.date) -> Rate | None:
        """The newest rate on or before this day. If there are two of the same age, the stored one counts."""
        key = (*self.pair(one, other), day)
        if key not in self._known:
            found = [self._stored(one, other, day), self._calculated(one, other, day)]
            self._known[key] = max((rate for rate in found if rate), key=lambda rate: rate.date, default=None)
        return self._known[key]

    def onward(self, rate: Rate, currencies: Iterable[str], base: str, day: datetime.date) -> Rate | None:
        """The rate into a new base currency that keeps a recorded rate, such as one that the user typed."""
        currency = next(one for one in currencies if one in rate.pair)
        middle = next(one for one in rate.pair if one != currency)
        rest = self.fresh(middle, base, day)
        if rest is None:
            return None
        first, second = self.pair(currency, base)
        factor = rate.factor(currency) * rest.factor(middle)
        scaled = _scaled(factor if first == currency else 1 / factor)
        return Rate(first, second, scaled, min(rate.date, rest.date), CALCULATED) if 0 < scaled <= LARGEST else None

    def fresh(self, one: str, other: str, day: datetime.date) -> Rate | None:
        """A rate that may be used without asking."""
        rate = self.newest(one, other, day)
        return None if rate is None or rate.is_old(day) else rate


def actual_rate(book: RateBook, one: tuple[str, int], other: tuple[str, int]) -> RateDetails:
    """What an exchange really cost, from its two amounts. It is only shown, and never used to calculate."""
    amounts = {currency: abs(amount) for currency, amount in (one, other)}
    from_currency, to_currency = book.pair(one[0], other[0])
    rate = _scaled(Fraction(amounts[to_currency], amounts[from_currency]), _SHORT)
    return RateDetails(
        from_currency=from_currency, to_currency=to_currency, rate=rate_text(rate, _SHORT), date=None,
        source=ACTUAL, is_old=False,
    )  # fmt: skip
