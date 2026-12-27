"""Multiplying and dividing amounts so that nothing is lost."""

from collections.abc import Sequence
from decimal import Decimal
from fractions import Fraction
from math import floor

from pfm.money.amounts import AmountError, _checked, _exact


def multiply(number: int, places: int, factor: int, factor_places: int, result_places: int) -> int:
    """Multiply two scaled numbers and round once, halves away from zero.

    Used for a quantity times a price, or an amount times an exchange rate.
    """
    product = abs(number * factor)
    shift = places + factor_places - result_places
    if shift > 0:
        unit = 10**shift
        product = (2 * product + unit) // (2 * unit)
    else:
        product *= 10**-shift
    return _checked(-product if (number < 0) != (factor < 0) else product)


def convert(amounts: Sequence[int], rate: Fraction) -> list[int]:
    """The values of several amounts in another currency, in whole units.

    They always add up to the value of their sum, which is rounded once, halves away from zero. The units that are
    left over go to the parts with the largest remainders. Equal remainders are served in order.
    """
    direction = -1 if sum(amounts) < 0 else 1
    exact = [direction * amount * rate for amount in amounts]
    total = floor(sum(exact) + Fraction(1, 2))
    parts = [floor(value) for value in exact]
    by_remainder = sorted(range(len(parts)), key=lambda i: exact[i] - parts[i], reverse=True)
    for index in by_remainder[: total - sum(parts)]:
        parts[index] += 1
    return [_checked(direction * part) for part in parts]


def allocate(total: int, weights: Sequence[int | Decimal]) -> list[int]:
    """Divide a total in proportion to the weights, so that the parts always add up to the total.

    Each part is first rounded towards zero. The units left over go to the parts with the largest
    remainders. Equal remainders are served in order, so the result is always the same.
    """
    shares = [Fraction(_exact(weight)) for weight in weights]
    if any(share < 0 for share in shares):
        raise AmountError("a weight is negative")
    sum_of_shares = sum(shares)
    if sum_of_shares == 0:
        raise AmountError("there is nothing to divide by")
    amount = abs(total)
    exact = [amount * share / sum_of_shares for share in shares]
    parts = [int(value) for value in exact]
    by_remainder = sorted(range(len(parts)), key=lambda i: exact[i] - parts[i], reverse=True)
    for index in by_remainder[: amount - sum(parts)]:
        parts[index] += 1
    return [-part for part in parts] if total < 0 else parts
