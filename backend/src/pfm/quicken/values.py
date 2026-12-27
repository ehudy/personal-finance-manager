"""Dates and numbers as Quicken writes them. They are read exactly, or not at all."""

import re
from collections.abc import Iterable
from datetime import date
from fractions import Fraction
from typing import Literal

from pfm.fields import EARLIEST, LATEST
from pfm.money import LARGEST

DateOrder = Literal["day", "month"]  # which one comes first
DecimalSign = Literal[".", ","]

_DATE = re.compile(r"(\d{1,4})\s*[/.\-]\s*(\d{1,2})\s*([/.\-'\u2019])\s*(\d{1,4})")
_FRACTION = re.compile(r"(?:(\d+)\s+)?(\d+)/(\d+)")
_CENTURY = 50  # without any other sign, the years from 50 on belong to the last century


class Unreadable(ValueError):
    """The message says what is wrong, for the list of records that need a review."""


def has_new_years(texts: Iterable[str]) -> bool:
    """Quicken writes 1/5'04 from the year 2000 on, and 1/5/99 before. Other programs do not know the difference."""
    return any("'" in text or "\u2019" in text for text in texts)


def find_order(texts: Iterable[str]) -> tuple[DateOrder, bool]:
    """Whether the day or the month comes first, and whether that is certain."""
    days = months = 0
    for text in texts:
        if (found := _DATE.fullmatch(text)) and len(found[1]) < 3:
            days += int(found[1]) > 12
            months += int(found[2]) > 12
    return ("day" if days > months else "month"), (days > 0) != (months > 0)


def read_date(text: str, order: DateOrder, *, new_years: bool) -> date:
    found = _DATE.fullmatch(text.strip())
    if found is None:
        raise Unreadable(f"the date {text} cannot be read" if text else "it has no date")
    first, second, sign, last = int(found[1]), int(found[2]), found[3], int(found[4])
    if len(found[1]) == 4:
        year, month, day = first, second, last
    else:
        day, month = (first, second) if order == "day" else (second, first)
        year = last
        if len(found[4]) < 3:
            is_new = sign in "'\u2019" or (not new_years and last < _CENTURY)
            year += 2000 if is_new else 1900
    try:
        result = date(year, month, day)
    except ValueError:
        raise Unreadable(f"the date {text} does not exist in this order of day and month") from None
    if not EARLIEST <= result <= LATEST:
        raise Unreadable(f"the year of the date {text} is out of range")
    return result


def find_decimal_sign(amounts: Iterable[str]) -> DecimalSign:
    """Amounts always have two decimals, so the last sign says which one is used."""
    points = commas = 0
    for text in amounts:
        points += text[-3:-2] == "."
        commas += text[-3:-2] == ","
    return "," if commas > points else "."


def read_number(text: str, places: int, sign: DecimalSign) -> int:
    """A scaled number. Prices of old files can be fractions, such as 12 3/4."""
    plain = text.replace("\u00a0", " ").strip()
    if broken := _FRACTION.fullmatch(plain):
        whole, upper, lower = int(broken[1] or 0), int(broken[2]), int(broken[3])
        if lower == 0:
            raise Unreadable(f"the number {text} cannot be read")
        exact = (whole + Fraction(upper, lower)) * 10**places
    else:
        plain = plain.replace(" ", "").replace("," if sign == "." else ".", "").replace(sign, ".")
        if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", plain):
            raise Unreadable(f"the number {text} cannot be read" if text else "a number is missing")
        exact = Fraction(plain) * 10**places
    if exact.denominator != 1:
        raise Unreadable(f"the number {text} has more than {places} decimal places")
    if abs(exact.numerator) > LARGEST:
        raise Unreadable(f"the number {text} is too large")
    return int(exact.numerator)
