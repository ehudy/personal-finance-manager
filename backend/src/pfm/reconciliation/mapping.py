"""What the columns of a bank's file mean, and reading its rows as money and dates.

A value that cannot be read with certainty is an error that the user sees. It is never guessed.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from pfm.fields import EARLIEST, LATEST, Fields, to_minor
from pfm.money import AmountError
from pfm.names import clean, comparable
from pfm.reconciliation.files import Cell, Encoding, Table, cell_text

DateFormat = Literal["dmy", "mdy", "ymd"]
RowState = Literal["new", "ignored", "error"]
Column = int | None

_HEADERS_WITHIN = 40  # so many rows of addresses and titles can come before the table
_LONGEST_REFERENCE, _LONGEST_TEXT = 100, 1000


class Mapping(Fields):
    """Columns are counted from 0, and rows from 1, as in Excel."""

    sheet: str | None = Field(max_length=100)
    encoding: Encoding | None  # None for the one that was recognized
    header_row: int = Field(ge=0, le=5_000)  # 0 if there is none
    date_column: int = Field(ge=0, lt=60)
    date_format: DateFormat
    amount_column: Column = Field(ge=0, lt=60)  # either this one, or the two for each direction
    is_reversed: bool  # what goes out is positive in the file, as in many statements of credit cards
    out_column: Column = Field(ge=0, lt=60)
    in_column: Column = Field(ge=0, lt=60)
    decimal_mark: Literal["point", "comma"]
    reference_column: Column = Field(ge=0, lt=60)
    description_column: Column = Field(ge=0, lt=60)
    more_column: Column = Field(ge=0, lt=60)  # a second part of the description

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        in_two = self.out_column is not None or self.in_column is not None
        if in_two == (self.amount_column is not None):
            raise ValueError("the amount is in one column, or in two for each direction")
        return self


@dataclass(frozen=True)
class BankRow:
    """A row of the file, and what it means."""

    number: int  # in the file, counted from 1
    cells: list[str]
    state: RowState
    reason: str | None = None  # why it is ignored or an error
    day: date | None = None
    amount: int | None = None  # in hundredths. What goes out is negative
    reference: str | None = None
    description: str | None = None


# --- Single values ------------------------------------------------------------------------------------------------

_DATE = re.compile(r"(\d{1,4})[./\-\s](\d{1,2})[./\-\s](\d{1,4})(?:[T\s,]+\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?Z?)?")
_CURRENCY = re.compile(r"[₪$€£]|\b(?:ILS|NIS|USD|EUR|GBP)\b|ש\"ח", re.IGNORECASE)
_WITH_POINT = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?")
_WITH_COMMA = re.compile(r"(?:\d{1,3}(?:\.\d{3})+|\d+)?(?:,\d+)?")


def read_date(cell: Cell, order: DateFormat) -> date | None:
    """None if this is not a date in this order."""
    if isinstance(cell, date):
        found = cell
    elif isinstance(cell, str) and (match := _DATE.fullmatch(clean(cell))):
        parts = match.group(1, 2, 3)
        year, month, day = {"dmy": (2, 1, 0), "mdy": (2, 0, 1), "ymd": (0, 1, 2)}[order]
        if len(parts[year]) not in {2, 4} or len(parts[month]) > 2 or len(parts[day]) > 2:
            return None
        years = int(parts[year]) + (2000 if len(parts[year]) == 2 else 0)
        try:
            found = date(years, int(parts[month]), int(parts[day]))
        except ValueError:
            return None
    else:
        return None
    return found if EARLIEST <= found <= LATEST else None


def read_amount(cell: Cell, decimal_mark: str) -> int | None:
    """In hundredths. None if this is not an amount."""
    if isinstance(cell, date):
        return None
    if isinstance(cell, Decimal):
        text, is_negative = format(abs(cell), "f"), cell < 0
        decimal_mark = "point"
    else:
        text = _CURRENCY.sub("", clean(cell).replace("\N{MINUS SIGN}", "-")).replace(" ", "").replace("'", "")
        is_negative = text.startswith("-") or text.endswith("-") or (text.startswith("(") and text.endswith(")"))
        text = re.sub(r"^[-+(]|[-+)]$", "", text)
    if not text or not (_WITH_POINT if decimal_mark == "point" else _WITH_COMMA).fullmatch(text):
        return None
    plain = text.replace(",", "") if decimal_mark == "point" else text.replace(".", "").replace(",", ".")
    whole, _, places = plain.partition(".")
    if places.rstrip("0")[2:]:
        return None  # a third digit after the point is not money
    try:
        amount = to_minor(f"{whole or '0'}.{places[:2] or '0'}")
    except AmountError:
        return None
    return -amount if is_negative else amount


# --- Rows ---------------------------------------------------------------------------------------------------------


def _amount_of(row: Sequence[Cell], mapping: Mapping) -> tuple[int | None, str | None]:
    """The amount, or why it cannot be read. Neither of both if there is nothing."""

    def value(column: Column) -> tuple[int | None, bool]:
        cell = "" if column is None else row[column]
        amount = read_amount(cell, mapping.decimal_mark)
        return amount, amount is None and cell != ""

    if mapping.amount_column is not None:
        amount, is_wrong = value(mapping.amount_column)
        if is_wrong:
            return None, "The amount cannot be read."
        return (-amount if amount and mapping.is_reversed else amount), None
    (out, wrong_out), (into, wrong_in) = value(mapping.out_column), value(mapping.in_column)
    if wrong_out or wrong_in:
        return None, "The amount cannot be read."
    if out and into:
        return None, "There is an amount in both columns."
    if out:
        return -abs(out), None  # a minus only repeats what the column says
    return into if into is not None else out, None


def _text(row: Sequence[Cell], *columns: Column) -> str | None:
    parts = [clean(cell_text(row[column])) for column in columns if column is not None]
    return clean(" ".join(dict.fromkeys(filter(None, parts)))) or None


def fits(table: Table, mapping: Mapping) -> bool:
    """Whether the file has all these columns."""
    used = (
        mapping.date_column, mapping.amount_column, mapping.out_column, mapping.in_column, mapping.reference_column,
        mapping.description_column, mapping.more_column,
    )  # fmt: skip
    return all(column is None or column < table.columns for column in used) and mapping.header_row <= len(table.rows)


def read_rows(table: Table, mapping: Mapping, begins: date) -> Iterator[BankRow]:
    """Every row below the headers that is not empty. `begins` is the first day of the account."""
    for number, row in enumerate(table.rows[mapping.header_row :], mapping.header_row + 1):
        cells = [cell_text(cell) for cell in row]
        if not any(cells):
            continue
        day = read_date(row[mapping.date_column], mapping.date_format)
        amount, wrong = _amount_of(row, mapping)
        state: RowState = "new"
        reason = None
        if day is None and (amount is None or not cells[mapping.date_column]):
            state, reason = "ignored", "This is not a transaction."
        elif day is None:
            state, reason = "error", "The date cannot be read."
        elif wrong:
            state, reason = "error", wrong
        elif not amount:
            state, reason = "ignored", "There is no amount."
        elif day < begins:
            state, reason = "ignored", "This is before the account begins here."
        reference = _text(row, mapping.reference_column)
        description = _text(row, mapping.description_column, mapping.more_column)
        yield BankRow(
            number, cells, state, reason, day, amount,
            reference[:_LONGEST_REFERENCE] if reference else None, description[:_LONGEST_TEXT] if description else None,
        )  # fmt: skip


# --- Proposing ----------------------------------------------------------------------------------------------------

# How banks call their columns. The better names come first.
_NAMES = {
    "date": ("transaction date", "date of transaction", "purchase date", "תאריך עסקה", "date", "תאריך", "posting date",
             "booking date", "תאריך פעולה", "value date", "תאריך ערך"),
    "out": ("debit", "debit amount", "money out", "paid out", "withdrawal", "withdrawals", "out", "חובה", "בחובה",
            "סכום חובה"),
    "in": ("credit", "credit amount", "money in", "paid in", "deposit", "deposits", "in", "זכות", "בזכות", "סכום זכות"),
    "amount": ("amount", "transaction amount", "charge amount", "amount charged", "סכום חיוב", "סכום", "סכום לחיוב",
               "סכום בש\"ח", "סכום החיוב", "זכות/חובה", "חובה/זכות", "₪ זכות/חובה", "סכום עסקה", "value"),
    "reference": ("reference", "reference number", "ref", "ref.", "transaction id", "check number", "אסמכתא",
                  "אסמכתה", "מספר אסמכתא", "מס' אסמכתא", "מספר שובר"),
    "description": ("description", "payee", "merchant", "merchant name", "name", "details", "narrative", "תיאור",
                    "תאור", "הפעולה", "תיאור פעולה", "תיאור התנועה", "שם בית עסק", "שם בית העסק", "בית עסק", "פרטים"),
    "more": ("memo", "notes", "note", "additional details", "more details", "details", "פרטים נוספים", "הערות", "פרטים",
             "תאור מורחב", "תיאור מורחב", "עבור"),
}  # fmt: skip


def _heading(cell: Cell) -> str:
    return comparable(cell_text(cell)).rstrip(":*")


def headers_of(table: Table, header_row: int) -> list[str]:
    """What the columns are called. A saved mapping is found by them."""
    return [_heading(cell) for cell in table.rows[header_row - 1]] if 0 < header_row <= len(table.rows) else []


def _by_names(headings: Sequence[str]) -> dict[str, int]:
    """The columns by what they are. No column is used twice."""
    found: dict[str, int] = {}
    for what, names in _NAMES.items():
        free = {column: heading for column, heading in enumerate(headings) if column not in found.values()}
        columns = [column for name in names for column, heading in free.items() if heading == name]
        # "Amount (ILS)" and "Date of purchase" also count, but less than the exact name.
        columns += [c for name in names for c, heading in free.items() if heading.startswith((f"{name} ", f"{name}("))]
        if columns and not (what == "amount" and "out" in found and "in" in found):
            found[what] = columns[0]
    if not ("out" in found and "in" in found):
        found = {what: column for what, column in found.items() if what not in {"out", "in"}}
    return found


def _by_contents(rows: Sequence[Sequence[Cell]]) -> dict[str, int]:
    """Without headers: the first column with dates, the last one with amounts, and the one with the longest texts."""
    sample = [row for row in rows if any(cell != "" for cell in row)][:50]
    if not sample:
        return {}
    columns = range(len(sample[0]))
    found: dict[str, int] = {}
    is_date = [sum(read_date(row[c], _date_format([row], c)) is not None for row in sample) for c in columns]
    is_amount = [sum(read_amount(row[c], _decimal_mark([row], [c])) is not None for row in sample) for c in columns]
    dates = [c for c in columns if 2 * is_date[c] > len(sample)]
    amounts = [c for c in columns if 2 * is_amount[c] > len(sample) and c not in dates]
    texts = {c: sum(len(cell_text(row[c])) for row in sample) for c in columns if c not in dates and c not in amounts}
    if dates:
        found["date"] = dates[0]
    if amounts:
        # The last one is often the balance. It has a value in every row, and so has the amount.
        found["amount"] = amounts[-2] if len(amounts) > 1 else amounts[0]
    if any(texts.values()):
        found["description"] = max(texts, key=lambda c: texts[c])
    return found


def _date_format(rows: Sequence[Sequence[Cell]], column: int) -> DateFormat:
    """Day before month, unless the dates say something else."""
    parts = [re.split(r"[./\-\s]", clean(cell))[:3] for row in rows if isinstance(cell := row[column], str) and cell]
    dates = [[int(part) for part in one] for one in parts if len(one) == 3 and all(part.isdecimal() for part in one)]
    if dates and all(len(one[0]) == 4 for one in parts if len(one) == 3):
        return "ymd"
    if any(one[1] > 12 for one in dates) and not any(one[0] > 12 for one in dates):
        return "mdy"
    return "dmy"


def _decimal_mark(rows: Sequence[Sequence[Cell]], columns: Sequence[int]) -> Literal["point", "comma"]:
    texts = [cell for row in rows for column in columns if isinstance(cell := row[column], str)]
    with_comma = sum(bool(re.search(r"\d,\d{1,2}\D*$", text)) for text in texts)
    return "comma" if with_comma > sum(bool(re.search(r"\.\d{1,2}\D*$", text)) for text in texts) else "point"


def propose(table: Table, *, is_debt: bool) -> Mapping:
    """What the columns probably mean. The user sees the result, and can change all of it."""
    header_row = 0
    found: dict[str, int] = {}
    for number in range(1, min(_HEADERS_WITHIN, len(table.rows)) + 1):
        names = _by_names(headers_of(table, number))
        if "date" in names and ("amount" in names or "out" in names) and len(names) > len(found):
            header_row, found = number, names
    rows = table.rows[header_row:]
    if not header_row:
        found = _by_contents(rows)
    day = found.get("date", 0)
    amount = None if "out" in found else found.get("amount", min(1, table.columns - 1))
    of_money = [column for column in (amount, found.get("out"), found.get("in")) if column is not None]
    decimal_mark = _decimal_mark(rows, of_money)
    amounts = [] if amount is None else [read_amount(row[amount], decimal_mark) or 0 for row in rows]
    return Mapping(
        sheet=table.sheet, encoding=table.encoding, header_row=header_row, date_column=day,
        date_format=_date_format(rows, day), amount_column=amount,
        # A credit card says what was paid without a minus.
        is_reversed=is_debt and sum(value > 0 for value in amounts) > sum(value < 0 for value in amounts),
        out_column=found.get("out"), in_column=found.get("in"), decimal_mark=decimal_mark,
        reference_column=found.get("reference"), description_column=found.get("description"),
        more_column=found.get("more"),
    )  # fmt: skip
