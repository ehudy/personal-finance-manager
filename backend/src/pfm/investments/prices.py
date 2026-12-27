"""Prices that the user typed, and those of purchases and sales. There is no automatic download."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.db.models import Security, SecurityPrice, SecurityTransaction, Transaction
from pfm.editing import find
from pfm.fields import CalendarDate, Fields, PriceText, RecordId, to_price
from pfm.money import LARGEST, PRICE_PLACES, QUANTITY_PLACES, AmountError, price_text

_PRICED = ("buy", "sell", "reinvest")
_CENTS = Fraction(100, 10 ** (PRICE_PLACES + QUANTITY_PLACES))


@dataclass(frozen=True)
class Price:
    """As quoted on its day. After a split, an older price is worth more or fewer of the new shares."""

    scaled: int
    day: date
    ratio: Fraction  # new shares for each share of that day
    divisor: int

    def value_of(self, quantity: int) -> int:
        """What these shares are worth, rounded once."""
        value = int(Fraction(self.scaled * quantity) / self.ratio / self.divisor * _CENTS + Fraction(1, 2))
        if value > LARGEST:
            raise AmountError("the value is too large")
        return value

    @property
    def per_share(self) -> int:
        """In the way in which it is quoted, for a share of today."""
        return int(self.scaled / self.ratio + Fraction(1, 2))


class PriceBook:
    """The prices of some securities, for as long as one question takes."""

    def __init__(self, session: Session, security_ids: Collection[int]) -> None:
        wanted = SecurityPrice.security_id.in_(security_ids)
        self._prices: dict[int, list[tuple[date, int]]] = {}
        prices = select(SecurityPrice).where(wanted).order_by(SecurityPrice.price_date)
        for one in session.scalars(prices):
            self._prices.setdefault(one.security_id, []).append((one.price_date, one.price_e8))
        splits = (
            select(SecurityTransaction, Transaction.txn_date)
            .join(Transaction, Transaction.id == SecurityTransaction.transaction_id)
            .where(Transaction.kind == "split", Transaction.deleted_at.is_(None))
            .where(SecurityTransaction.security_id.in_(security_ids))
        )
        self._splits: dict[int, list[tuple[date, Fraction]]] = {}
        for facts, day in session.execute(splits):
            ratio = Fraction(facts.split_new or 1, facts.split_old or 1)
            self._splits.setdefault(facts.security_id or 0, []).append((day, ratio))
        securities = select(Security.id, Security.quote_divisor).where(Security.id.in_(security_ids))
        self._divisors = dict(session.execute(securities).all())

    def newest(self, security_id: int, day: date) -> Price | None:
        """The newest price on or before the day."""
        found = [one for one in self._prices.get(security_id, []) if one[0] <= day]
        if not found:
            return None
        quoted_on, scaled = found[-1]
        ratio = Fraction(1)
        for split_day, one in self._splits.get(security_id, []):
            if quoted_on < split_day <= day:
                ratio *= one
        return Price(scaled, quoted_on, ratio, self._divisors[security_id])


class PriceDetails(BaseModel):
    date: date
    price: str
    source: str  # "manual", "trade" or "import"


class TypedPrice(Fields):
    security_id: RecordId
    price: PriceText | None  # None removes the price of this day


class PricesOfDay(Fields):
    date: CalendarDate
    prices: list[TypedPrice] = Field(max_length=1000)


def list_prices(session: Session, security_id: int) -> list[PriceDetails]:
    """The latest first."""
    security = find(session, Security, security_id)
    query = select(SecurityPrice).where(SecurityPrice.security_id == security.id)
    return [
        PriceDetails(date=one.price_date, price=price_text(one.price_e8), source=one.source)
        for one in session.scalars(query.order_by(SecurityPrice.price_date.desc()))
    ]


def _price_of(session: Session, security_id: int, day: date) -> SecurityPrice | None:
    own = SecurityPrice.security_id == security_id, SecurityPrice.price_date == day
    return session.scalar(select(SecurityPrice).where(*own))


def save_prices(session: Session, fields: PricesOfDay) -> None:
    """What the user typed always counts, and replaces the price of a purchase or sale on the same day."""
    for one in fields.prices:
        security = find(session, Security, one.security_id)
        known = _price_of(session, security.id, fields.date)
        if one.price is None:
            if known is not None and known.source != "trade":
                session.delete(known)
                session.flush()
            record_trade_prices(session, {security.id: {fields.date}})
            continue
        known = known or SecurityPrice(security_id=security.id, price_date=fields.date)
        known.price_e8, known.source, known.updated_at = to_price(one.price), "manual", now()
        session.add(known)
        session.flush()


def record_trade_prices(session: Session, days: Mapping[int, Collection[date]]) -> None:
    """The price of the last purchase or sale of a day, unless the user typed another one for it."""
    for security_id, own_days in days.items():
        for day in own_days:
            is_trade = SecurityPrice.source == "trade"
            session.execute(
                delete(SecurityPrice).where(
                    SecurityPrice.security_id == security_id, SecurityPrice.price_date == day, is_trade
                )
            )
            last = session.scalar(
                select(SecurityTransaction.price_e8)
                .join(Transaction, Transaction.id == SecurityTransaction.transaction_id)
                .where(SecurityTransaction.security_id == security_id, SecurityTransaction.price_e8.is_not(None))
                .where(Transaction.txn_date == day, Transaction.kind.in_(_PRICED), Transaction.deleted_at.is_(None))
                .order_by(Transaction.day_seq.desc(), Transaction.id.desc())
                .limit(1)
            )
            if last is not None and _price_of(session, security_id, day) is None:
                session.add(SecurityPrice(security_id=security_id, price_date=day, price_e8=last, source="trade"))
            session.flush()
