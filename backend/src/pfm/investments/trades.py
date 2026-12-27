"""What the user types about an investment transaction, and how the ledger gets it."""

import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from typing import Literal, cast

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.currencies import TYPED, Rate, RateBook, RateDetails, actual_rate
from pfm.db.models import Account, AccountType, Category, Security, SecurityTransaction, Transaction
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import (
    CalendarDate,
    Comment,
    Fields,
    PositiveMoney,
    PriceText,
    QuantityText,
    RateText,
    RecordId,
    ShortText,
    to_minor,
    to_price,
    to_quantity,
    to_rate,
    to_text,
)
from pfm.investments.prices import record_trade_prices
from pfm.money import (
    LARGEST,
    MONEY_PLACES,
    PRICE_PLACES,
    QUANTITY_PLACES,
    AmountError,
    convert,
    multiply,
    price_text,
    quantity_text,
)
from pfm.names import quoted
from pfm.preferences import read_preferences

Action = Literal[
    "buy", "sell", "dividend", "reinvest", "interest", "fee", "shares_in", "shares_out", "share_transfer", "split",
]  # fmt: skip
Method = Literal["fifo", "lifo", "average", "specific"]
Calculated = Literal["quantity", "price", "commission"]

_WITH_QUANTITY = {"buy", "sell", "reinvest", "shares_in", "shares_out", "share_transfer"}
_WITH_PRICE = {"buy", "sell", "reinvest"}
_WITH_AMOUNT = {*_WITH_PRICE, "dividend", "interest", "fee", "shares_in"}
_WITH_FEE_ACCOUNT = {"buy", "sell"}
_WITH_TAX = {"sell", "dividend", "reinvest", "interest"}
_TAKES = {"sell", "shares_out", "share_transfer"}


class LotChoice(Fields):
    lot_id: RecordId
    quantity: QuantityText


class TradeFields(Fields):
    """Which fields count depends on the action. All amounts are in the currency of the security, and positive."""

    kind: Action
    account_id: RecordId | None  # None for a split, which applies to every account
    date: CalendarDate
    security_id: RecordId | None  # None for interest and fees of the whole account
    to_account_id: RecordId | None
    quantity: QuantityText | None
    price: PriceText | None
    amount: PositiveMoney | None  # before commission and tax. It follows from quantity and price if it is missing
    commission: PositiveMoney
    total: PositiveMoney | None  # after the commission. It counts only if one of the others follows from it
    calculated: Calculated | None  # which one follows from the other three. Usually, it is the total
    fee_account_id: RecordId | None  # that pays the commission. None if it is paid together with the shares
    # What that account pays, if it has another currency. Then either this or the commission is enough.
    fee_amount: PositiveMoney | None
    tax_withheld: PositiveMoney
    cost_method: Method | None  # None for the usual one of the account
    lots: list[LotChoice] = Field(max_length=1000)  # with the method "specific"
    chooses_again: bool  # take the shares anew, for example after an older purchase was added
    acquired_on: CalendarDate | None
    split_new: int | None = Field(ge=1, le=1_000_000)
    split_old: int | None = Field(ge=1, le=1_000_000)
    cash_account_id: RecordId | None  # None for the usual one of the account
    cash_amount: PositiveMoney | None  # what that account pays or receives, if it has another currency
    category_id: RecordId | None
    reference: ShortText
    comment: Comment
    rate: RateText | None  # into the base currency, typed for this transaction


class NewTrade(TradeFields):
    request_id: uuid.UUID  # also the number of its draft
    confirmed: str | None


class TradeChange(TradeFields):
    version: int
    confirmed: str | None


class TradePreview(TradeFields):
    transaction_id: RecordId | None  # that is being changed


class LotDetails(BaseModel):
    """Shares that were bought together."""

    lot_id: int
    acquired_on: date
    quantity: str  # what is there
    cost: str
    taken: str | None  # by this transaction
    taken_cost: str | None


