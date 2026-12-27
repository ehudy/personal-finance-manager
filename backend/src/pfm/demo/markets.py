"""Invented exchange rates and prices. They are the same in every demo, and none of them is real."""

import random
from datetime import date, timedelta
from decimal import Decimal


class Course:
    """A value that moves a little every day, always as an exact number."""

    def __init__(self, name: str, begin: str, first: date, *, percent_a_year: int, restless: int, places: str) -> None:
        self._random = random.Random(name)  # noqa: S311 - nothing here is secret
        self._first, self._places = first, Decimal(places)
        self._trend, self._restless = percent_a_year * 1000 // 365, restless
        self._known = [Decimal(begin)]

    def on(self, day: date) -> Decimal:
        while len(self._known) <= (day - self._first).days:
            step = self._trend + self._random.randint(-self._restless, self._restless)
            self._known.append(self._known[-1] * (100_000 + step) / 100_000)
        return self._known[(day - self._first).days].quantize(self._places)


def rates(first: date) -> dict[str, Course]:
    """What one unit of a currency costs in shekels."""
    return {
        "USD": Course("dollar", "3.68", first, percent_a_year=-4, restless=260, places="0.0001"),
        "EUR": Course("euro", "3.92", first, percent_a_year=1, restless=240, places="0.0001"),
        "GBP": Course("pound", "4.62", first, percent_a_year=-1, restless=240, places="0.0001"),
    }


def prices(first: date) -> dict[str, Course]:
    """What one share costs in the currency of the security, or in agorot. A split is not in it."""
    return {
        "Acorn Semiconductors": Course("acorn", "412.50", first, percent_a_year=24, restless=1900, places="0.01"),
        "World Shares ETF": Course("world", "96.20", first, percent_a_year=11, restless=800, places="0.01"),
        "Lantern Energy": Course("lantern", "38.75", first, percent_a_year=-9, restless=1500, places="0.01"),
        "Maple Dividend Fund": Course("maple", "21.40", first, percent_a_year=6, restless=450, places="0.01"),
        "Cypress 35 Index Fund": Course("cypress", "1842.0", first, percent_a_year=13, restless=850, places="0.1"),
        "State Bond 2029": Course("bond", "97.80", first, percent_a_year=1, restless=130, places="0.01"),
        "Harvest Foods": Course("harvest", "2310.0", first, percent_a_year=5, restless=1300, places="0.1"),
    }


def twice_a_week(first: date, last: date) -> list[date]:
    """Mondays and Thursdays, and both ends."""
    days = (first + timedelta(days=number) for number in range((last - first).days + 1))
    return [day for day in days if day.weekday() in {0, 3} or day in {first, last}]
