"""The addresses for securities, their prices, investment transactions, and what the investments are worth."""

from fastapi import APIRouter

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.fields import CalendarDate, RecordId
from pfm.investments import performance, portfolio, prices, securities, trades

router = APIRouter()


@router.get("/securities")
def list_securities(context: InContext) -> list[securities.SecurityDetails]:
    with context.database.read() as session:
        return securities.list_securities(session)


@router.post("/securities", status_code=201)
def create_security(fields: securities.SecurityFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=securities.create_security(session, fields))


@router.put("/securities/{security_id}", status_code=204)
def change_security(security_id: RecordId, change: securities.SecurityChange, context: InContext) -> None:
    with context.database.write() as session:
        securities.change_security(session, security_id, change)


@router.delete("/securities/{security_id}", status_code=204)
def delete_security(security_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        securities.delete_security(session, security_id, version)


@router.get("/securities/{security_id}/prices")
def list_prices(security_id: RecordId, context: InContext) -> list[prices.PriceDetails]:
    with context.database.read() as session:
        return prices.list_prices(session, security_id)


@router.put("/security-prices", status_code=204)
def save_prices(fields: prices.PricesOfDay, context: InContext) -> None:
    """All prices of one day together."""
    with context.database.write() as session:
        prices.save_prices(session, fields)


@router.get("/investments/portfolio")
def read_portfolio(day: CalendarDate, context: InContext, account_id: RecordId | None = None) -> portfolio.Portfolio:
    with context.database.read() as session:
        return portfolio.read_portfolio(session, day, account_id)


@router.get("/investments/performance")
def read_performance(
    date_to: CalendarDate, context: InContext, date_from: CalendarDate | None = None, account_id: RecordId | None = None
) -> performance.Performance:
    with context.database.read() as session:
        return performance.read_performance(session, date_from, date_to, account_id)


@router.post("/investments/preview")
def preview_trade(fields: trades.TradePreview, context: InContext) -> trades.Outcome:
    """What a transaction would mean, while it is typed. Changes nothing."""
    with context.database.read() as session:
        return trades.preview_trade(session, fields)


@router.post("/investments/transactions", status_code=201)
def create_trade(fields: trades.NewTrade, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=trades.create_trade(session, fields))


@router.put("/investments/transactions/{transaction_id}", status_code=204)
def change_trade(transaction_id: RecordId, change: trades.TradeChange, context: InContext) -> None:
    with context.database.write() as session:
        trades.change_trade(session, transaction_id, change)