class Outcome(BaseModel):
    """What the transaction means, while it is typed."""

    quantity: str | None
    amount: str | None
    price: str | None
    commission: str | None  # in the currency of the security, like the others
    total: str | None  # after the commission, before tax
    rounding: str | None  # by how much the amount is larger than quantity times price, if they differ
    left_over: str | None  # of the typed total, because only whole shares can be bought
    fee_amount: str | None  # what another account pays, in its own currency
    fee_rate: RateDetails | None  # between that currency and the one of the security
    net: str | None  # what the cash account receives, or pays if it is negative, in the currency of the security
    cost: str | None  # of the shares that leave
    gain: str | None
    quantity_before: str | None  # in the account, or everywhere in the case of a split
    quantity_after: str | None
    cost_method: Method | None
    lots: list[LotDetails]
    effects: list[str]  # on later transactions


def _missing(field: str, what: str) -> Problem:
    return Problem("incomplete", f"Enter {what}.", field=field)


def _investment_account(session: Session, account_id: int | None, field: str, day: date) -> Account:
    if account_id is None:
        raise _missing(field, "an investment account")
    account = session.get(Account, account_id)
    if account is None or account.holdings_ledger_id is None:
        raise Problem("account_unavailable", "Choose an investment account.", status=409, field=field)
    ledger.require_open(session, day, account.ledger_account_id)
    return account


def _security(session: Session, security_id: int, earlier: SecurityTransaction | None) -> Security:
    security = session.get(Security, security_id)
    if security is None:
        raise Problem("security_unavailable", "This security no longer exists.", status=409, field="security")
    if not security.is_active and (earlier is None or earlier.security_id != security.id):
        title = f"The security {quoted(security.name)} is inactive."
        raise Problem("security_unavailable", title, "Choose another one.", status=409, field="security")
    return security


def _worth(quantity: int, price: int, security: Security) -> int:
    """Quantity times price, rounded once."""
    try:
        places = PRICE_PLACES + (2 if security.quote_divisor == 100 else 0)
        return multiply(quantity, QUANTITY_PLACES, price, places, MONEY_PLACES)
    except AmountError:
        raise Problem("too_large", "Quantity times price is too large.", field="price") from None


def _divided(amount: int, by: int, security: Security) -> Fraction:
    """The price that belongs to an amount and a quantity, or the other way around, as a scaled number."""
    return Fraction(amount * security.quote_divisor * 10 ** (QUANTITY_PLACES + PRICE_PLACES - MONEY_PLACES), by)


def _price_of(amount: int, quantity: int, security: Security) -> int:
    price = int(_divided(amount, quantity, security) + Fraction(1, 2))
    if price > LARGEST:
        raise Problem("too_large", "The price per share is too large.", "Check the quantity.", field="quantity")
    return price


def _gross(fields: TradeFields, quantity: int, security: Security) -> tuple[int, int]:
    """Amount and price. One of them is enough. If both are typed, the amount counts, as the broker calculated it."""
    price = None if fields.price is None else to_price(fields.price)
    exact = None if price is None else _worth(quantity, price, security)
    if fields.amount is None:
        if exact is None or price is None:
            raise _missing("price", "the price or the amount")
        return exact, price
    amount = to_minor(fields.amount)
    if exact is None or price is None:
        price = _price_of(amount, quantity, security)
    elif abs(exact - amount) * 100 > max(amount, exact) and abs(exact - amount) > 1:
        title = f"Quantity times price is {to_text(exact)}, and not {to_text(amount)}."
        advice = "Correct one of the three. For a security quoted in agorot, this has to be set in its details."
        raise Problem("amount_differs", title, advice, field="amount")
    return amount, price


@dataclass(frozen=True)
class _Shares:
    """The four values of a purchase or sale. The total follows from the others."""

    quantity: int
    price: int
    gross: int
    commission: int
    left_over: int | None = None


