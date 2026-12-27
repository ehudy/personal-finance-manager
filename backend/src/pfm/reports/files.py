"""Reports as files. They contain the numbers of the page, because they are made from the same answer."""

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell import Cell as SheetCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from pfm.reports.report import Column, Report, ReportRow, ReportTable

Format = Literal["xlsx", "csv"]
UNKNOWN = "unknown"
MEDIA = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}
_FORMATS = {"money": "#,##0.00", "percent": '0.0"%"', "number": "#,##0.########"}
_BOLD = Font(bold=True)


def _heading(column: Column) -> str:
    return f"{column.title} ({column.currency})" if column.currency else column.title


def _has_currencies(table: ReportTable) -> bool:
    """Amounts of different currencies are below each other, so each row has to say its own."""
    return any(row.currency for row in table.rows) and not any(one.title == "Currency" for one in table.columns)


def _has_estimates(table: ReportTable) -> bool:
    return any(one.is_estimate for row in table.rows for one in row.cells)


def _values(table: ReportTable, row: ReportRow) -> list[str | Decimal | date]:
    values: list[str | Decimal | date] = []
    for column, own in zip(table.columns, row.cells, strict=True):
        if own.text is None:
            values.append(UNKNOWN)
        elif column.kind == "text" or own.text == "":
            values.append(own.text)
        elif column.kind == "date":
            values.append(_day(own.text))
        else:
            values.append(Decimal(own.text))
    if _has_currencies(table):
        values.append(row.currency or "")
    if _has_estimates(table):
        names = [column.title for column, own in zip(table.columns, row.cells, strict=True) if own.is_estimate]
        values.append(", ".join(names))
    return values


def _day(text: str) -> str | date:
    """The first column of a sum has words instead of a date."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        return text


def _headings(table: ReportTable) -> list[str]:
    more = ["Currency"] if _has_currencies(table) else []
    return [*map(_heading, table.columns), *more, *(["Estimated"] if _has_estimates(table) else [])]


def _beginning(report: Report, made_at: datetime) -> list[list[str]]:
    made = f"Made on {made_at:%d/%m/%Y, %H:%M}"
    return [[one] for one in (report.title, report.period, made, f"Totals in {report.currency}", *report.choices)]


def _remarks(report: Report) -> list[str]:
    return [*(f"Not complete: {one}" for one in report.missing), *report.notes]


def _plain(value: str | Decimal | date) -> str:
    """For a CSV file. A name that begins like a formula must stay a text when another program opens it."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    return f"'{value}" if value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value


def to_csv(report: Report, made_at: datetime) -> bytes:
    """With a mark at the beginning, so that Excel reads Hebrew correctly."""
    file = io.StringIO(newline="")
    writer = csv.writer(file)
    writer.writerows(_beginning(report, made_at))
    writer.writerows([_plain(one)] for one in _remarks(report))
    for table in report.tables:
        writer.writerow([])
        writer.writerow([_plain(table.title)])
        writer.writerow([_plain(one) for one in _headings(table)])
        writer.writerows([_plain(value) for value in _values(table, row)] for row in table.rows)
    return file.getvalue().encode("utf-8-sig")


def _write(sheet: Worksheet, row: int, column: int, value: str | Decimal | date) -> SheetCell:
    place = sheet.cell(row, column)
    assert isinstance(place, SheetCell)
    place.value = value
    if isinstance(value, str):
        place.data_type = "s"  # never a formula, whatever the name of a category or payee looks like
    return place


def _add_table(book: Workbook, table: ReportTable, title: str) -> None:
    sheet = book.create_sheet(title)
    widths = [len(one) for one in _headings(table)]
    for column, heading in enumerate(_headings(table), 1):
        place = _write(sheet, 1, column, heading)
        place.font = _BOLD
        if column > 1 and column <= len(table.columns) and table.columns[column - 1].kind != "text":
            place.alignment = Alignment(horizontal="right")
    for number, row in enumerate(table.rows, 2):
        for column, value in enumerate(_values(table, row), 1):
            if value == "":
                continue
            place = _write(sheet, number, column, value)
            if isinstance(value, Decimal):
                place.number_format = _FORMATS[table.columns[column - 1].kind]
            elif isinstance(value, date):
                place.number_format = "DD/MM/YYYY"
            if column == 1 and row.level:
                place.alignment = Alignment(indent=row.level)
            if row.is_sum:
                place.font = _BOLD
            widths[column - 1] = max(
                widths[column - 1], len(f"{value:,}" if isinstance(value, Decimal) else str(value))
            )
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = min(60, width + 3)
    sheet.freeze_panes = "B2"


def to_xlsx(report: Report, made_at: datetime) -> bytes:
    """One sheet for each table, after one that says what this is."""
    book = Workbook()
    sheet = book.active
    assert isinstance(sheet, Worksheet)
    sheet.title = "Summary"
    rows = _beginning(report, made_at)
    for number, [words] in enumerate(rows, 1):
        _write(sheet, number, 1, words).font = Font(bold=number == 1, size=14 if number == 1 else 11)
    row = len(rows) + 2
    for figure in report.figures:
        _write(sheet, row, 1, f"{figure.name}, estimated" if figure.is_estimate else figure.name)
        value = _write(sheet, row, 2, Decimal(figure.text) if figure.text else UNKNOWN if figure.text is None else "")
        value.number_format = _FORMATS[figure.kind]
        row += 1
    for words in _remarks(report):
        row += 1
        _write(sheet, row, 1, words)
    sheet.column_dimensions["A"].width = 44
    sheet.column_dimensions["B"].width = 18
    for table in report.tables:
        name = "".join(one for one in table.title.replace("/", ".") if one not in r"\*?:[]")[:31]
        _add_table(book, table, name)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def make_file(report: Report, kind: Format, made_at: datetime) -> bytes:
    return to_xlsx(report, made_at) if kind == "xlsx" else to_csv(report, made_at)
