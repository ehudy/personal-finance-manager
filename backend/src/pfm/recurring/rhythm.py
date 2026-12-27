"""On which days something comes again. Every day is calculated from the first one, never from the one before.

So a payment on the 31st falls on the last day of a shorter month, and returns to the 31st afterwards.
"""

import calendar
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from pfm.db.models import Unit
from pfm.fields import LATEST

_DAYS: dict[Unit, int] = {"day": 1, "week": 7}
_MONTHS: dict[Unit, int] = {"month": 1, "year": 12}


@dataclass(frozen=True)
class Rhythm:
    start: date
    unit: Unit
    interval: int
    end: date | None = None  # the last possible day
    times: int | None = None  # how often at most, counted from the first day

    def day(self, number: int) -> date | None:
        """The day with this number, counted from 0. None after the end."""
        if self.times is not None and number >= self.times:
            return None
        if self.unit in _DAYS:
            days = number * self.interval * _DAYS[self.unit]
            if days > (LATEST - self.start).days:
                return None
            day = self.start + timedelta(days=days)
        else:
            years, month = divmod(self.start.month - 1 + number * self.interval * _MONTHS[self.unit], 12)
            year = self.start.year + years
            if year > LATEST.year:
                return None
            last = calendar.monthrange(year, month + 1)[1]
            day = date(year, month + 1, min(self.start.day, last))
        return None if self.end is not None and day > self.end else day

    def _first_after(self, after: date) -> int:
        """The number of the first day after another one."""
        if after < self.start:
            return 0
        if self.unit in _DAYS:
            number = (after - self.start).days // (self.interval * _DAYS[self.unit])
        else:
            months = (after.year - self.start.year) * 12 + after.month - self.start.month
            number = months // (self.interval * _MONTHS[self.unit])
        while (day := self.day(number)) is not None and day <= after:
            number += 1
        return number

    def after(self, after: date) -> Iterator[date]:
        """Every day after another one, without that one."""
        number = self._first_after(after)
        while (day := self.day(number)) is not None:
            yield day
            number += 1

    def between(self, after: date, until: date) -> Iterator[date]:
        """Every day after the first one, up to and including the second one."""
        for day in self.after(after):
            if day > until:
                return
            yield day

    def contains(self, day: date) -> bool:
        return next(self.after(day - timedelta(days=1)), None) == day