def _shares(fields: TradeFields, security: Security, commission: int) -> _Shares:
    """What was typed, and the one value that follows from the others. Nothing is calculated from a calculated one."""
    calculated, sign = fields.calculated, -1 if fields.kind == "sell" else 1
    if fields.quantity is None and calculated != "quantity":
        raise _missing("quantity", "the quantity")
    quantity = 0 if fields.quantity is None else to_quantity(fields.quantity)
    if calculated is None:
        gross, price = _gross(fields, quantity, security)
        return _Shares(quantity, price, gross, commission)
    if fields.total is None:
        raise _missing("total", "the total")
    if fields.price is None and calculated != "price":
        raise _missing("price", "the price")
    total, price = to_minor(fields.total), 0 if fields.price is None else to_price(fields.price)
    if calculated == "commission":
        gross = _worth(quantity, price, security)
        commission = sign * (total - gross)
        if commission < 0:
            title = f"Shares × price is {to_text(gross)}, so the total cannot be {to_text(total)}."
            advice = "The commission would be negative. Check the shares, the price and the total."
            raise Problem("negative_result", title, advice, field="total")
        return _Shares(quantity, price, gross, commission)
    gross = total - sign * commission
    if gross <= 0:
        title = "Nothing remains of the total for the shares."
        raise Problem("negative_result", title, "The total contains the commission. Check both.", field="total")
    if calculated == "price":
        return _Shares(quantity, _price_of(gross, quantity, security), gross, commission)
    if price == 0:
        title = "With a price of zero, the number of shares cannot be calculated."
        raise Problem("division_by_zero", title, field="price")
    exact, whole = _divided(gross, price, security), 10**QUANTITY_PLACES
    quantity = int(exact / whole) * whole if security.whole_shares_only else int(exact + Fraction(1, 2))
    if quantity == 0:
        raise Problem("too_small", "This total is not enough for a single share.", "Check the price.", field="total")
    if quantity > LARGEST:
        raise Problem("too_large", "The number of shares is too large.", "Check the price.", field="price")
    if not security.whole_shares_only:
        return _Shares(quantity, price, gross, commission)
    paid = _worth(quantity, price, security)
    return _Shares(quantity, price, paid, commission, gross - paid)


def _require_whole(fields: TradeFields, quantity: int, security: Security, before: SecurityTransaction | None) -> None:
    """Fractions come from splits and reinvested dividends, so only a purchase is refused."""
    is_new = before is None or (before.security_id, before.quantity_e8) != (security.id, quantity)
    if fields.kind == "buy" and security.whole_shares_only and quantity % 10**QUANTITY_PLACES and is_new:
        title = f"Of {quoted(security.name)}, only whole shares can be bought."
        raise Problem("whole_shares", title, "This is set in the details of the security.", field="quantity")


def _method(session: Session, fields: TradeFields, account: Account) -> str | None:
    if fields.kind not in _TAKES:
        return None
    return fields.cost_method or account.cost_method or read_preferences(session).cost_method


def _lots(fields: TradeFields, facts: SecurityTransaction) -> tuple[tuple[int, int], ...]:
    if facts.cost_method != "specific":
        return ()
    lots = tuple((one.lot_id, to_quantity(one.quantity)) for one in fields.lots)
    total, wanted = sum(quantity for _, quantity in lots), facts.quantity_e8 or 0
    if len({number for number, _ in lots}) != len(lots):
        raise Problem("lots_wrong", "Each purchase can be chosen only once.", field="lots")
    if total != wanted:
        title = f"The chosen purchases contain {quantity_text(total)} shares, and not {quantity_text(wanted)}."
        raise Problem("lots_wrong", title, "Choose which shares it takes.", field="lots")
    return lots


def _category(session: Session, fields: TradeFields, earlier: Transaction | None) -> int | None:
    if fields.kind not in {"interest", "fee"}:
        return None
    wanted = "income" if fields.kind == "interest" else "expense"
    category = session.get(Category, fields.category_id) if fields.category_id is not None else None
    if category is None:
        raise _missing("category", f"an {wanted} category")
    if category.kind != wanted:
        raise Problem("category_unavailable", f"Choose an {wanted} category.", status=409, field="category")
    used = {posting.ledger_account_id for posting in earlier.postings} if earlier else set()
    main = session.get(Category, category.parent_id) if category.parent_id else None
    if not (category.is_active and (main is None or main.is_active)) and category.ledger_account_id not in used:
        title = f"The category {quoted(category.name)} is inactive."
        raise Problem("category_unavailable", title, "Choose another one.", status=409, field="category")
    return category.ledger_account_id


