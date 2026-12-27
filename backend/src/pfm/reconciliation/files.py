"""Reading a table from a file of the bank: CSV or Excel. Nothing here knows what the columns mean."""

import csv
import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Context, Decimal
from numbers import Real
from typing import Literal

from openpyxl import load_workbook

from pfm.errors import Problem

Encoding = Literal["utf-8", "utf-16", "cp1255", "cp1252"]
Format = Literal["csv", "xlsx"]
Cell = str | Decimal | date

LARGEST_FILE = 5_000_000
_LARGEST_UNPACKED = 100_000_000
_MOST_ROWS, _MOST_COLUMNS = 5_000, 60
# Excel itself knows no more digits of a number. The rest is only noise from its way of storing it.
_EXCEL = Context(prec=15)
_SAVE_AGAIN = "Open it in Excel, save it as an Excel workbook (.xlsx) or as CSV, and choose the new file."


@dataclass(frozen=True)
class Table:
    format: Format
    rows: list[list[Cell]]  # of the same length. An empty cell is an empty text
    encoding: Encoding | None = None  # only of a CSV file
    sheets: tuple[str, ...] = ()  # only of an Excel file
    sheet: str | None = None

    @property
    def columns(self) -> int:
        return len(self.rows[0]) if self.rows else 0


def cell_text(cell: Cell) -> str:
    """A cell as the user reads it."""
    if isinstance(cell, date):
        return f"{cell:%d/%m/%Y}"
    return format(cell, "f") if isinstance(cell, Decimal) else cell


def _unreadable(title: str, advice: str = _SAVE_AGAIN) -> Problem:
    return Problem("file_unreadable", title, advice, field="file")


def _even(rows: list[list[Cell]]) -> list[list[Cell]]:
    """All rows as wide as the widest one, without the empty columns and rows at the end."""

    def width(row: list[Cell]) -> int:
        return max((number for number, cell in enumerate(row, 1) if cell != ""), default=0)

    while rows and not width(rows[-1]):
        rows.pop()
    widest = max(map(width, rows), default=0)
    if not widest:
        raise _unreadable("This file is empty.", "Choose another file.")
    if widest > _MOST_COLUMNS:
        raise _unreadable(f"This file has more than {_MOST_COLUMNS} columns.", "Is it a statement of your bank?")
    return [(row + [""] * widest)[:widest] for row in rows]


# --- Text ---------------------------------------------------------------------------------------------------------


def _decode(content: bytes, wanted: Encoding | None) -> tuple[str, Encoding]:
    """In old files, Hebrew letters follow each other, while accented letters of other languages stand alone."""
    options: tuple[Encoding, ...]
    if wanted:
        options = (wanted,)
    elif content.startswith((b"\xff\xfe", b"\xfe\xff")):
        options = ("utf-16",)
    elif re.search(rb"[\xe0-\xfa]{2}", content):
        options = ("utf-8", "cp1255", "cp1252")
    else:
        options = ("utf-8", "cp1252", "cp1255")
    for encoding in options:
        try:
            return content.decode(encoding).removeprefix("\ufeff"), encoding
        except UnicodeDecodeError:
            continue
    raise _unreadable("The letters of this file cannot be read.", "Choose another encoding, or save the file as UTF-8.")


def _split(text: str, delimiter: str) -> list[list[Cell]]:
    rows: list[list[Cell]] = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
            rows.append([cell.strip() for cell in row])
            if len(rows) > _MOST_ROWS:
                raise _unreadable(f"This file has more than {_MOST_ROWS:,} rows.", "Import a shorter period.")
    except csv.Error:
        raise _unreadable("This file cannot be read as a table.") from None
    return rows


def _delimiter(text: str) -> str:
    """The one that divides most rows into the same number of columns."""
    beginning = "\n".join(text.splitlines()[:50])

    def quality(delimiter: str) -> tuple[int, int]:
        widths = Counter(len(row) for row in _split(beginning, delimiter) if len(row) > 1)
        [(width, times)] = widths.most_common(1) or [(0, 0)]
        return times, width

    return max(",;\t|", key=quality)


def _read_text(content: bytes, encoding: Encoding | None) -> Table:
    text, used = _decode(content, encoding)
    if text.lstrip().startswith("<"):
        raise _unreadable("This is a web page, although its name may say something else.")
    if "\0" in text:
        raise _unreadable("This is not a CSV or Excel file.")
    return Table("csv", _even(_split(text, _delimiter(text))), encoding=used)


# --- Excel --------------------------------------------------------------------------------------------------------


def _excel_cell(value: object) -> Cell:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, Real):
        return _EXCEL.create_decimal(str(value))
    return " ".join(str(value).split())


def _read_excel(content: bytes, wanted: str | None) -> Table:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(part.file_size for part in archive.infolist()) > _LARGEST_UNPACKED:
                raise _unreadable("This file is too large.", "Import a shorter period.")
        # Without its formulas: what counts is what the bank has calculated.
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        try:
            sheets = tuple(sheet.title for sheet in book.worksheets)
            if not sheets:
                raise _unreadable("This file has no sheet with a table.")
            name = wanted if wanted in sheets else sheets[0]
            rows: list[list[Cell]] = []
            # Some banks write a wrong size into the file, and then only one cell would be read.
            book[name].reset_dimensions()
            for row in book[name].iter_rows(values_only=True):
                rows.append([_excel_cell(value) for value in row])
                if len(rows) > _MOST_ROWS:
                    raise _unreadable(f"This sheet has more than {_MOST_ROWS:,} rows.", "Import a shorter period.")
        finally:
            book.close()
    except Problem:
        raise
    except Exception as error:  # a damaged file can break the library anywhere
        raise _unreadable("This Excel file cannot be read.") from error
    return Table("xlsx", _even(rows), sheets=sheets, sheet=name)


def read_table(content: bytes, *, encoding: Encoding | None = None, sheet: str | None = None) -> Table:
    """What the file is follows from its content. Its name is often wrong."""
    if len(content) > LARGEST_FILE:
        raise _unreadable("This file is larger than 5 MB.", "Import a shorter period.")
    if content.startswith(b"PK\x03\x04"):
        return _read_excel(content, sheet)
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise _unreadable("This is an Excel file of the old kind (.xls).")
    if content.startswith(b"%PDF"):
        raise _unreadable("This is a PDF.", "Download the statement as Excel or CSV from the website of your bank.")
    return _read_text(content, encoding)
