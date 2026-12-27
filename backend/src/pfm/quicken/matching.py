"""Finding the two records of one transfer. Quicken writes it into both registers, and it is one transaction here."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from pfm.quicken.content import Part, Row


@dataclass(eq=False)
class Leg:
    """One line of a record that names another account."""

    row: Row
    part: Part


@dataclass
class Transfers:
    """`carried` are the lines that become a transfer, with the records of the other register that say the same."""

    carried: dict[int, list[Leg]] = field(default_factory=dict)  # by id() of the part
    absorbed: dict[int, Leg] = field(default_factory=dict)  # by id() of a part that is not entered again: by whom


def _rank(leg: Leg) -> tuple[bool, int, int]:
    """Which record of a pair is entered: the one that says more, and otherwise the one that is not a trade."""
    return leg.row.trade is not None, -len(leg.row.parts), leg.row.record.line


def match_transfers(rows: Iterable[Row], currency_of: Callable[[str], str]) -> Transfers:
    result = Transfers()
    groups: defaultdict[tuple[date, str, str], list[Leg]] = defaultdict(list)
    for row in rows:
        for part in row.parts:
            if part.account is not None:
                one, other = sorted((row.account, part.account))
                groups[row.day, one, other].append(Leg(row, part))

    def join(carrier: Leg, others: Sequence[Leg]) -> None:
        result.carried.setdefault(id(carrier.part), []).extend(others)
        for other in others:
            result.absorbed[id(other.part)] = carrier

    for (_, one, other), legs in groups.items():
        sides = [leg for leg in legs if leg.row.account == one], [leg for leg in legs if leg.row.account == other]
        if currency_of(one) == currency_of(other):
            left, right = _match_equal(*sides, join)
            _match_sums(left, right, join)
            _match_sums(right, left, join)
        elif len(sides[0]) == len(sides[1]):
            # The amounts differ, so the largest one belongs to the largest one of the other currency.
            ordered = [sorted(side, key=lambda leg: leg.part.amount, reverse=place == 1) for place, side in
                       enumerate(sides)]  # fmt: skip
            for pair in zip(*ordered, strict=True):
                if pair[0].part.amount * pair[1].part.amount < 0:
                    carrier, absorbed = sorted(pair, key=_rank)
                    join(carrier, [absorbed])
    return result


def _match_equal(
    left: list[Leg], right: list[Leg], join: Callable[[Leg, Sequence[Leg]], None]
) -> tuple[list[Leg], list[Leg]]:
    """What one account gives, the other one gets. Returns what is left over."""
    waiting: defaultdict[int, list[Leg]] = defaultdict(list)
    for leg in right:
        waiting[-leg.part.amount].append(leg)
    alone = []
    for leg in left:
        if found := waiting[leg.part.amount]:
            carrier, absorbed = sorted((leg, found.pop(0)), key=_rank)
            join(carrier, [absorbed])
        else:
            alone.append(leg)
    return alone, [leg for legs in waiting.values() for leg in legs]


def _match_sums(single: list[Leg], several: list[Leg], join: Callable[[Leg, Sequence[Leg]], None]) -> None:
    """Several lines of one split can be a single amount in the other register."""
    by_row: defaultdict[int, list[Leg]] = defaultdict(list)
    for leg in several:
        by_row[id(leg.row)].append(leg)
    for legs in by_row.values():
        total = sum(leg.part.amount for leg in legs)
        found = next((leg for leg in single if leg.part.amount == -total), None)
        if len(legs) > 1 and found is not None:
            # The lines are entered, each as a transfer of its own. The single record is all of them together.
            single.remove(found)
            for leg in reversed(legs):
                join(leg, [found])
                several.remove(leg)


def match_shares(rows: Iterable[Row]) -> dict[int, tuple[Row, list[Row]]]:
    """Shares that leave one account and arrive in another one on the same day. By id() of the row that leaves."""
    leaving: defaultdict[tuple[date, str], list[Row]] = defaultdict(list)
    arriving: defaultdict[tuple[date, str], list[Row]] = defaultdict(list)
    for row in rows:
        if row.trade is not None and row.trade.kind in {"shares_out", "shares_in"}:
            side = leaving if row.trade.kind == "shares_out" else arriving
            side[row.day, row.trade.security].append(row)
    found = {}
    for place, outs in leaving.items():
        ins = arriving.get(place, [])
        for out in outs:
            others = [row for row in ins if row.account != out.account]
            chosen = next(([row] for row in others if _quantity(row) == _quantity(out)), [])
            if not chosen:  # Quicken adds each purchase by itself
                for account in dict.fromkeys(row.account for row in others):
                    own = [row for row in others if row.account == account]
                    if sum(map(_quantity, own)) == _quantity(out):
                        chosen = own
                        break
            if chosen:
                found[id(out)] = (out, chosen)
                ins = [row for row in ins if row not in chosen]
    return found


def _quantity(row: Row) -> int:
    assert row.trade is not None
    return row.trade.quantity or 0