def _paying(session: Session, number: int, own: Account, field: str, earlier: Transaction | None) -> Account:
    """An account that pays for shares or for a commission: the investment account itself, or for example a bank."""
    account = own if number == own.id else session.get(Account, number)
    if account is None:
        raise Problem("account_unavailable", "This account no longer exists.", status=409, field=field)
    used = {posting.ledger_account_id for posting in earlier.postings} if earlier else set()
    if account is own and own.cash_mode == "linked" and own.ledger_account_id not in used:
        title = f"{quoted(own.name)} keeps no cash of its own."
        raise Problem("account_unavailable", title, "Choose the linked account.", status=409, field=field)
    if account is not own and session.get_one(AccountType, account.account_type_id).behavior != "standard":
        title = f"{quoted(account.name)} cannot pay for securities."
        raise Problem("account_unavailable", title, "Choose a bank account.", status=409, field=field)
    return account


def _cash_account(session: Session, fields: TradeFields, own: Account, earlier: Transaction | None) -> Account:
    """Usually the investment account itself, or the one that is linked with it."""
    number = fields.cash_account_id or own.linked_account_id or own.id
    return _paying(session, number, own, "cash_account", earlier)


def _fee_rate(
    session: Session, fields: TradeFields, one: str, other: str, currency: str, earlier: Transaction | None
) -> Rate | None:  # fmt: skip
    """Between the currencies of the fee and of the security: typed, recorded with the transaction, or of the day."""
    book, base = RateBook(session), read_preferences(session).base_currency
    pair = book.pair(one, other)
    if fields.rate is not None and currency != base and pair == book.pair(currency, base):
        return Rate(*pair, to_rate(fields.rate), fields.date, TYPED)
    for rate in ledger.recorded_rates(earlier) if earlier and earlier.txn_date == fields.date else ():
        if rate.pair == pair and rate.source != TYPED:
            return rate
    return book.fresh(one, other, fields.date)


def _with_fee(
    session: Session, fields: TradeFields, own: Account, security: Security, earlier: Transaction | None
) -> tuple[_Shares, ledger.Fee | None, int | None]:
    """The shares with their commission, and if another account pays it: what, and the number of that account."""
    commission, currency = to_minor(fields.commission), security.currency_code
    if fields.fee_account_id is None or fields.kind not in _WITH_FEE_ACCOUNT:
        return _shares(fields, security, commission), None, None
    cash = _cash_account(session, fields, own, earlier)
    account = _paying(session, fields.fee_account_id, own, "fee_account", earlier)
    paid, is_apart = to_minor(fields.fee_amount) if fields.fee_amount is not None else 0, account is not cash
    if account.currency_code == currency:
        shares = _shares(fields, security, commission)
        if not is_apart or shares.commission == 0:
            return shares, None, None  # as if no account had been chosen
        return shares, ledger.Fee(account.ledger_account_id, currency, shares.commission, is_apart), account.id
    rate = _fee_rate(session, fields, account.currency_code, currency, currency, earlier)

    def converted(amount: int, source: str, field: str) -> int:
        if rate is None:
            title = f"There is no exchange rate between {account.currency_code} and {currency} for this day."
            advice = f"Enter the commission in {account.currency_code} and also in {currency}."
            raise Problem("rate_missing", title, advice, status=409, field=field)
        try:
            return convert([amount], rate.factor(source))[0]
        except AmountError:
            raise Problem("too_large", "The commission is too large.", field=field) from None

    if paid and not commission and fields.calculated != "commission":
        commission = converted(paid, account.currency_code, "commission")
    shares = _shares(fields, security, commission)
    if shares.commission == 0 and fields.calculated == "commission" and paid:
        title = "The total is shares × price, so it contains no commission."
        raise Problem("negative_result", title, "Check the total.", field="total")
    if not paid and not shares.commission:
        return shares, None, None
    if not paid:
        paid = converted(shares.commission, currency, "fee_amount")
        if paid == 0:
            raise _missing("fee_amount", f"what {quoted(account.name)} pays")
    elif rate and converted(paid, account.currency_code, "commission") != shares.commission:
        rate = None  # both were typed, as the bank and the broker say
    return shares, ledger.Fee(account.ledger_account_id, account.currency_code, paid, is_apart, rate), account.id


