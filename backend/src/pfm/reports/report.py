"""What every report consists of. The page and the exported files show the same thing, so their numbers are equal."""

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from pfm.fields import to_text
from pfm.money import EXACT, allocate, format_scaled, round_to_scaled
from pfm.reports.lines import LinesWanted

Kind = Literal["text", "money", "percent", "number", "date"]
ChartKind = Literal["columns", "lines", "bars"]  # columns stand beside each other in time, bars lie below each other


class Cell(BaseModel):
    text: str | None  # an amount without a currency, or a date as YYYY-MM-DD. None if it is unknown
    lines: LinesWanted | None = None  # the entries that this amount consists of
    link: str | None = None  # a page of this application
    is_estimate: bool = False  # not from a present price or statement: see Values


class Column(BaseModel):
    title: str
    kind: Kind
    currency: str | None = None  # of all amounts below it. Otherwise each row has its own


class ReportRow(BaseModel):
    cells: list[Cell]
    level: int = 0  # a part of the row above that has a smaller one
    is_sum: bool = False
    currency: str | None = None


class ReportTable(BaseModel):
    title: str
    columns: list[Column]
    rows: list[ReportRow]
    is_list: bool = False  # its rows can be sorted, and those with parts can be closed


class Series(BaseModel):
    name: str
    amounts: list[str | None]


class Reference(BaseModel):
    """A line across a chart, for example an average or a limit of the user."""

    name: str
    amount: str


class Chart(BaseModel):
    title: str
    view: str | None = None  # charts with such a name show the same thing in different ways, and one is seen at a time
    kind: ChartKind
    currency: str
    labels: list[str]
    series: list[Series]
    is_signed: bool = False  # what is below zero looks different
    current: int | None = None  # the place of the month, quarter or year that is not over yet
    references: list[Reference] = []


class Figure(BaseModel):
    name: str
    kind: Literal["money", "percent"]
    text: str | None
    is_estimate: bool = False


class Report(BaseModel):
    title: str
    period: str
    currency: str
    choices: list[str]  # what else was chosen, in words
    figures: list[Figure]
    charts: list[Chart]
    tables: list[ReportTable]
    missing: list[str]  # what is not in the numbers
    notes: list[str]  # what else has to be known


def cell(text: str | None, *, lines: LinesWanted | None = None, link: str | None = None) -> Cell:
    return Cell(text=text, lines=lines, link=link)


def money(
    amount: int | None, *, lines: LinesWanted | None = None, link: str | None = None, is_estimate: bool = False
) -> Cell:
    return Cell(text=None if amount is None else to_text(amount), lines=lines, link=link, is_estimate=is_estimate)


EMPTY = Cell(text="")


def figure(name: str, amount: int | str | None, *, is_estimate: bool = False) -> Figure:
    text = to_text(amount) if isinstance(amount, int) else amount
    return Figure(name=name, kind="money", text=text, is_estimate=is_estimate)


def series(name: str, amounts: Iterable[int | None]) -> Series:
    return Series(name=name, amounts=[None if amount is None else to_text(amount) for amount in amounts])


def money_columns(currency: str | None, *titles: str) -> list[Column]:
    return [Column(title=title, kind="money", currency=currency) for title in titles]


def text_columns(*titles: str) -> list[Column]:
    return [Column(title=title, kind="text") for title in titles]


def readable(amount: str) -> str:
    """For a sentence: 1,234.50"""
    return f"{Decimal(amount):,}"


def percent(part: int, whole: int) -> str:
    """With one decimal place, or nothing if the whole is not more than zero."""
    if whole <= 0:
        return ""
    return format_scaled(round_to_scaled(EXACT.divide(Decimal(part) * 100, Decimal(whole)), 1), 1)


def shares(amounts: Sequence[int]) -> list[str]:
    """Each amount as a part of all of them, in percent. If none is negative, they add up to exactly 100.0."""
    if any(amount < 0 for amount in amounts) or not any(amounts):
        return [percent(amount, sum(amounts)) for amount in amounts]
    return [format_scaled(one, 1) for one in allocate(1000, list(amounts))]


def change_in_percent(before: int, now: int) -> str:
    return percent(now - before, before)
