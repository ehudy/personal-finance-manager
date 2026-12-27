"""Investment transactions as the registers and forms show them."""

from collections import defaultdict
from collections.abc import Collection, Mapping
from datetime import date
from typing import cast

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.db.models import Account, LotMovement, Security, SecurityLot, SecurityTransaction, Transaction
from pfm.fields import to_text
from pfm.investments.trades import LotDetails, Method
from pfm.money import convert, price_text, quantity_text

_TAKEN = ("sell", "remove", "transfer_out")


class TradeDetails(BaseModel):
    """What was typed, and what follows from it. The amounts are in the currency of the security."""

    account_id: int | None  # None for a split
    security_id: int | None
    security: str | None
    to_account_id: int | None
    currency_code: str
    quantity: str | None
    price: str | None
    amount: str | None
    commission: str
    fee_account_id: int | None  # that pays the commission, if it is not paid together with the shares
    fee_amount: str | None  # what it pays, if it has another currency
    commission_follows: bool  # from that amount and a recorded rate, so only one of them was typed
    tax_withheld: str
    cost_method: Method | None
    acquired_on: date | None
    split_new: int | None
    split_old: int | None
    cash_account_id: int | None
    cash_amount: str | None  # in the currency of that account, if it is another one. Always positive
    category_id: int | None
    cost: str | None  # of the shares that left
    gain: str | None  # of a sale
    lots: list[LotDetails]


def trade_details(
    session: Session, transactions: Collection[Transaction], accounts: Mapping[int, int], categories: Mapping[int, int]
) -> dict[int, TradeDetails]:
    """By the number of the transaction. The accounts and categories are known by their ledger accounts."""
    wanted = {one.id: one for one in transactions if one.kind in ledger.TRADES}
    if not wanted:
        return {}
    securities = {one.id: one for one in session.scalars(select(Security))}
    holdings = dict(session.execute(select(Account.holdings_ledger_id, Account.id)).all())
    pays_fees = select(SecurityTransaction.fee_account_id).where(SecurityTransaction.transaction_id.in_(wanted))
    fee_payers = {one.id: one for one in session.scalars(select(Account).where(Account.id.in_(pays_fees)))}
    lots: defaultdict[int, list[LotDetails]] = defaultdict(list)
    costs: defaultdict[int, int] = defaultdict(int)
    proceeds: defaultdict[int, int] = defaultdict(int)
    movements = (
        select(LotMovement, SecurityLot.acquired_on)
        .join(SecurityLot, SecurityLot.id == LotMovement.lot_id)
        .where(LotMovement.transaction_id.in_(wanted), LotMovement.kind.in_(_TAKEN))
        .order_by(LotMovement.id)
    )
    for one, acquired_on in session.execute(movements):
        costs[one.transaction_id] -= one.cost_minor
        proceeds[one.transaction_id] += one.proceeds_minor or 0
        quantity, cost = quantity_text(-one.quantity_e8), to_text(-one.cost_minor)
        lots[one.transaction_id].append(
            LotDetails(
                lot_id=one.lot_id, acquired_on=acquired_on, quantity=quantity, cost=cost, taken=quantity,
                taken_cost=cost,
            )
        )  # fmt: skip

    def details(facts: SecurityTransaction) -> TradeDetails:
        transaction = wanted[facts.transaction_id]
        security = securities.get(facts.security_id or 0)
        first = transaction.postings[0] if transaction.postings else None
        in_cash = first if first and first.ledger_account_id not in holdings else None
        category = next((p for p in transaction.postings if p.ledger_account_id in categories), None)
        currency = security.currency_code if security else cast("str", category and category.currency_code)
        takes = transaction.kind in {"sell", "shares_out", "share_transfer"}
        cost, paid = costs[transaction.id], abs(in_cash.amount_minor) if in_cash else 0
        payer = fee_payers.get(facts.fee_account_id or 0)
        if payer and in_cash and payer.ledger_account_id == in_cash.ledger_account_id:
            paid = abs(in_cash.amount_minor + (facts.fee_minor or 0))  # the same account pays both
        rate = next((
            rate for rate in ledger.recorded_rates(transaction)
            if payer and set(rate.pair) == {payer.currency_code, currency}
        ), None)  # fmt: skip
        follows = rate is not None and payer is not None and (
            convert([facts.fee_minor or 0], rate.factor(payer.currency_code)) == [facts.commission_minor]
        )  # fmt: skip
        return TradeDetails(
            account_id=facts.account_id, security_id=facts.security_id, security=security.name if security else None,
            to_account_id=facts.to_account_id, currency_code=currency,
            quantity=None if facts.quantity_e8 is None else quantity_text(facts.quantity_e8),
            price=None if facts.price_e8 is None else price_text(facts.price_e8),
            amount=None if facts.gross_minor is None else to_text(facts.gross_minor),
            commission=to_text(facts.commission_minor), fee_account_id=facts.fee_account_id, commission_follows=follows,
            fee_amount=to_text(facts.fee_minor or 0) if payer and payer.currency_code != currency else None,
            tax_withheld=to_text(facts.tax_withheld_minor),
            cost_method=cast("Method | None", facts.cost_method), acquired_on=facts.acquired_on,
            split_new=facts.split_new, split_old=facts.split_old,
            cash_account_id=accounts.get(in_cash.ledger_account_id) if in_cash else None,
            cash_amount=to_text(paid) if in_cash and in_cash.currency_code != currency else None,
            category_id=categories[category.ledger_account_id] if category else None,
            cost=to_text(cost) if takes else None,
            gain=to_text(proceeds[transaction.id] - cost) if transaction.kind == "sell" else None,
            lots=lots[transaction.id],
        )  # fmt: skip

    query = select(SecurityTransaction).where(SecurityTransaction.transaction_id.in_(wanted))
    return {facts.transaction_id: details(facts) for facts in session.scalars(query)}