def _cash(
    session: Session, fields: TradeFields, own: Account, trade: ledger.Trade, earlier: Transaction | None
) -> ledger.Cash | None:
    if fields.kind not in ledger.WITH_CASH:
        return None
    account = _cash_account(session, fields, own, earlier)
    if account.currency_code == trade.currency:
        return ledger.Cash(account.ledger_account_id, account.currency_code)
    net = ledger.net_cash(trade)
    amount = to_minor(fields.cash_amount) if fields.cash_amount is not None else 0
    if net == 0:
        if fields.kind != "sell":
            title = "Without any cash, this cannot be recorded in an account of another currency."
            raise Problem("no_cash", title, status=409, field="cash_account")
        return ledger.Cash(account.ledger_account_id, account.currency_code)
    if amount == 0:
        title = f"{quoted(account.name)} is in {account.currency_code}, and the security in {trade.currency}."
        verb = "receives" if net > 0 else "pays"
        advice = f"Enter how much {quoted(account.name)} {verb}, in {account.currency_code}."
        raise Problem("cash_amount_missing", title, advice, status=409, field="cash_amount")
    paid = amount if net > 0 else -amount
    if trade.fee and not trade.fee.is_apart:  # the same account pays both, and they are typed one by one
        paid -= trade.fee.amount
        if (paid > 0) != (net > 0) or paid == 0:
            title = "The commission is larger than what the shares bring."
            raise Problem("negative_result", title, "Check both amounts.", field="fee_amount")
    return ledger.Cash(account.ledger_account_id, account.currency_code, paid)


def _trade(session: Session, fields: TradeFields, earlier: Transaction | None) -> ledger.Trade:
    kind, before = fields.kind, session.get(SecurityTransaction, earlier.id) if earlier else None
    if fields.security_id is None and kind not in {"interest", "fee"}:
        raise _missing("security", "a security")
    security = None if fields.security_id is None else _security(session, fields.security_id, before)
    facts = SecurityTransaction(security_id=fields.security_id, commission_minor=0, tax_withheld_minor=0)
    if kind == "split":
        assert security is not None
        if fields.split_new is None or fields.split_old is None:
            raise _missing("split_new", "the ratio")
        if fields.split_new == fields.split_old:
            raise Problem("no_split", "This ratio changes nothing.", field="split_new")
        facts.split_new, facts.split_old = fields.split_new, fields.split_old
        return ledger.Trade(
            kind, fields.date, facts, security.currency_code, reference=fields.reference, memo=fields.comment
        )

    own = _investment_account(session, fields.account_id, "account", fields.date)
    facts.account_id, fee = own.id, None
    if kind in _WITH_PRICE:
        assert security is not None
        shares, fee, facts.fee_account_id = _with_fee(session, fields, own, security, earlier)
        _require_whole(fields, shares.quantity, security, before)
        facts.quantity_e8, facts.price_e8 = shares.quantity, shares.price
        facts.gross_minor, facts.commission_minor = shares.gross, shares.commission
        facts.fee_minor = fee.amount if fee else None
    elif kind in _WITH_QUANTITY:
        if fields.quantity is None:
            raise _missing("quantity", "the quantity")
        facts.quantity_e8 = to_quantity(fields.quantity)
    if kind in _WITH_AMOUNT and kind not in _WITH_PRICE:
        if fields.amount is None:
            raise _missing("amount", "what the shares cost" if kind == "shares_in" else "the amount")
        facts.gross_minor = to_minor(fields.amount)
    if kind in _WITH_TAX:
        facts.tax_withheld_minor = to_minor(fields.tax_withheld)
    if kind in {"dividend", "interest", "fee", "reinvest"} and not facts.gross_minor:
        raise _missing("amount", "an amount larger than zero")
    if kind in {"dividend", "interest"} and facts.tax_withheld_minor > (facts.gross_minor or 0):
        raise Problem("tax_too_large", "The tax is larger than the amount before tax.", field="tax_withheld")
    if kind == "shares_in":
        facts.acquired_on = fields.acquired_on or fields.date
        if facts.acquired_on > fields.date:
            title = "The original purchase cannot be later than the day on which the shares are added."
            raise Problem("acquired_later", title, field="acquired_on")
    if kind == "share_transfer":
        other = _investment_account(session, fields.to_account_id, "to_account", fields.date)
        if other is own:
            title = f"{quoted(own.name)} cannot transfer shares to itself."
            raise Problem("same_account", title, "Choose another account.", field="to_account")
        facts.to_account_id = other.id
    facts.cost_method = _method(session, fields, own)
    trade = ledger.Trade(
        kind, fields.date, facts, security.currency_code if security else own.currency_code,
        reference=fields.reference, memo=fields.comment,
        category_ledger=_category(session, fields, earlier), rate=None if fields.rate is None else to_rate(fields.rate),
        lots=_lots(fields, facts), chooses_again=fields.chooses_again, fee=fee,
    )  # fmt: skip
    if max(facts.gross_minor or 0, 0) + facts.commission_minor > LARGEST:
        raise Problem("too_large", "The amount is too large.", field="amount")
    return replace(trade, cash=_cash(session, fields, own, trade, earlier))


