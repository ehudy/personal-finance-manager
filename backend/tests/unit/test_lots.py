"""Lots without a database: every number of docs/INVESTMENT_RULES.md, sections 4 to 8."""

from dataclasses import replace
from datetime import date

import pytest

from pfm.ledger.lots import Event, History, Method, replay

UNIT = 10**8
A, B = 1, 2  # two accounts


def shares(quantity: int) -> int:
    return quantity * UNIT


def buy(number: int, quantity: int, cost: int, day: date = date(2026, 1, 10), account: int = A) -> Event:
    return Event(
        number, "buy", day, (number, number), account, quantity=shares(quantity), cost=cost, base_cost=cost * 3
    )


def sell(
    number: int, quantity: int, proceeds: int = 0, day: date = date(2026, 3, 1), method: Method = "fifo",
    kind: str = "sell",
) -> Event:  # fmt: skip
    return Event(
        number, kind, day, (number, number), A, B if kind == "share_transfer" else 0, shares(quantity),
        proceeds=proceeds, method=method,
    )  # fmt: skip


TWO_LOTS = [buy(1, 100, 100500), buy(2, 50, 60000, date(2026, 2, 1))]


def left(history: History, account: int = A) -> list[tuple[int, int]]:
    return [(lot.quantity // UNIT, lot.cost) for lot in history.open_lots(account)]


@pytest.mark.parametrize(
    ("method", "taken", "cost", "gain", "rest"),
    [
        ("fifo", (), 124500, 54900, [(30, 36000)]),
        ("lifo", (), 130350, 49050, [(30, 30150)]),
        ("average", (), 128400, 51000, [(30, 32100)]),
        ("specific", (((1,), shares(90)), ((2,), shares(30))), 126450, 52950, [(10, 10050), (20, 24000)]),
    ],
)
def test_the_four_methods(method: Method, taken, cost: int, gain: int, rest: list[tuple[int, int]]) -> None:
    sale = replace(sell(3, 120, 179400, method=method), taken=taken)
    history = replay([*TWO_LOTS, sale])
    step = history.steps[-1]
    assert (step.cost, step.gain, step.base_cost) == (cost, gain, cost * 3)
    assert left(history) == rest
    assert sum(one.proceeds or 0 for one in step.movements) == 179400
    assert not step.is_reassigned


def test_no_cent_is_lost() -> None:
    history = replay([buy(1, 3, 10000), *(sell(n, 1) for n in (2, 3, 4))])
    assert [step.cost for step in history.steps[1:]] == [3333, 3334, 3333]
    assert history.open_lots() == []
    assert history.lots[0].cost == 0


def test_splits() -> None:
    def split(new: int, old: int) -> Event:
        # On the day of a purchase, but it applies before it.
        return Event(9, "split", date(2026, 2, 1), (9, 9), ratio=(new, old))

    assert left(replay([buy(1, 100, 100500), split(2, 1)])) == [(200, 100500)]
    history = replay([*TWO_LOTS, split(1, 3)])
    assert [lot.quantity for lot in history.open_lots()] == [3333333333, shares(50)]
    # An older purchase that is added later is split as well.
    assert left(replay([buy(1, 100, 100500), split(2, 1), buy(3, 10, 5000, date(2025, 1, 1))])) == [
        (20, 5000), (200, 100500),
    ]  # fmt: skip
    tiny = replace(buy(1, 1, 100), quantity=1)
    assert [event.number for event in replay([tiny, split(1, 3)]).impossible] == [9]


def test_shares_move_to_another_account_with_their_history() -> None:
    history = replay([*TWO_LOTS, sell(3, 120, kind="share_transfer")])
    assert left(history) == [(30, 36000)]
    there = history.open_lots(B)
    assert [(lot.key, lot.acquired_on, lot.quantity, lot.cost) for lot in there] == [
        ((1, 3), date(2026, 1, 10), shares(100), 100500),
        ((2, 3), date(2026, 2, 1), shares(20), 24000),
    ]
    assert history.steps[-1].gain == -124500  # only a sale has a gain


def test_nothing_that_is_not_there_can_be_sold() -> None:
    too_many, too_early = sell(3, 151), sell(4, 1, day=date(2026, 1, 9))
    elsewhere = replace(sell(5, 1), account=B)
    history = replay([*TWO_LOTS, too_many, too_early, elsewhere])
    assert [event.number for event in history.impossible] == [4, 3, 5]
    assert left(history) == [(100, 100500), (50, 60000)]
    chosen = replace(sell(3, 60, method="specific"), taken=(((2,), shares(60)),))
    assert replay([*TWO_LOTS, chosen]).impossible == [chosen]


def test_a_sale_keeps_its_shares() -> None:
    first = replay([*TWO_LOTS, sell(3, 120)])
    sale = first.steps[-1].event  # now with its shares
    older = buy(4, 10, 1, date(2025, 1, 1))
    later = replay([*TWO_LOTS, older, sale])
    assert later.steps[-1].cost == 124500
    assert not later.steps[-1].is_reassigned
    again = replay([*TWO_LOTS, older, sale], reassign=frozenset({3}))
    assert again.steps[-1].cost == 1 + 100500 + 12000
    assert again.steps[-1].is_reassigned
    # If its shares are gone, it takes others, which is also said.
    without = replay([TWO_LOTS[1], buy(5, 100, 90000), sale])
    assert without.steps[-1].is_reassigned
    assert without.impossible == []
