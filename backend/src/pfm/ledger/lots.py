"""Purchase lots: which shares are held, what they cost, and which ones a sale takes.

This module only calculates. It goes through all transactions of one security in the order of their dates, and says
what each of them does to the lots. The rules are in docs/INVESTMENT_RULES.md, sections 4 to 8.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from typing import Literal

from pfm.money import allocate

Method = Literal["fifo", "lifo", "average", "specific"]
# The number of the transaction that bought the shares, and then of every one that moved them to another account.
LotKey = tuple[int, ...]
OPENS = frozenset({"buy", "reinvest", "shares_in"})
TAKES = frozenset({"sell", "shares_out", "share_transfer"})
_LEAVES = {"sell": "sell", "shares_out": "remove", "share_transfer": "transfer_out"}


@dataclass(frozen=True)
class Event:
    """A transaction of a security, as far as it concerns the lots. Quantities and amounts are scaled numbers."""

    number: int  # of the transaction, or 0 for one that is not saved yet
    kind: str
    day: date
    place: tuple[int, int]  # within the day
    account: int = 0
    to_account: int = 0  # of a transfer
    quantity: int = 0
    cost: int = 0  # of what is bought or added, with the commission
    base_cost: int | None = None  # the same in the base currency, if it is known
    acquired_on: date | None = None  # if it is not the day of the transaction
    proceeds: int = 0  # of a sale, after the commission
    method: Method = "fifo"
    taken: tuple[tuple[LotKey, int], ...] = ()  # which shares it takes, if that was decided before
    ratio: tuple[int, int] = (1, 1)  # of a split: new and old

    @property
    def order(self) -> tuple[date, bool, tuple[int, int]]:
        """A split applies from the beginning of its day."""
        return self.day, self.kind != "split", self.place


@dataclass(frozen=True)
class Movement:
    lot: LotKey
    kind: str
    quantity: int
    cost: int
    proceeds: int | None = None
    base_cost: int | None = None


@dataclass
class Lot:
    key: LotKey
    account: int
    acquired_on: date
    quantity: int = 0
    cost: int = 0
    base_cost: int | None = None


@dataclass(frozen=True)
class Step:
    """What a transaction does to the lots."""

    event: Event
    movements: tuple[Movement, ...]
    is_reassigned: bool = False  # it takes other shares than before

    @property
    def cost(self) -> int:
        """What the shares cost that it takes away. The movements between lots of an average cost sale add up to 0."""
        return -sum(one.cost for one in self.movements if one.kind in _LEAVES.values())

    @property
    def base_cost(self) -> int | None:
        parts = [one.base_cost for one in self.movements if one.kind in _LEAVES.values()]
        known = [-part for part in parts if part is not None]
        return sum(known) if len(known) == len(parts) else None

    @property
    def gain(self) -> int:
        return self.event.proceeds - self.cost


@dataclass
class History:
    steps: list[Step] = field(default_factory=list)
    lots: list[Lot] = field(default_factory=list)  # also those that are sold, in the order in which they were opened
    impossible: list[Event] = field(default_factory=list)  # they need shares that are not there

    def open_lots(self, account: int | None = None) -> list[Lot]:
        """What is held, the oldest first."""
        held = [lot for lot in self.lots if lot.quantity and account in {None, lot.account}]
        return sorted(held, key=lambda lot: lot.acquired_on)


def replay_until(history: History, day: date) -> History:
    """The state at the end of an earlier day."""
    return replay(step.event for step in history.steps if step.event.day <= day)


def before_and_after(history: History, own: Step) -> tuple[History, History]:
    """The state right before and right after one transaction."""
    events = [step.event for step in history.steps]
    place = events.index(own.event)
    return replay(events[:place]), replay(events[: place + 1])


def part_of(total: int, part: int, whole: int) -> int:
    """The cost of a part of a lot, rounded once. The rest stays in the lot, so nothing is lost."""
    return int(Fraction(total * part, whole) + Fraction(1, 2))


def _base_part(lot: Lot, quantity: int) -> int | None:
    if lot.base_cost is None:
        return None
    share = part_of(abs(lot.base_cost), quantity, lot.quantity)
    return -share if lot.base_cost < 0 else share


def _choose(held: Sequence[Lot], quantity: int, method: Method) -> tuple[tuple[LotKey, int], ...] | None:
    """The shares that a method takes, or None if there are not enough. Specific shares are chosen by the user."""
    if method == "specific" or sum(lot.quantity for lot in held) < quantity:
        return None
    chosen: list[tuple[LotKey, int]] = []
    for lot in reversed(held) if method == "lifo" else held:
        if quantity:
            taken = min(quantity, lot.quantity)
            chosen.append((lot.key, taken))
            quantity -= taken
    return tuple(chosen)


def _can_take(held: Sequence[Lot], event: Event) -> bool:
    there = {lot.key: lot.quantity for lot in held}
    return sum(quantity for _, quantity in event.taken) == event.quantity and all(
        quantity <= there.get(key, 0) for key, quantity in event.taken
    )


def _level(held: Sequence[Lot]) -> list[Movement]:
    """Average cost: the total is spread evenly over all shares. The total itself does not change."""
    weights = [lot.quantity for lot in held]
    costs = allocate(sum(lot.cost for lot in held), weights)
    known = [lot.base_cost for lot in held if lot.base_cost is not None]
    base_costs: Sequence[int | None] = allocate(sum(known), weights) if len(known) == len(held) else [None] * len(held)
    movements = []
    for lot, cost, base_cost in zip(held, costs, base_costs, strict=True):
        if cost != lot.cost:
            movements.append(Movement(lot.key, "relevel", 0, cost - lot.cost))
        lot.cost, lot.base_cost = cost, base_cost
    return movements


def replay(events: Iterable[Event], *, reassign: frozenset[int] = frozenset()) -> History:
    """Everything that happened with a security, from the beginning.

    A transaction keeps the shares that it took, also if an older purchase is added later. They are only chosen
    again if they are no longer there, or if its number is in `reassign`. Both are visible in the result.
    """
    history = History()
    for event in sorted(events, key=lambda one: one.order):
        if event.kind in OPENS:
            day = event.acquired_on or event.day
            lot = Lot((event.number,), event.account, day, event.quantity, event.cost, event.base_cost)
            history.lots.append(lot)
            opened = Movement(lot.key, "open", lot.quantity, lot.cost, base_cost=lot.base_cost)
            history.steps.append(Step(event, (opened,)))
        elif event.kind == "split":
            step = _split(history, event)
            if step is None:
                history.impossible.append(event)
            else:
                history.steps.append(step)
        elif event.kind in TAKES:
            held = history.open_lots(event.account)
            keeps = bool(event.taken) and event.number not in reassign and _can_take(held, event)
            taken = event.taken if keeps else _choose(held, event.quantity, event.method)
            if taken is None:
                history.impossible.append(event)
                continue
            before = dict(event.taken)
            history.steps.append(
                _take(history, replace(event, taken=taken), held, bool(before) and before != dict(taken))
            )
    return history


def _split(history: History, event: Event) -> Step | None:
    """The shares of each account change together, so that rounding never depends on the number of lots."""
    movements = []
    new, old = event.ratio
    held = history.open_lots()
    for account in dict.fromkeys(lot.account for lot in held):
        own = [lot for lot in held if lot.account == account]
        weights = [lot.quantity for lot in own]
        after = allocate(part_of(sum(weights), new, old), weights)
        if 0 in after:
            return None  # a purchase cannot disappear while it still has a cost
        for lot, quantity in zip(own, after, strict=True):
            movements.append(Movement(lot.key, "split", quantity - lot.quantity, 0))
            lot.quantity = quantity
    return Step(event, tuple(movements))


def _take(history: History, event: Event, held: Sequence[Lot], is_reassigned: bool) -> Step:
    movements = _level(held) if event.method == "average" else []
    lots = {lot.key: lot for lot in held}
    proceeds = allocate(event.proceeds, [quantity for _, quantity in event.taken])
    for (key, quantity), received in zip(event.taken, proceeds, strict=True):
        lot = lots[key]
        cost, base_cost = part_of(lot.cost, quantity, lot.quantity), _base_part(lot, quantity)
        lot.quantity -= quantity
        lot.cost -= cost
        if lot.base_cost is not None and base_cost is not None:
            lot.base_cost -= base_cost
        leaves = Movement(
            key, _LEAVES[event.kind], -quantity, -cost, received if event.kind == "sell" else None,
            None if base_cost is None else -base_cost,
        )  # fmt: skip
        movements.append(leaves)
        if event.kind == "share_transfer":
            there = Lot((*key, event.number), event.to_account, lot.acquired_on, quantity, cost, base_cost)
            history.lots.append(there)
            movements.append(Movement(there.key, "transfer_in", quantity, cost, base_cost=base_cost))
    return Step(event, tuple(movements), is_reassigned)