def _find_trade(session: Session, transaction_id: int) -> Transaction:
    transaction = find(session, Transaction, transaction_id)
    if transaction.kind not in ledger.TRADES:
        raise Problem("no_trade", "This is not an investment transaction.", status=409)
    if transaction.deleted_at is not None:
        title = "This entry is in the recycle bin."
        raise Problem("changed_meanwhile", title, "It was moved, perhaps in another tab.", status=409)
    return transaction


def _record_prices(session: Session, *seen: tuple[int | None, date]) -> None:
    days: defaultdict[int, set[date]] = defaultdict(set)
    for security_id, day in seen:
        if security_id is not None:
            days[security_id].add(day)
    record_trade_prices(session, days)


def _place(session: Session, transaction: Transaction) -> tuple[int | None, date]:
    return session.get_one(SecurityTransaction, transaction.id).security_id, transaction.txn_date


def create_trade(session: Session, fields: NewTrade) -> int:
    """Save a new transaction. If the interface asks twice, it is still saved only once."""
    request = str(fields.request_id)
    existing = session.scalar(select(Transaction).where(Transaction.request_id == request))
    if existing is not None:
        facts = session.get(SecurityTransaction, existing.id)
        same = facts and (existing.kind, facts.security_id, facts.account_id) == (
            fields.kind, fields.security_id, None if fields.kind == "split" else fields.account_id,
        )  # fmt: skip
        if same and existing.deleted_at is None and existing.version == 1:
            return existing.id
        advice = "Perhaps in another tab. Nothing was saved now. Look for it in the register, and change it there."
        raise Problem("already_saved", "This entry was already saved before.", advice, status=409)
    plan = ledger.plan_trade(session, _trade(session, fields, None))
    plan.require(fields.confirmed)
    transaction = ledger.save_trade(session, plan, request_id=request)
    _record_prices(session, _place(session, transaction))
    return transaction.id


def change_trade(session: Session, transaction_id: int, fields: TradeChange) -> None:
    transaction = _find_trade(session, transaction_id)
    find(session, Transaction, transaction_id, fields.version)
    before = _place(session, transaction)
    plan = ledger.plan_trade(session, _trade(session, fields, transaction), transaction)
    plan.require(fields.confirmed)
    with ledger.with_consent(session, transaction, fields.confirmed):
        ledger.save_trade(session, plan, earlier=transaction)
    _record_prices(session, before, _place(session, transaction))


