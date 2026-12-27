"""The stored exchange rates: typed by the user, or downloaded on request."""

import datetime
from collections.abc import Iterable
from typing import Self

from pydantic import BaseModel, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfm.currencies.providers import DownloadedRate
from pfm.currencies.rates import MANUAL, RateBook, rate_text
from pfm.db.models import Currency, ExchangeRate
from pfm.errors import Problem
from pfm.fields import CalendarDate, Fields, RateText, to_rate


class RateFields(Fields):
    """The rate of one day. If there is already one for this day, it is replaced."""

    from_currency: str
    to_currency: str
    date: CalendarDate
    rate: RateText


class DownloadFields(Fields):
    date_from: CalendarDate
    date_to: CalendarDate

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.date_from > self.date_to:
            raise ValueError("the first day comes after the last one")
        return self


class StoredRate(BaseModel):
    id: int
    from_currency: str
    to_currency: str
    date: datetime.date
    rate: str
    source: str


class StoredRates(BaseModel):
    count: int  # of all that fit
    rates: list[StoredRate]


class Downloaded(BaseModel):
    added: int
    kept: int  # typed ones, which are never replaced


def list_rates(session: Session, currency: str | None, limit: int) -> StoredRates:
    """The latest first."""
    fits = (
        [] if currency is None else [(ExchangeRate.from_currency == currency) | (ExchangeRate.to_currency == currency)]
    )
    query = (
        select(ExchangeRate)
        .join(Currency, Currency.code == ExchangeRate.from_currency)
        .where(*fits)
        .order_by(ExchangeRate.rate_date.desc(), Currency.sort_order, ExchangeRate.id)
        .limit(limit)
    )
    return StoredRates(
        count=session.scalar(select(func.count()).select_from(ExchangeRate).where(*fits)) or 0,
        rates=[
            StoredRate(
                id=one.id, from_currency=one.from_currency, to_currency=one.to_currency, date=one.rate_date,
                rate=rate_text(one.rate_e10), source=one.source,
            )
            for one in session.scalars(query)
        ],
    )  # fmt: skip


def _of_day(session: Session, from_currency: str, to_currency: str, day: datetime.date) -> ExchangeRate | None:
    return session.scalar(
        select(ExchangeRate).where(
            ExchangeRate.from_currency == from_currency,
            ExchangeRate.to_currency == to_currency,
            ExchangeRate.rate_date == day,
        )
    )


def save_rate(session: Session, fields: RateFields) -> int:
    """A rate that the user typed."""
    known = set(session.scalars(select(Currency.code)))
    pair = (fields.from_currency, fields.to_currency)
    if len(known & set(pair)) != 2 or RateBook(session).pair(*pair) != pair:
        raise Problem("currency_unavailable", "Choose another currency.", status=409, field="from_currency")
    rate = _of_day(session, *pair, fields.date) or ExchangeRate(
        from_currency=pair[0], to_currency=pair[1], rate_date=fields.date
    )
    rate.rate_e10, rate.source = to_rate(fields.rate), MANUAL
    session.add(rate)
    session.flush()
    return rate.id


def delete_rate(session: Session, rate_id: int) -> None:
    """Transactions keep the rate that they used. Deleting it twice does no harm."""
    if rate := session.get(ExchangeRate, rate_id):
        session.delete(rate)


def save_downloaded(session: Session, source: str, rates: Iterable[DownloadedRate]) -> Downloaded:
    added = kept = 0
    for one in rates:
        rate = _of_day(session, one.from_currency, one.to_currency, one.date)
        if rate is None:
            session.add(
                ExchangeRate(
                    from_currency=one.from_currency, to_currency=one.to_currency, rate_date=one.date,
                    rate_e10=one.scaled, source=source,
                )
            )  # fmt: skip
            added += 1
        elif rate.source == MANUAL:
            kept += 1
        else:
            rate.rate_e10, rate.source = one.scaled, source  # the provider may have corrected it
    session.flush()
    return Downloaded(added=added, kept=kept)
