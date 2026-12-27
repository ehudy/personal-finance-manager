"""Dividing a QIF file into its records. Nothing here knows what they mean.

A file consists of sections, which begin with a line such as `!Type:Bank`. Each record is a few lines that begin with
a letter, and ends with `^`. What this reader does not know, it passes on, so that it can be reported.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, get_args

from pfm.errors import Problem

Encoding = Literal["utf-8", "utf-16", "cp1255", "cp1252"]
ENCODINGS: tuple[Encoding, ...] = get_args(Encoding)
# Sections with the entries of an account, and what Quicken calls such an account.
REGISTERS = {
    "bank": "Bank", "cash": "Cash", "ccard": "CCard", "oth a": "Oth A", "oth l": "Oth L", "invst": "Invst",
    "port": "Invst",
}  # fmt: skip


@dataclass(frozen=True)
class Record:
    """Its fields are in the order of the file. A line of the price history has no letter."""

    file: str
    line: int  # the first one, counted from 1
    section: str  # in small letters: "account", "cat", "security", "prices", or one of the registers
    account: str | None  # to which register it belongs. None if the file does not say it
    fields: tuple[tuple[str, str], ...]

    def get(self, letter: str) -> str:
        """The first field with this letter, or an empty text."""
        return next((value for name, value in self.fields if name == letter), "")

    @property
    def lines(self) -> list[str]:
        return [f"{name}{value}" for name, value in self.fields]


def decode(content: bytes, wanted: Encoding | None) -> tuple[str, Encoding]:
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
    # Old files can contain single characters that are damaged. Everything else is still worth reading.
    encoding = options[-1]
    return content.decode(encoding, "replace").removeprefix("\ufeff"), encoding


def _not_qif(name: str) -> Problem:
    advice = "In Quicken, choose File, Export, QIF File. Quicken's own data files cannot be read."
    return Problem("no_qif", f"{name} is not a QIF file.", advice, field="files")


def read(name: str, text: str) -> Iterator[Record]:
    """All records of a file, in their order."""
    if "\0" in text or not any(line.startswith("!") for line in text.splitlines()[:50]):
        raise _not_qif(name)
    section, account = "", None
    accounts_in_section: list[str] = []
    fields: list[tuple[str, str]] = []
    began = 0

    def finished() -> Iterator[Record]:
        nonlocal fields
        if fields:
            record = Record(name, began, section, account if section in REGISTERS else None, tuple(fields))
            if section == "account":
                accounts_in_section.append(record.get("N"))
            yield record
        fields = []

    for number, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), start=1):
        line = raw.strip("\x1a \t")
        if not line:
            continue
        if line.startswith("!"):
            yield from finished()  # the last record of a section sometimes lacks its end
            title = line[1:].strip().lower()
            if title.startswith(("option:", "clear:")):
                continue
            section = " ".join(title.removeprefix("type:").split())
            if section == "account":
                accounts_in_section = []
            elif section in REGISTERS:
                # One account right before the entries says to which they belong. More of them are only a list.
                account = accounts_in_section[0] if len(accounts_in_section) == 1 else None
                accounts_in_section = []
        elif line.startswith("^"):
            yield from finished()
        else:
            if not fields:
                began = number
            fields.append(("", line) if section == "prices" else (line[0], line[1:].strip()))
    yield from finished()
