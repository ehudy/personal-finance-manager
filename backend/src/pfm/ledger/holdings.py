"""The lots in the database. Whatever is changed, everything that happened later is calculated again.

A sale is saved together with the shares that it took, and with their cost. If an earlier transaction is changed,
the cost of a later sale can change too. The caller learns this before anything is final.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import cast

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pfm.db.models import Account, LotMovement, Posting, SecurityLot, SecurityTransaction, Transaction
from pfm.ledger.lots import OPENS, TAKES, Event, History, LotKey, Method, Movement, replay

WITH_LOTS = OPENS | TAKES | {"split"}
_AT_THE_END = (2**62, 0)


def event_of(
    facts: SecurityTransaction, *, kind: str, day: date, place: tuple[int, int] = _AT_THE_END, number: int = 0,
    base_cost: int | None = None, taken: Sequence[tuple[LotKey, int]] = (),
) -> Event:  # fmt: skip
    """A transaction as the lots see it. Without a place, it is the last one of its day."""
    gross, commission = facts.gross_minor or 0, facts.commission_minor or 0
    return Event(
        number=number, kind=kind, day=day, place=place, account=facts.account_id or 0,
        to_account=facts.to_account_id or 0, quantity=facts.quantity_e8 or 0,
        cost=gross + commission if kind in OPENS else 0, base_cost=base_cost if kind in OPENS else None,
        acquired_on=facts.acquired_on, proceeds=gross - commission if kind == "sell" else 0,
        method=cast(Method, facts.cost_method or "fifo"), taken=tuple(taken),
        ratio=(facts.split_new or 1, facts.split_old or 1),
    )  # fmt: skip


@dataclass(frozen=True)
class Stored:
    """A transaction as it is in the database."""

    event: Event
    movements: tuple[Movement, ...]
    is_deleted: bool


def _lot_keys(session: Session, security_ids: Collection[int]) -> dict[int, LotKey]:
    keys: dict[int, LotKey] = {}
    # A lot that comes from another one is always newer than that one.
    query = select(SecurityLot).where(SecurityLot.security_id.in_(security_ids)).order_by(SecurityLot.id)
    for lot in session.scalars(query):
        source = () if lot.source_lot_id is None else keys[lot.source_lot_id]
        keys[lot.id] = (*source, lot.opened_by_id)
    return keys


def lot_numbers(session: Session, security_id: int) -> dict[LotKey, int]:
    return {key: number for number, key in _lot_keys(session, {security_id}).items()}


def stored_events(session: Session, *security_ids: int) -> dict[int, dict[int, Stored]]:
    """Every transaction with lots, by security and number, also those in the recycle bin."""
    keys = _lot_keys(session, security_ids)
    concerned = SecurityTransaction.security_id.in_(security_ids)
    numbers = select(SecurityTransaction.transaction_id).where(concerned)
    movements: dict[int, list[Movement]] = {}
    for one in session.scalars(
        select(LotMovement).where(LotMovement.transaction_id.in_(numbers)).order_by(LotMovement.id)
    ):
        movement = Movement(keys[one.lot_id], one.kind, one.quantity_e8, one.cost_minor, one.proceeds_minor)
        movements.setdefault(one.transaction_id, []).append(movement)
    values = (
        select(Posting.transaction_id, Posting.base_amount_minor)
        .join(SecurityTransaction, SecurityTransaction.transaction_id == Posting.transaction_id)
        .join(Account, Account.id == SecurityTransaction.account_id)
        .where(concerned, Posting.ledger_account_id == Account.holdings_ledger_id)
    )
    base_costs = dict(session.execute(values).all())
    found: dict[int, dict[int, Stored]] = {number: {} for number in security_ids}
    query = select(SecurityTransaction, Transaction).join(
        Transaction, Transaction.id == SecurityTransaction.transaction_id
    )
    for facts, transaction in session.execute(query.where(concerned, Transaction.kind.in_(WITH_LOTS))):
        own = movements.get(transaction.id, [])
        event = event_of(
            facts, kind=transaction.kind, day=transaction.txn_date, place=(transaction.day_seq, transaction.id),
            number=transaction.id, base_cost=base_costs.get(transaction.id),
            taken=[(one.lot, -one.quantity) for one in own if one.kind in {"sell", "remove", "transfer_out"}],
        )  # fmt: skip
        found[cast(int, facts.security_id)][transaction.id] = Stored(
            event, tuple(own), transaction.deleted_at is not None
        )
    return found


def active(stored: dict[int, Stored]) -> list[Event]:
    return [one.event for one in stored.values() if not one.is_deleted]


def history_of(session: Session, *security_ids: int, until: date | None = None) -> dict[int, History]:
    """What happened with each security, up to the end of a day."""
    return {
        number: replay(event for event in active(events) if until is None or event.day <= until)
        for number, events in stored_events(session, *security_ids).items()
    }


def _plain(movements: Iterable[Movement]) -> list[Movement]:
    """Without the values in the base currency, which are calculated whenever they are needed."""
    return [replace(one, base_cost=None) for one in movements]


def changed_steps(stored: dict[int, Stored], history: History) -> list[int]:
    """The transactions whose lots are no longer what the database says."""
    return [
        step.event.number
        for step in history.steps
        if step.event.number not in stored or _plain(step.movements) != _plain(stored[step.event.number].movements)
    ]


def write_lots(session: Session, security_id: int, history: History, numbers: Collection[int]) -> None:
    """Save the lots of these transactions. A lot keeps its number for as long as its purchase exists."""
    known = lot_numbers(session, security_id)
    steps = [step for step in history.steps if step.event.number in numbers]
    lots = {lot.key: lot for lot in history.lots}
    session.execute(delete(LotMovement).where(LotMovement.transaction_id.in_(numbers)))
    kept: set[int] = set()
    for step in steps:
        for movement in step.movements:
            lot = lots[movement.lot]
            if movement.kind in {"open", "transfer_in"}:
                record = session.get(SecurityLot, known[lot.key]) if lot.key in known else None
                if record is None:
                    record = SecurityLot(
                        security_id=security_id, opened_by_id=lot.key[-1],
                        source_lot_id=known[lot.key[:-1]] if len(lot.key) > 1 else None,
                    )  # fmt: skip
                record.account_id, record.acquired_on = lot.account, lot.acquired_on
                session.add(record)
                session.flush()
                known[lot.key] = record.id
                kept.add(record.id)
            session.add(
                LotMovement(
                    lot_id=known[movement.lot], transaction_id=step.event.number, kind=movement.kind,
                    quantity_e8=movement.quantity, cost_minor=movement.cost, proceeds_minor=movement.proceeds,
                )
            )  # fmt: skip
    session.flush()
    # A transfer that now takes other shares no longer has the lots that it opened with the old ones.
    session.execute(delete(SecurityLot).where(SecurityLot.opened_by_id.in_(numbers), SecurityLot.id.not_in(kept)))
    session.flush()


def forget_lots(session: Session, transaction_id: int) -> None:
    """The transaction no longer has anything to do with a security, for example because it became another one."""
    session.execute(delete(LotMovement).where(LotMovement.transaction_id == transaction_id))
    session.execute(delete(SecurityLot).where(SecurityLot.opened_by_id == transaction_id))
    session.flush()
