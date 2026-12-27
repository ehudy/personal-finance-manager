"""The periods of a report: months, quarters or years, the first and the last perhaps shorter."""

from calendar import monthrange
from datetime import date, timedelta
from typing import Literal, NamedTuple

from pfm.errors import Problem

Step = Literal["month", "quarter", "year"]
Comparison = Literal["before", "year", "custom"]
MONTHS_IN = {"month": 1, "quarter": 3, "year": 12}
_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
MOST = 400
DAY = timedelta(days=1)


class Span(NamedTuple):
    first: date
    last: date
    name: str


def shown(day: date) -> str:
    return f"{day:%d/%m/%Y}"


def _month_end(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def _moved(day: date, months: int) -> date:
    """The same day so many months later or earlier, or the last one if that month is shorter."""
    place = day.year * 12 + day.month - 1 + months
    year, month = place // 12, place % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def _name(day: date, step: Step) -> str:
    if step == "month":
        return f"{_NAMES[day.month - 1]} {day.year}"
    return f"Q{(day.month + 2) // 3} {day.year}" if step == "quarter" else str(day.year)


def usual_step(first: date, last: date) -> Step:
    """So that a chart and a table can still be read."""
    months = (last.year - first.year) * 12 + last.month - first.month + 1
    return "month" if months <= 24 else "quarter" if months <= 60 else "year"


def natural_end(day: date, step: Step) -> date:
    """The last day of the month, quarter or year of a day."""
    size = MONTHS_IN[step]
    return _month_end(day.year, (day.month - 1) // size * size + size)


def is_whole(span: Span, step: Step) -> bool:
    """Whether it is a complete month, quarter or year."""
    begins = span.first.day == 1 and (span.first.month - 1) % MONTHS_IN[step] == 0
    return begins and span.last == natural_end(span.first, step)


def spans_of(first: date, last: date, step: Step) -> list[Span]:
    found: list[Span] = []
    while first <= last:
        if len(found) == MOST:
            advice = "Choose a shorter time, or quarters or years."
            raise Problem("too_many_periods", "These are too many periods for a report.", advice, field="step")
        end = min(last, natural_end(first, step))
        found.append(Span(first, end, _name(first, step)))
        if end >= last:
            break
        first = end + DAY
    return found


def compared(first: date, last: date, how: Literal["before", "year"]) -> Span:
    """The time to compare with: the same dates a year earlier, or the time directly before.

    A period of months that is not over is compared up to the same day: 1 to 25 December with 1 to 25 November.
    """
    if how == "year":
        # The last day of February is compared with the last day of February.
        end = _month_end(last.year - 1, last.month) if last == _month_end(last.year, last.month) else _moved(last, -12)
        span = _moved(first, -12), end
    elif first.day == 1:
        months = (last.year - first.year) * 12 + last.month - first.month + 1
        is_over = last == _month_end(last.year, last.month)
        span = _moved(first, -months), first - DAY if is_over else _moved(last, -months)
    else:
        span = first - (last - first) - DAY, first - DAY
    return between(*span)


def between(first: date, last: date) -> Span:
    """Any time, with its days as its name."""
    return Span(first, last, shown(first) if first == last else f"{shown(first)} to {shown(last)}")