def recycle_trade(session: Session, transaction: Transaction, confirmed: str | None) -> None:
    ledger.recycle_trade(session, transaction, confirmed)
    _record_prices(session, _place(session, transaction))


def restore_trade(session: Session, transaction: Transaction, confirmed: str | None) -> None:
    ledger.restore_trade(session, transaction, confirmed)
    _record_prices(session, _place(session, transaction))


def _shown_rate(session: Session, trade: ledger.Trade) -> RateDetails | None:
    fee, commission = trade.fee, trade.facts.commission_minor
    if fee is None or fee.currency == trade.currency:
        return None
    if fee.rate:
        return RateDetails.of(fee.rate, trade.date)
    both = (fee.currency, fee.amount), (trade.currency, commission)
    return actual_rate(RateBook(session), *both) if commission else None


def preview_trade(session: Session, fields: TradePreview) -> Outcome:
    """Everything that follows from what is typed. Changes nothing. If something is missing, that is a problem."""
    earlier = None if fields.transaction_id is None else _find_trade(session, fields.transaction_id)
    trade = _trade(session, fields, earlier)
    plan = ledger.plan_trade(session, trade, earlier)
    facts, own = trade.facts, plan.own
    before = after = None
    lots: list[LotDetails] = []
    if own is not None and facts.security_id is not None:
        history = plan.histories[facts.security_id]
        earlier_lots, later_lots = (
            state.open_lots(facts.account_id) for state in ledger.before_and_after(history, own)
        )
        before, after = (sum(lot.quantity for lot in one) for one in (earlier_lots, later_lots))
        if trade.kind in _TAKES:
            numbers = ledger.lot_numbers(session, facts.security_id)
            taken = {one.lot: one for one in own.movements if one.quantity < 0}
            lots = [
                LotDetails(
                    lot_id=numbers[lot.key], acquired_on=lot.acquired_on, quantity=quantity_text(lot.quantity),
                    cost=to_text(lot.cost), taken=quantity_text(-taken[lot.key].quantity) if lot.key in taken else None,
                    taken_cost=to_text(-taken[lot.key].cost) if lot.key in taken else None,
                )
                for lot in earlier_lots
            ]  # fmt: skip
    is_sale, left_over = own is not None and trade.kind == "sell", None
    total = rounding = None
    if trade.kind in _WITH_PRICE:
        gross, security = facts.gross_minor or 0, session.get_one(Security, facts.security_id)
        total = gross - facts.commission_minor if is_sale else gross + facts.commission_minor
        rounding = gross - _worth(facts.quantity_e8 or 0, facts.price_e8 or 0, security)
        if fields.calculated == "quantity" and security.whole_shares_only:
            left_over = abs(to_minor(fields.total or "0") - total)
    return Outcome(
        quantity=None if facts.quantity_e8 is None else quantity_text(facts.quantity_e8),
        commission=None if total is None else to_text(facts.commission_minor),
        total=None if total is None else to_text(total), rounding=to_text(rounding) if rounding else None,
        left_over=to_text(left_over) if left_over else None,
        fee_amount=None if trade.fee is None else to_text(trade.fee.amount),
        fee_rate=_shown_rate(session, trade), amount=None if facts.gross_minor is None else to_text(facts.gross_minor),
        price=None if facts.price_e8 is None else price_text(facts.price_e8),
        net=to_text(ledger.net_cash(trade)) if trade.kind in ledger.WITH_CASH else None,
        cost=to_text(own.cost) if own and trade.kind in _TAKES else None,
        gain=to_text(own.gain) if own and is_sale else None,
        quantity_before=None if before is None else quantity_text(before),
        quantity_after=None if after is None else quantity_text(after),
        cost_method=cast(Method | None, facts.cost_method), lots=lots,
        effects=[effect.text for effect in plan.effects],
    )  # fmt: skip
