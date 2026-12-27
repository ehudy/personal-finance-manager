from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pfm.money import AmountError, allocate, format_scaled, multiply, parse_scaled, round_to_scaled, scaled_to_decimal

amounts = st.integers(min_value=-(10**15 - 1), max_value=10**15 - 1)
places = st.sampled_from([0, 2, 8, 10])


@pytest.mark.parametrize(
    ("text", "digits", "number"),
    [("1234.50", 2, 123450), ("-0.05", 2, -5), ("0", 2, 0), ("7", 8, 700000000), ("3.6512", 10, 36512000000)],
)
def test_reads_exact_text(text: str, digits: int, number: int) -> None:
    assert parse_scaled(text, digits) == number


@pytest.mark.parametrize(
    "text", ["", "1,234.50", "1e3", "NaN", "Infinity", " 1", "1 ", "+1", ".5", "1.", "0.001", "١٢", "1\n", "9" * 19]
)
def test_refuses_anything_unclear(text: str) -> None:
    with pytest.raises(AmountError):
        parse_scaled(text, 2)


@given(amounts, places)
def test_text_and_number_are_the_same_value(number: int, digits: int) -> None:
    text = format_scaled(number, digits)
    assert parse_scaled(text, digits) == number
    assert Decimal(text) == scaled_to_decimal(number, digits)


@pytest.mark.parametrize(
    ("value", "number"),
    [("0.005", 1), ("-0.005", -1), ("0.004999", 0), ("2.675", 268), ("-2.675", -268), ("1.005", 101)],
)
def test_halves_round_away_from_zero(value: str, number: int) -> None:
    assert round_to_scaled(Decimal(value), 2) == number


def test_floating_point_is_refused() -> None:
    with pytest.raises(TypeError):
        round_to_scaled(0.1, 2)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        allocate(100, [0.5, 0.5])  # type: ignore[list-item]


def test_too_large_is_refused() -> None:
    with pytest.raises(AmountError):
        multiply(10**14, 2, 10**12, 8, 2)


@given(amounts, st.integers(min_value=-(10**12), max_value=10**12))
def test_multiplying_agrees_with_decimal(number: int, rate: int) -> None:
    expected = round_to_scaled_or_none(scaled_to_decimal(number, 2) * scaled_to_decimal(rate, 10))
    if expected is None:
        with pytest.raises(AmountError):
            multiply(number, 2, rate, 10, 2)
    else:
        assert multiply(number, 2, rate, 10, 2) == expected


def round_to_scaled_or_none(value: Decimal) -> int | None:
    try:
        return round_to_scaled(value, 2)
    except AmountError:
        return None


def test_the_example_of_the_accounting_rules() -> None:
    # 100.00 USD split as 33.33, 33.33 and 33.34 at a rate of 3.6512
    total = multiply(10000, 2, 36512000000, 10, 2)
    assert total == 36512
    assert allocate(total, [3333, 3333, 3334]) == [12170, 12169, 12173]


@given(amounts, st.lists(st.integers(min_value=0, max_value=10**12), min_size=1, max_size=20).filter(any))
def test_parts_always_add_up_and_are_never_off_by_a_unit(total: int, weights: list[int]) -> None:
    parts = allocate(total, weights)
    assert sum(parts) == total
    for part, weight in zip(parts, weights, strict=True):
        assert abs(part * sum(weights) - total * weight) < sum(weights)


@pytest.mark.parametrize("weights", [[], [0, 0], [1, -1]])
def test_impossible_divisions_are_refused(weights: list[int]) -> None:
    with pytest.raises(AmountError):
        allocate(100, weights)
