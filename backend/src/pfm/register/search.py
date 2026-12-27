"""Which rows the user is looking for, as conditions for SQLite.

A search consists of words. A row is found if each of them appears somewhere in it: in a payee, category,
account, comment or reference, or as a date or an amount. Names are few, so they are compared here, by the same
rules as everywhere. Comments are many, so SQLite compares them with a pattern.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.db.models import Account, Category, Payee, PayeeAlias, Security
from pfm.ledger import adjustments_account
from pfm.names import SAME_MARKS, clean, comparable

OPENING_BALANCE, VALUATION, ADJUSTMENT = "Opening balance", "Stated value", "Reconciliation adjustment"
# As the interface calls them.
ACTIONS = {
    "buy": "Buy", "sell": "Sell", "dividend": "Dividend", "reinvest": "Reinvest dividend", "interest": "Interest",
    "fee": "Fee", "shares_in": "Add shares", "shares_out": "Remove shares", "share_transfer": "Transfer shares",
    "split": "Split",
}  # fmt: skip
_ALIKE = [
    {mark, *(chr(other) for other, same in SAME_MARKS.items() if same == mark)} for mark in set(SAME_MARKS.values())
]


@dataclass
class Conditions:
    """Parts of a WHERE clause for the rows of a register."""

    sql: list[str] = field(default_factory=list)
    values: dict[str, str | int] = field(default_factory=dict)

    def value(self, content: str | int) -> str:
        """The place for a value in a statement. The value itself never becomes a part of it."""
        name = f"v{len(self.values)}"
        self.values[name] = content
        return f":{name}"

    def one_of(self, column: str, numbers: Iterable[int]) -> str:
        return f"{column} IN (SELECT value FROM json_each({self.value(json.dumps(sorted(numbers)))}))"  # noqa: S608

    def has_line(self, condition: str) -> str:
        """Any line of the transaction, and not only the one that the row shows."""
        return f"transaction_id IN (SELECT transaction_id FROM postings WHERE {condition})"  # noqa: S608

    def touches(self, ledgers: Iterable[int]) -> str:
        return self.has_line(self.one_of("ledger_account_id", ledgers))


@dataclass(frozen=True)
class Names:
    """What the user calls things. Categories and accounts are found by their ledger account."""

    payees: dict[int, list[str]]
    categories: dict[int, str]
    accounts: dict[int, str]
    securities: dict[int, list[str]] = field(default_factory=dict)  # names and symbols
    adjustments: int = 0  # the ledger account of all reconciliation adjustments

    @classmethod
    def read(cls, session: Session) -> Names:
        payees = {number: [name] for number, name in session.execute(select(Payee.id, Payee.name))}
        for number, alias in session.execute(select(PayeeAlias.payee_id, PayeeAlias.alias)):
            payees[number].append(alias)
        categories = list(session.scalars(select(Category)))
        main = {category.id: category.name for category in categories if category.parent_id is None}
        return cls(
            payees=payees,
            categories={c.ledger_account_id: ": ".join([*filter(None, [main.get(c.parent_id or 0)]), c.name])
                        for c in categories},
            accounts=dict(session.execute(select(Account.ledger_account_id, Account.name)).all()),
            securities={one.id: [one.name, one.symbol or ""] for one in session.scalars(select(Security))},
            adjustments=adjustments_account(session).id,
        )  # fmt: skip


def pattern(word: str) -> str:
    """For GLOB: the word anywhere, in capital or small letters, and with any shape of a quotation mark or dash."""

    def letter(char: str) -> str:
        shapes = {shape for shape in (char, char.lower(), char.upper()) if len(shape) == 1}
        for alike in _ALIKE:
            if shapes & alike:
                shapes |= alike
        if shapes == {char} and char not in "*?[":
            return char
        # In a set, "-" means a range unless it comes first. "]" and "^" are never in one with other letters.
        return f"[{''.join(sorted(shapes, key=lambda shape: (shape != '-', shape)))}]"

    return f"*{''.join(map(letter, word))}*"


def amounts(word: str) -> tuple[int, int] | None:
    """The amounts that begin with what was typed: 54 also finds 54.90, but 54.9 does not find 54.00."""
    typed = re.fullmatch(r"[+-]?(\d{1,3}(?:,\d{3})+|\d{1,13})(?:\.(\d{0,2}))?", word, re.ASCII)
    if typed is None:
        return None
    whole, cents = typed[1].replace(",", ""), typed[2] or ""
    lowest = int(whole + cents.ljust(2, "0"))
    return lowest, lowest + 10 ** (2 - len(cents)) - 1


def day_pattern(word: str) -> str | None:
    """For GLOB, on dates as 05/01/2026: what a date field understands, or a part of a date.

    5/1 is a day in any year, 1/2026 a month, and /2026 a year.
    """

    def typed(form: str) -> re.Match[str] | None:
        return re.fullmatch(form, word, re.ASCII)

    if whole := typed(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{1,4})") or typed(r"(\d{2})(\d{2})(\d{4})"):
        day, month, year = whole.groups()
        year = f"??{year}" if len(year) == 2 else f"{year}*"  # perhaps the user is still typing
    elif beginning := typed(r"(\d{1,2})(?:/|[/-](\d{1,2})/?)"):
        day, month, year = beginning[1], beginning[2], "*"
    elif end := typed(r"(?:(\d{1,2})[/-]|/)(\d{4})"):
        day, month, year = None, end[1], end[2]
    else:
        return None
    return "/".join([*(part.zfill(2) if part else "??" for part in (day, month)), year])


def _means(word: str, names: Names, own_ledger: int | None, conditions: Conditions) -> str:
    wanted, glob = comparable(word), conditions.value(pattern(word))
    payees = [number for number, known in names.payees.items() if any(wanted in comparable(name) for name in known)]
    ledgers = [
        ledger
        for ledger, name in (
            names.categories | {ledger: f"[{name}]" for ledger, name in names.accounts.items()}
        ).items()
        if wanted in comparable(name) and ledger != own_ledger
    ]
    ways = [f"transaction_memo GLOB {glob}", f"reference GLOB {glob}", conditions.has_line(f"memo GLOB {glob}")]
    if payees:
        ways.append(conditions.one_of("payee_id", payees))
    if ledgers:
        ways.append(conditions.touches(ledgers))
    securities = [one for one, known in names.securities.items() if any(wanted in comparable(name) for name in known)]
    if securities:
        concerned = conditions.one_of("security_id", securities)
        ways.append(f"transaction_id IN (SELECT transaction_id FROM security_transactions WHERE {concerned})")  # noqa: S608
    if kinds := [kind for kind, name in ACTIONS.items() if wanted in comparable(name)]:
        ways.append(f"kind IN ({', '.join(map(conditions.value, kinds))})")
    if wanted in comparable(OPENING_BALANCE):
        ways.append("kind = 'opening_balance'")
    if wanted in comparable(VALUATION):
        ways.append("kind = 'valuation'")
    if wanted in comparable(ADJUSTMENT):
        ways.append(conditions.touches([names.adjustments]))
    if days := day_pattern(word):
        ways.append(f"strftime('%d/%m/%Y', txn_date) GLOB {conditions.value(days)}")
    if between := amounts(word):
        lowest, highest = map(conditions.value, between)
        ways.append(conditions.has_line(f"abs(amount_minor) BETWEEN {lowest} AND {highest}"))
        original = f"SELECT id FROM transactions WHERE abs(original_amount_minor) BETWEEN {lowest} AND {highest}"  # noqa: S608
        ways.append(f"transaction_id IN ({original})")
    return f"({' OR '.join(ways)})"


def add_search(search: str, names: Names, own_ledger: int | None, conditions: Conditions) -> None:
    for word in dict.fromkeys(clean(search).split()):
        conditions.sql.append(_means(word, names, own_ledger, conditions))
