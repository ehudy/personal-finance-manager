"""Values that the interface sends. After validation, they are clean.

These rules are only for what comes in. What is stored was checked when it was saved, and is always shown:
if a rule could refuse it, one such value would make a whole page unusable.
"""

import re
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationInfo

from pfm.errors import Problem
from pfm.money import (
    MONEY_PLACES,
    PRICE_PLACES,
    QUANTITY_PLACES,
    RATE_PLACES,
    format_scaled,
    parse_scaled,
    price_text,
    quantity_text,
)
from pfm.names import clean, required

EARLIEST, LATEST = date(1900, 1, 1), date(2199, 12, 31)


class Fields(BaseModel):
    """What the interface sends: always a complete record. An unknown or missing field is a mistake in the interface."""

    model_config = ConfigDict(extra="forbid")


def to_minor(text: str) -> int:
    return parse_scaled(text, MONEY_PLACES)


def to_text(minor: int) -> str:
    return format_scaled(minor, MONEY_PLACES)


def to_rate(text: str) -> int:
    return parse_scaled(text, RATE_PLACES)


def to_quantity(text: str) -> int:
    return parse_scaled(text, QUANTITY_PLACES)


def to_price(text: str) -> int:
    return parse_scaled(text, PRICE_PLACES)


def _positive_quantity(text: str) -> str:
    quantity = to_quantity(text)
    if quantity <= 0:
        raise ValueError("a quantity is larger than zero")
    return quantity_text(quantity)


def _price(text: str) -> str:
    price = to_price(text)
    if price < 0:
        raise ValueError("a price is not negative")
    return price_text(price)


def _not_negative(text: str) -> str:
    amount = to_minor(text)
    if amount < 0:
        raise ValueError("this amount is not negative")
    return to_text(amount)


def _positive_rate(text: str) -> str:
    if to_rate(text) <= 0:
        raise ValueError("a rate is larger than zero")
    return text


def _read_date(value: object) -> object:
    """Without this, numbers and times would be accepted as well."""
    if isinstance(value, str) and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("not a date")
    if not isinstance(value, str | date):
        raise ValueError("not a date")
    return value


def _in_range(value: date) -> date:
    if not EARLIEST <= value <= LATEST:
        raise ValueError("the year is out of range")
    return value


def _several_lines(text: str | None) -> str | None:
    lines = [clean(line) for line in (text or "").splitlines()]
    return "\n".join(lines).strip() or None


def _at_most(longest: int) -> AfterValidator:
    """For a cleaned text, because cleaning can make it longer: some letters become two."""

    def check(text: str | None, info: ValidationInfo) -> str | None:
        if text is not None and len(text) > longest:
            raise Problem("text_too_long", f"This is longer than {longest:,} characters.", field=info.field_name)
        return text

    return AfterValidator(check)


# The number of a record. SQLite has no larger ones.
RecordId = Annotated[int, Field(ge=1, le=2**63 - 1)]
# An amount is always text, because a JSON number would pass through floating point.
MoneyText = Annotated[str, AfterValidator(lambda text: to_text(to_minor(text))), Field(examples=["-1234.50"])]
PositiveMoney = Annotated[str, AfterValidator(_not_negative), Field(examples=["1234.50"])]
QuantityText = Annotated[str, AfterValidator(_positive_quantity), Field(examples=["2.5"])]
PriceText = Annotated[str, AfterValidator(_price), Field(examples=["10.00"])]
RateText = Annotated[str, AfterValidator(_positive_rate), Field(examples=["3.6512"])]
CalendarDate = Annotated[date, BeforeValidator(_read_date), AfterValidator(_in_range)]
# A missing name and a text that is too long are explained to the user. The rest are mistakes in the interface.
Name = Annotated[str, AfterValidator(required)]
ShortText = Annotated[str | None, AfterValidator(lambda text: clean(text or "") or None), _at_most(100)]
Comment = Annotated[str | None, AfterValidator(lambda text: clean(text or "") or None), _at_most(1000)]
LongText = Annotated[str | None, AfterValidator(_several_lines), _at_most(5000)]
