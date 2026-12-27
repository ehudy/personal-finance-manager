"""Investment transactions: their lines in the ledger, and what a change means for everything that came later.

First, everything is calculated without saving anything. If a later sale gets another cost or takes other shares,
the user sees this and has to agree. Only then is it saved, together with these sales. The rules are in
docs/INVESTMENT_RULES.md.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.clock import now
from pfm.currencies import Rate, RateBook
from pfm.db.models import Account, Security, SecurityTransaction, Transaction
from pfm.errors import Problem
from pfm.fields import to_text
from pfm.ledger.chart import exchange_account, internal_account
from pfm.ledger.clearing import confirmation_for, is_confirmed, with_confirmation
from pfm.ledger.entries import Entry, Line, change, content, post
from pfm.ledger.entries import recycle as recycle_entry
from pfm.ledger.entries import restore as restore_entry
from pfm.ledger.holdings import (
    WITH_LOTS,
    Stored,
    changed_steps,
    event_of,
    forget_lots,
    lot_numbers,
    stored_events,
    write_lots,
)
from pfm.ledger.lots import Event, History, LotKey, Step, replay
from pfm.ledger.values import Side, sides, valued
from pfm.money import convert, quantity_text
from pfm.names import quoted
from pfm.preferences import read_preferences

WITH_CASH = frozenset({"buy", "sell", "dividend", "interest", "fee"})
TRADES = WITH_LOTS | WITH_CASH
_NAMES = {
    "buy": "Purchase", "sell": "Sale", "reinvest": "Reinvestment", "shares_in": "Addition", "shares_out": "Removal",
    "share_transfer": "Transfer", "split": "Split",
}  # fmt: skip


@dataclass(frozen=True)
class Cash:
    """Where the money comes from or goes to: the investment account itself, or for example a bank account."""

    ledger_account_id: int
    currency: str
    amount: int | None = None  # as a debit, if this is another currency than that of the security


@dataclass(frozen=True)
class Fee:
    """A commission in another currency, or from another account than the one that pays for the shares."""

    ledger_account_id: int
    currency: str
    amount: int  # positive, in that currency. `commission_minor` is the same in the currency of the security
    is_apart: bool  # from another account. Otherwise, the amount of `Cash` contains it
    rate: Rate | None = None  # from which one of the two amounts was calculated


@dataclass(frozen=True)
class Trade:
    """What the user says about an investment transaction. Everything else is calculated from it."""

    kind: str
    date: date
    facts: SecurityTransaction  # not saved yet, or a copy
    currency: str  # of the security, and of all amounts in `facts`
    cash: Cash | None = None
    fee: Fee | None = None  # None if the commission is simply paid together with the shares
    category_ledger: int | None = None  # of interest and fees
    reference: str | None = None
    memo: str | None = None
    rate: int | None = None  # into the base currency, typed for this transaction
    keeps_rate: bool = False  # the one that is recorded, whoever typed it
    lots: tuple[tuple[int, int], ...] = ()  # which shares it takes, chosen by the user: numbers of lots, quantities
    chooses_again: bool = False  # the shares, instead of keeping those that it took before


@dataclass(frozen=True)
class Effect:
    """A later transaction that is not the same as before."""

    transaction_id: int
    text: str


@dataclass
class Plan:
    """What would happen."""

    trade: Trade | None  # None if a transaction is only moved or deleted
    own: Step | None = None  # what it does to the lots
    histories: dict[int, History] = field(default_factory=dict)  # by security, as they will be
    changed: dict[int, list[Step]] = field(default_factory=dict)  # the other transactions with different lots
    effects: list[Effect] = field(default_factory=list)

    @property
    def confirmation(self) -> str | None:
        """What the user confirms. It is different whenever anything else would happen."""
        return confirmation_for(map(repr, self.effects)) if self.effects else None

    def require(self, confirmed: str | None) -> None:
        confirmation = self.confirmation
        if confirmation and not is_confirmed(confirmed, confirmation):
            raise Problem(
                "needs_confirmation", "This also changes transactions that came later.",
                "Nothing is saved yet. Look at the changes, and confirm them if they are right.", status=409,
                details=[effect.text for effect in self.effects],
                confirmation=with_confirmation(confirmed, confirmation),
            )  # fmt: skip


def copy_facts(facts: SecurityTransaction) -> SecurityTransaction:
    """The same facts, not connected to the database."""
    columns = [column.name for column in SecurityTransaction.__table__.columns]
    return SecurityTransaction(**{name: getattr(facts, name) for name in columns})


# --- What the user sees -------------------------------------------------------------------------------------------


class _Words:
    """Sentences about transactions, with the names that the user knows."""

    def __init__(self, session: Session) -> None:
        self._accounts = dict(session.execute(select(Account.id, Account.name)).all())
        securities = session.execute(select(Security.id, Security.name, Security.currency_code)).all()
        self._securities = {number: (name, currency) for number, name, currency in securities}

    def account(self, number: int) -> str:
        return quoted(self._accounts[number])

    def transaction(self, event: Event, security_id: int) -> str:
        name = quoted(self._securities[security_id][0])
        what = f"{event.ratio[0]} for {event.ratio[1]}" if event.kind == "split" else quantity_text(event.quantity)
        place = f" in {self.account(event.account)}" if event.account else ""
        return f"{_NAMES[event.kind]} of {name}, {what}, on {event.day:%d/%m/%Y}{place}"

    def effect(self, before: Step, after: Step, security_id: int) -> str:
        event, currency = after.event, self._securities[security_id][1]
        parts = []
        if event.kind == "sell" and before.gain != after.gain:
            parts.append(f"the gain changes from {to_text(before.gain)} to {to_text(after.gain)} {currency}")
        elif event.kind != "split" and before.cost != after.cost:
            parts.append(f"the cost changes from {to_text(before.cost)} to {to_text(after.cost)} {currency}")
        if event.kind == "split":
            parts.append("it applies to another number of shares")
        elif after.event.taken != before.event.taken:
            parts.append("it takes shares of other purchases")
        return f"{self.transaction(event, security_id)}: {', and '.join(parts) or 'its purchases change'}."


# --- Calculating --------------------------------------------------------------------------------------------------


def _held_before(events: Sequence[Event], event: Event) -> int:
    earlier = replay(one for one in events if one.order < event.order)
    return sum(lot.quantity for lot in earlier.open_lots(event.account))


def _refuse(session: Session, events: Sequence[Event], history: History, number: int, security_id: int) -> None:
    """Nothing is saved that would make a transaction impossible."""
    words = _Words(session)
    for event in history.impossible:
        if event.number != number:
            continue
        if event.kind == "split":
            title = "After this split, less than the smallest possible part of a share would remain of a purchase."
            raise Problem("split_too_small", title, "Check the ratio.", status=409, field="split_new")
        held = quantity_text(_held_before(events, event))
        if event.method == "specific" and event.taken:
            title = "The chosen shares are not all there on this date."
            raise Problem("lots_unavailable", title, "Choose other purchases.", status=409, field="lots")
        wanted = quantity_text(event.quantity)
        title = f"{words.account(event.account)} holds {held} on {event.day:%d/%m/%Y}, and not {wanted}."
        advice = "Check the quantity and the date. A purchase on the same day has to be entered first."
        raise Problem("not_enough_shares", title, advice, status=409, field="quantity")
    if history.impossible:
        title = "This is not possible, because other transactions need these shares."
        details = [words.transaction(event, security_id) for event in history.impossible]
        raise Problem("needed_later", title, "Change or delete them first.", status=409, details=details)


def _calculate(
    session: Session, stored: dict[int, dict[int, Stored]], number: int, events: dict[int, Event],
    *, trade: Trade | None = None, reassign: bool = False,
) -> Plan:  # fmt: skip
    """Go through everything again. `events` is what the transaction `number` becomes, by security, or nothing."""
    plan, words = Plan(trade), _Words(session)
    for security_id, known in stored.items():
        others = [one.event for one in known.values() if not one.is_deleted and one.event.number != number]
        everything = [*others, *([events[security_id]] if security_id in events else [])]
        history = replay(everything, reassign=frozenset({number}) if reassign else frozenset())
        _refuse(session, everything, history, number, security_id)
        different = set(changed_steps(known, history))
        plan.histories[security_id] = history
        plan.changed[security_id] = []
        for step in history.steps:
            if step.event.number == number:
                plan.own = step
            elif step.event.number in different:
                before = known[step.event.number]
                plan.changed[security_id].append(step)
                text = words.effect(Step(before.event, before.movements), step, security_id)
                plan.effects.append(Effect(step.event.number, text))
    return plan


def _taken(session: Session, security_id: int, lots: Sequence[tuple[int, int]]) -> tuple[tuple[LotKey, int], ...]:
    keys = {number: key for key, number in lot_numbers(session, security_id).items()}
    if any(number not in keys for number, _ in lots):
        title = "A chosen purchase no longer exists."
        raise Problem("lots_unavailable", title, "Choose again.", status=409, field="lots")
    return tuple((keys[number], quantity) for number, quantity in lots)


def plan_trade(session: Session, trade: Trade, earlier: Transaction | None = None) -> Plan:
    """What happens if this is saved, as a new transaction or instead of an earlier one. Changes nothing."""
    before = session.get(SecurityTransaction, earlier.id) if earlier else None
    concerned = {trade.facts.security_id if trade.kind in WITH_LOTS else None, before.security_id if before else None}
    stored = stored_events(session, *sorted(number for number in concerned if number is not None))
    number, security_id = earlier.id if earlier else 0, trade.facts.security_id
    events: dict[int, Event] = {}
    if trade.kind in WITH_LOTS and security_id is not None:
        known = stored[security_id].get(number)
        event = event_of(trade.facts, kind=trade.kind, day=trade.date, number=number)
        if earlier and earlier.txn_date == trade.date:
            event = replace(event, place=(earlier.day_seq, earlier.id))
        if trade.lots:
            event = replace(event, taken=_taken(session, security_id, trade.lots))
        elif (
            known
            and not trade.chooses_again
            and (known.event.method, known.event.account) == (event.method, event.account)
        ):
            event = replace(event, taken=known.event.taken)
        events[security_id] = event
    return _calculate(session, stored, number, events, trade=trade)


# --- The lines ----------------------------------------------------------------------------------------------------


def _parts(session: Session, trade: Trade, cost: int) -> list[Line]:
    """Everything except the cash, in the currency of the security."""
    facts, kind = trade.facts, trade.kind
    gross, commission, tax = facts.gross_minor or 0, facts.commission_minor or 0, facts.tax_withheld_minor or 0

    def line(ledger: int | None, amount: int) -> Line:
        assert ledger is not None
        return Line(ledger, trade.currency, amount)

    def internal(code: str, amount: int) -> list[Line]:
        return [line(internal_account(session, code).id, amount)] if amount else []

    def holdings(account_id: int | None, amount: int) -> Line:
        return line(session.get_one(Account, account_id).holdings_ledger_id, amount)

    withheld = internal("tax_withheld", tax)
    match kind:
        case "buy":
            return [holdings(facts.account_id, gross + commission)]
        case "sell":
            gain = line(internal_account(session, "realized_gains").id, cost + commission - gross)
            return [holdings(facts.account_id, -cost), *withheld, gain]
        case "dividend":
            return [*withheld, *internal("dividends", -gross)]
        case "interest":
            return [*withheld, line(trade.category_ledger, -gross)]
        case "fee":
            return [line(trade.category_ledger, gross)]
        case "reinvest":
            paid = gross + commission
            return [holdings(facts.account_id, paid), *withheld, *internal("dividends", -paid - tax)]
        case "shares_in":
            return [holdings(facts.account_id, gross), line(internal_account(session, "share_movements").id, -gross)]
        case "shares_out":
            return [holdings(facts.account_id, -cost), line(internal_account(session, "share_movements").id, cost)]
        case "share_transfer":
            return [holdings(facts.account_id, -cost), holdings(facts.to_account_id, cost)]
        case _:
            return []


def net_cash(trade: Trade) -> int:
    """What the account receives, or pays if it is negative, in the currency of the security."""
    facts, is_apart = trade.facts, trade.fee is not None and trade.fee.is_apart
    gross, tax = facts.gross_minor or 0, facts.tax_withheld_minor or 0
    commission = 0 if is_apart else facts.commission_minor or 0
    paid, received = {"buy": gross + commission, "fee": gross}, {"sell": gross - commission - tax}
    received |= {"dividend": gross - tax, "interest": gross - tax}
    return received.get(trade.kind, 0) - paid.get(trade.kind, 0)


def _with_fee(first: Line, others: list[Side], trade: Trade, ratio: Fraction = Fraction(1)) -> list[Side]:
    """Another account pays the commission, so it gets its own line. `ratio` is from the security to the first line."""
    fee = trade.fee
    if fee is None or not fee.is_apart:
        return others
    [equivalent] = convert([trade.facts.commission_minor], ratio)
    given = -(fee.amount if fee.currency == first.currency else equivalent)
    *before, last = others
    # Whatever the rates were: in the currency of the first line, everything adds up to zero.
    rest = replace(last, given=-first.amount - given - sum(side.given for side in before))
    return [*before, rest, Side(Line(fee.ledger_account_id, fee.currency, -fee.amount), given, is_fee=True)]


def _entry(session: Session, trade: Trade, cost: int, earlier: Transaction | None) -> Entry:
    parts, net, cash, ratio = _parts(session, trade, cost), net_cash(trade), trade.cash, Fraction(1)
    if trade.kind == "split":
        return Entry(trade.kind, trade.date, [], reference=trade.reference, memo=trade.memo)
    if trade.kind not in WITH_CASH or cash is None or (cash.currency != trade.currency and net == 0):
        first, *rest = parts
        others = [Side(line, line.amount) for line in rest]
    elif cash.currency == trade.currency:
        first = Line(cash.ledger_account_id, cash.currency, net)
        others = [Side(line, line.amount) for line in parts]
    else:
        amount = cash.amount or 0
        first, ratio = Line(cash.ledger_account_id, cash.currency, amount), Fraction(amount, net)
        given = convert([line.amount for line in parts], ratio)
        others = [Side(line, value) for line, value in zip(parts, given, strict=True)]
    base, others = read_preferences(session).base_currency, _with_fee(first, others, trade, ratio)
    lines, rates = valued(
        session, trade.date, first, others, typed_rate=None if trade.keeps_rate else trade.rate,
        typed_for=base if trade.keeps_rate else first.currency, earlier=earlier,
    )  # fmt: skip
    if trade.fee and trade.fee.rate and trade.fee.rate.pair not in {rate.pair for rate in rates}:
        rates = tuple(sorted((*rates, trade.fee.rate), key=lambda rate: rate.pair))
    return Entry(trade.kind, trade.date, lines, reference=trade.reference, memo=trade.memo, rates=rates)


def _fee_of(session: Session, facts: SecurityTransaction, currency: str, entry: Entry) -> Fee | None:
    if facts.fee_account_id is None:
        return None
    account, book = session.get_one(Account, facts.fee_account_id), RateBook(session)
    pair = None if account.currency_code == currency else book.pair(account.currency_code, currency)
    return Fee(
        account.ledger_account_id, account.currency_code, facts.fee_minor or 0,
        is_apart=entry.lines[0].ledger_account_id != account.ledger_account_id,
        rate=next((rate for rate in entry.rates if rate.pair == pair), None),
    )  # fmt: skip


def trade_of(session: Session, transaction: Transaction) -> Trade:
    """What was saved, to save it again with another cost."""
    facts = copy_facts(session.get_one(SecurityTransaction, transaction.id))
    security = session.get(Security, facts.security_id) if facts.security_id else None
    entry, cash, category = content(transaction), None, None
    if transaction.kind in WITH_CASH:
        first, others = sides(entry.lines, exchange_account(session).id)
        account = session.get_one(Account, facts.account_id)
        currency = security.currency_code if security else others[0].line.currency
        if first.ledger_account_id != account.holdings_ledger_id:
            amount = None if first.currency == currency else first.amount
            cash = Cash(first.ledger_account_id, first.currency, amount)
        if transaction.kind in {"interest", "fee"}:
            category = others[-1].line.ledger_account_id
    else:
        assert security is not None
        currency = security.currency_code
    return Trade(
        kind=transaction.kind, date=transaction.txn_date, facts=facts, currency=currency, cash=cash,
        fee=_fee_of(session, facts, currency, entry), category_ledger=category, reference=transaction.reference,
        memo=transaction.memo, keeps_rate=True,
    )  # fmt: skip


# --- Saving -------------------------------------------------------------------------------------------------------


def _follow(session: Session, plan: Plan, own: int | None) -> None:
    """Save the lots of the transaction and of all others that change with it, and then the lines of the others."""
    for security_id, history in plan.histories.items():
        numbers = {step.event.number for step in plan.changed[security_id]}
        if own is not None and any(step.event.number == own for step in history.steps):
            numbers.add(own)
        if numbers:
            write_lots(session, security_id, history, numbers)
        for step in plan.changed[security_id]:
            transaction = session.get_one(Transaction, step.event.number)
            change(session, transaction, _entry(session, trade_of(session, transaction), step.cost, transaction))


def _save_facts(session: Session, trade: Trade, transaction: Transaction) -> bool:
    """False if nothing is different."""
    known = session.get(SecurityTransaction, transaction.id)
    names = [column.name for column in SecurityTransaction.__table__.columns if column.name != "transaction_id"]
    wanted = {name: getattr(trade.facts, name) for name in names}
    if known is None:
        session.add(SecurityTransaction(transaction_id=transaction.id, **wanted))
    elif {name: getattr(known, name) for name in names} == wanted:
        return False
    else:
        for name, value in wanted.items():
            setattr(known, name, value)
    session.flush()
    return True


def _numbered(history: History, transaction: Transaction) -> History:
    """The new transaction has got its number, which is also the name of its lots."""
    number, place = transaction.id, (transaction.day_seq, transaction.id)
    events = []
    for event in (step.event for step in history.steps):
        taken = tuple((tuple(one or number for one in key), quantity) for key, quantity in event.taken)
        saved = event if event.number else replace(event, number=number, place=place)
        events.append(replace(saved, taken=taken))
    return replay(events)


def save_trade(
    session: Session, plan: Plan, *, earlier: Transaction | None = None, request_id: str = ""
) -> Transaction:  # fmt: skip
    """Save what was planned, in the same database transaction."""
    trade = plan.trade
    assert trade is not None
    entry = _entry(session, trade, plan.own.cost if plan.own else 0, earlier)
    if earlier is None:
        transaction = post(session, entry, request_id)
        _save_facts(session, trade, transaction)
        plan.histories = {number: _numbered(history, transaction) for number, history in plan.histories.items()}
        _follow(session, plan, transaction.id)
        return transaction
    version, kind = earlier.version, earlier.kind
    before = session.get_one(SecurityTransaction, earlier.id)
    is_other = (kind, before.security_id) != (trade.kind, trade.facts.security_id)
    change(session, earlier, entry)
    is_different = _save_facts(session, trade, earlier) or is_other
    if is_other:
        forget_lots(session, earlier.id)
    _follow(session, plan, earlier.id)
    if (is_different or trade.lots or trade.chooses_again) and earlier.version == version:
        earlier.version += 1  # something changed that is not in the ledger, for example only the price
        earlier.updated_at = now()
        session.flush()
    return earlier


def _security_of(session: Session, transaction: Transaction) -> int | None:
    return session.get_one(SecurityTransaction, transaction.id).security_id if transaction.kind in WITH_LOTS else None


def recycle_trade(session: Session, transaction: Transaction, confirmed: str | None) -> None:
    """Into the recycle bin. Its lots stay with it, but they count nowhere."""
    security_id = _security_of(session, transaction)
    if security_id is not None:
        plan = _calculate(session, stored_events(session, security_id), transaction.id, {})
        plan.require(confirmed)
        recycle_entry(session, transaction)
        _follow(session, plan, None)
    else:
        recycle_entry(session, transaction)


def restore_trade(session: Session, transaction: Transaction, confirmed: str | None) -> None:
    security_id = _security_of(session, transaction)
    if security_id is None:
        restore_entry(session, transaction)
        return
    stored = stored_events(session, security_id)
    plan = _calculate(session, stored, transaction.id, {security_id: stored[security_id][transaction.id].event})
    plan.require(confirmed)
    restore_entry(session, transaction)
    own = plan.own
    if own is not None and own.event.kind != "split":
        change(session, transaction, _entry(session, trade_of(session, transaction), own.cost, transaction))
    _follow(session, plan, transaction.id)


def check_order(session: Session, transaction: Transaction) -> None:
    """After it has moved within its day: the shares of a sale have to be there before, and nothing else changes."""
    security_id = _security_of(session, transaction)
    if security_id is None:
        return
    stored = stored_events(session, security_id)
    plan = _calculate(session, stored, 0, {})
    if plan.effects:
        title = "In this order, a sale would have another cost."
        raise Problem("order_matters", title, status=409, details=[effect.text for effect in plan.effects])
