"""The addresses for exchange rates."""

import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from pfm import currencies, ledger
from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.currencies import providers
from pfm.db.models import Currency
from pfm.errors import Problem
from pfm.fields import CalendarDate, Fields, MoneyText, RecordId, to_minor, to_text
from pfm.money import AmountError, convert
from pfm.preferences import read_preferences

router = APIRouter()


class Wanted(Fields):
    from_currency: str
    to_currency: str
    date: CalendarDate
    amount: MoneyText | None = None


class Proposal(BaseModel):
    """The newest rate on or before a day. If it is old, the user has to confirm it."""

    rate: currencies.RateDetails | None
    value: str | None  # of the amount, in the other currency


@router.get("/rates")
def list_rates(
    context: InContext, currency: str | None = None, limit: Annotated[int, Query(ge=1, le=1000)] = 200
) -> currencies.StoredRates:
    with context.database.read() as session:
        return currencies.list_rates(session, currency, limit)


@router.put("/rates")
def save_rate(fields: currencies.RateFields, context: InContext) -> Saved:
    """A typed rate. It replaces the one of the same day."""
    with context.database.write() as session:
        return Saved(id=currencies.save_rate(session, fields))


@router.delete("/rates/{rate_id}", status_code=204)
def delete_rate(rate_id: RecordId, context: InContext) -> None:
    with context.database.write() as session:
        currencies.delete_rate(session, rate_id)


@router.get("/rates/proposal")
def propose_rate(wanted: Annotated[Wanted, Query()], context: InContext) -> Proposal:
    with context.database.read() as session:
        pair = {wanted.from_currency, wanted.to_currency}
        if len(pair & set(session.scalars(select(Currency.code)))) != 2:
            raise Problem("currency_unavailable", "Choose another currency.", status=409)
        rate = currencies.RateBook(session).newest(wanted.from_currency, wanted.to_currency, wanted.date)
    value = None
    if rate is not None and wanted.amount is not None:
        try:
            value = to_text(convert([to_minor(wanted.amount)], rate.factor(wanted.from_currency))[0])
        except AmountError:
            value = None  # too large to be a proposal
    return Proposal(rate=None if rate is None else currencies.RateDetails.of(rate, wanted.date), value=value)


@router.post("/rates/download")
def download_rates(period: currencies.DownloadFields, context: InContext) -> currencies.Downloaded:
    """Ask the provider for the rates of all currencies. Nothing else about the user is sent."""
    provider = providers.PROVIDER
    with context.database.read() as session:
        codes = session.scalars(select(Currency.code).order_by(Currency.sort_order)).all()
    last = min(period.date_to, datetime.date.today())  # noqa: DTZ011
    if last < period.date_from:
        return currencies.Downloaded(added=0, kept=0)
    rates = provider.download([code for code in codes if code != provider.currency], period.date_from, last)
    with context.database.write() as session:
        return currencies.save_downloaded(session, provider.source, rates)


@router.get("/rates/missing")
def missing_rates(context: InContext) -> ledger.Revaluation:
    """The entries without a value, and for which of them there is still no rate."""
    with context.database.read() as session:
        base = read_preferences(session).base_currency
        return ledger.revalue(session, base, only_missing=True, save=False)


@router.post("/rates/missing")
def use_stored_rates(context: InContext) -> ledger.Revaluation:
    """Give entries without a value the stored rate of their day. An entry that has a value is left alone."""
    with context.database.write() as session:
        base = read_preferences(session).base_currency
        return ledger.revalue(session, base, only_missing=True, save=True)
