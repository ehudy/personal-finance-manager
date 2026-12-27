"""Between text, Decimal, and the scaled whole numbers in the database.

A scaled number is the value without its decimal point: 1234.50 with 2 places is 123450.
"""

import re
from decimal import ROUND_HALF_UP, Context, Decimal, DivisionByZero, FloatOperation, InvalidOperation, Overflow

MONEY_PLACES = 2
QUANTITY_PLACES = 8
PRICE_PLACES = 8
RATE_PLACES = 10

# ROUND_HALF_UP rounds halves away from zero, for negative amounts too.
# FloatOperation makes any mixing with binary floating point an error instead of a silent inaccuracy.
EXACT = Context(prec=50, rounding=ROUND_HALF_UP, traps=[InvalidOperation, DivisionByZero, Overflow, FloatOperation])

# Far above any household amount, and small enough that adding thousands of them fits into SQLite's numbers.
LARGEST = 10**15 - 1

_NUMBER = re.compile(r"-?[0-9]{1,18}(\.[0-9]+)?", re.ASCII)


class AmountError(ValueError):
    """The text or number is not an acceptable amount. The message never repeats the value."""


def _checked(number: int) -> int:
    if abs(number) > LARGEST:
        raise AmountError("the amount is too large")
    return number


def _exact(number: int | Decimal) -> Decimal:
    # Checked while running as well, because a float would work and be slightly wrong.
    if isinstance(number, bool) or not isinstance(number, int | Decimal):
        raise TypeError("only whole numbers and Decimal are exact")
    result = Decimal(number)
    if not result.is_finite():
        raise AmountError("not a number")
    return result


def parse_scaled(text: str, places: int) -> int:
    """Read an amount sent by the interface, such as "-1234.5". Extra decimals are refused, never rounded."""
    if not _NUMBER.fullmatch(text):
        raise AmountError("not a number")
    whole, _, decimals = text.partition(".")
    if len(decimals) > places:
        raise AmountError(f"more than {places} decimal places")
    return _checked(int(whole + decimals.ljust(places, "0")))


def format_scaled(number: int, places: int) -> str:
    """The opposite of parse_scaled, always with all decimal places."""
    digits = str(abs(number)).rjust(places + 1, "0")
    sign = "-" if number < 0 else ""
    return f"{sign}{digits[:-places]}.{digits[-places:]}" if places else f"{sign}{digits}"


def _short(number: int, places: int, at_least: int) -> str:
    whole, _, decimals = format_scaled(number, places).partition(".")
    decimals = decimals.rstrip("0").ljust(at_least, "0")
    return f"{whole}.{decimals}" if decimals else whole


def quantity_text(number: int) -> str:
    """A number of shares, without zeros at the end: 2.5"""
    return _short(number, QUANTITY_PLACES, 0)


def price_text(number: int) -> str:
    """A price, with at least two decimal places: 10.00"""
    return _short(number, PRICE_PLACES, 2)


def scaled_to_decimal(number: int, places: int) -> Decimal:
    return Decimal(number).scaleb(-places, EXACT)


def round_to_scaled(value: Decimal, places: int) -> int:
    """Round once, at the end of a calculation. Halves go away from zero."""
    unit = Decimal(1).scaleb(-places, EXACT)
    return _checked(int(_exact(value).quantize(unit, context=EXACT).scaleb(places, EXACT)))
