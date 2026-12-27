"""The list of securities. Each has one currency, in which its prices and all its transactions are."""

from pydantic import BaseModel
from sqlalchemy import ColumnElement, exists, not_, select
from sqlalchemy.orm import Session

from pfm.db.models import Currency, Security, SecurityTransaction, SecurityType, Transaction
from pfm.editing import find, in_use, mark_changed, require_free_name
from pfm.errors import Problem
from pfm.fields import Fields, LongText, Name, ShortText
from pfm.ledger import describe_transactions
from pfm.names import comparable, quoted

_HUNDREDTHS = 100


class SecurityFields(Fields):
    name: Name
    symbol: ShortText
    exchange: ShortText
    currency_code: str
    security_type: SecurityType
    is_in_hundredths: bool  # its price is quoted in agorot or cents, or per 100 of the face value of a bond
    whole_shares_only: bool  # a purchase cannot contain a part of a share
    notes: LongText
    is_active: bool


class SecurityChange(SecurityFields):
    version: int


class SecurityDetails(BaseModel):
    id: int
    version: int
    name: str
    symbol: str | None
    exchange: str | None
    currency_code: str
    security_type: SecurityType
    is_in_hundredths: bool
    whole_shares_only: bool
    notes: str | None
    is_active: bool
    has_transactions: bool


def list_securities(session: Session) -> list[SecurityDetails]:
    used = exists().where(SecurityTransaction.security_id == Security.id)
    return [
        SecurityDetails(
            id=one.id, version=one.version, name=one.name, symbol=one.symbol, exchange=one.exchange,
            currency_code=one.currency_code, security_type=one.security_type,
            is_in_hundredths=one.quote_divisor == _HUNDREDTHS, whole_shares_only=one.whole_shares_only,
            notes=one.notes, is_active=one.is_active, has_transactions=has_transactions,
        )
        for one, has_transactions in session.execute(select(Security, used).order_by(Security.id))
    ]  # fmt: skip


def _check(session: Session, fields: SecurityFields, own: Security | None) -> None:
    others = select(Security.name, not_(Security.is_active)).where(Security.id != (own.id if own else 0))
    require_free_name(session, fields.name, "a security", others, "It is inactive. You can activate it again.")
    if fields.symbol is not None:
        same = select(Security).where(Security.id != (own.id if own else 0), Security.symbol.is_not(None))
        for other in session.scalars(same):
            is_same_exchange = comparable(other.exchange or "") == comparable(fields.exchange or "")
            if comparable(other.symbol or "") == comparable(fields.symbol) and is_same_exchange:
                title = f"{quoted(other.name)} already has this symbol."
                raise Problem("symbol_taken", title, "Another exchange can use it as well.", status=409, field="symbol")
    currency = session.get(Currency, fields.currency_code)
    if currency is None or not (currency.is_active or (own and own.currency_code == currency.code)):
        raise Problem("currency_unavailable", "Choose another currency.", status=409, field="currency_code")


def _set(security: Security, fields: SecurityFields) -> None:
    security.name, security.symbol, security.exchange = fields.name, fields.symbol, fields.exchange
    security.currency_code, security.security_type = fields.currency_code, fields.security_type
    security.quote_divisor = _HUNDREDTHS if fields.is_in_hundredths else 1
    security.whole_shares_only = fields.whole_shares_only
    security.notes, security.is_active = fields.notes, fields.is_active


def create_security(session: Session, fields: SecurityFields) -> int:
    _check(session, fields, None)
    security = Security()
    _set(security, fields)
    session.add(security)
    session.flush()
    return security.id


def _concerning(security: Security) -> ColumnElement[bool]:
    return Transaction.id.in_(
        select(SecurityTransaction.transaction_id).where(SecurityTransaction.security_id == security.id)
    )


def change_security(session: Session, security_id: int, change: SecurityChange) -> None:
    security = find(session, Security, security_id, change.version)
    _check(session, change, security)
    before = security.currency_code, security.quote_divisor == _HUNDREDTHS
    if before != (change.currency_code, change.is_in_hundredths):
        uses = describe_transactions(session, _concerning(security))
        if uses:
            is_currency = change.currency_code != security.currency_code
            title = (
                f"The {'currency' if is_currency else 'way of quoting'} is fixed, because transactions depend on it."
            )
            field = "currency_code" if is_currency else "is_in_hundredths"
            raise Problem("security_in_use", title, status=409, details=uses, field=field)
    _set(security, change)
    mark_changed(security)
    session.flush()


def delete_security(session: Session, security_id: int, version: int) -> None:
    """Its prices disappear with it."""
    security = find(session, Security, security_id, version)
    if uses := describe_transactions(session, _concerning(security)):
        title = f"{quoted(security.name)} cannot be deleted, because it is in use."
        raise in_use(title, uses, "You can deactivate it instead. Then it is no longer offered for new entries.")
    session.delete(security)
    session.flush()
