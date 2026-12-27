"""The single lines behind a number of a budget or a report. Added up, they are exactly this number."""

import json
import re
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from pfm.db.models import Account, Category, Currency
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import CalendarDate, Fields, RecordId, to_text
from pfm.preferences import read_preferences

MOST_SHOWN = 1000

# The account of an entry is the one of its first line, where it was entered.
OF_ACCOUNTS = """p.transaction_id IN (
    SELECT own.transaction_id FROM postings own JOIN accounts a ON a.ledger_account_id = own.ledger_account_id
    WHERE own.line_no = 1 AND a.id IN (SELECT value FROM json_each(:accounts)))"""

# What belongs to securities, besides their cash: see docs/INVESTMENT_RULES.md, section 3.
INVESTING = ("realized_gains", "dividends", "tax_withheld", "share_movements")
INTERNAL = {
    "opening_balances": "Opening balance",
    "realized_gains": "Gain or loss of a sale",
    "dividends": "Dividend",
    "tax_withheld": "Tax withheld",
    "valuation_changes": "Growth of a stated value",
    "share_movements": "Shares added or removed",
    "reconciliation_adjustments": "Reconciliation adjustment",
    "currency_exchange": "Exchanged for another currency",
}
# "flows" are income and expenses together, and "everything" is only of use together with `changes_of`.
_KIND = re.compile(rf"expense|income|flows|everything|account|investments|type:[0-9]{{1,18}}|{'|'.join(INTERNAL)}")


def _known(kind: str) -> str:
    if not _KIND.fullmatch(kind):
        raise ValueError("unknown kind")
    return kind


class LinesWanted(Fields):
    """Which lines. All conditions apply together."""

    # A kind of category, an account itself, everything about securities, a type of accounts, or an internal account.
    kind: Annotated[str, AfterValidator(_known)]
    date_from: CalendarDate | None = None
    date_to: CalendarDate
    category_id: RecordId | None = None  # with its subcategories
    without: list[RecordId] = Field(default=[], max_length=1000)  # subcategories that are shown on their own
    categories: list[RecordId] | None = Field(default=None, max_length=1000)  # exactly these
    payee_id: RecordId | None = None
    without_payee: bool = False
    accounts: list[RecordId] | None = Field(default=None, max_length=1000)  # where the entries were made
    # Only what changed these accounts from outside. What comes in is positive then, and what goes out is negative.
    changes_of: list[RecordId] | None = Field(default=None, max_length=1000)
    # Of these, only the entries by which more came into the accounts than left them, or the opposite.
    direction: Literal["in", "out"] | None = None
    currency: str | None = None  # only lines in this currency, with their own amounts


class EntryLine(BaseModel):
    transaction_id: int
    account_id: int | None  # where it was entered
    date: date
    payee: str | None
    comment: str | None
    side: str  # the name of the category, or what else it is
    currency_code: str
    amount: str
    value: str | None  # in the currency of the total


class EntryLines(BaseModel):
    currency: str
    count: int
    total: str
    missing: int  # lines without a value, because an exchange rate is missing. They are not in the total
    lines: list[EntryLine]  # the latest first, and at most a thousand


def _where(session: Session, wanted: LinesWanted) -> tuple[list[str], dict[str, str | int]]:
    conditions = ["p.txn_date <= :date_to"]
    values: dict[str, str | int] = {"date_to": wanted.date_to.isoformat()}
    if wanted.date_from is not None:
        conditions.append("p.txn_date >= :date_from")
        values["date_from"] = wanted.date_from.isoformat()
    kind = wanted.kind
    if kind in {"expense", "income", "flows"}:
        own = ["TRUE"]
        if kind != "flows":
            own.append("c.kind = :kind")
            values["kind"] = kind
        if wanted.category_id is not None:
            find(session, Category, wanted.category_id)
            own.append(":category IN (c.id, c.parent_id)")
            values["category"] = wanted.category_id
        if wanted.without:
            own.append("c.id NOT IN (SELECT value FROM json_each(:without))")
            values["without"] = json.dumps(wanted.without)
        if wanted.categories is not None:
            own.append("c.id IN (SELECT value FROM json_each(:categories))")
            values["categories"] = json.dumps(wanted.categories)
        ledgers = f"SELECT c.ledger_account_id FROM categories c WHERE {' AND '.join(own)}"  # noqa: S608
    elif kind == "everything":
        ledgers = "SELECT id FROM ledger_accounts"
    elif kind == "account":
        ledgers = "SELECT ledger_account_id FROM accounts WHERE id IN (SELECT value FROM json_each(:accounts))"
    elif kind == "investments":
        ledgers = """SELECT holdings_ledger_id FROM accounts WHERE holdings_ledger_id IS NOT NULL
            UNION SELECT ledger_account_id FROM accounts WHERE holdings_ledger_id IS NOT NULL
            UNION SELECT id FROM ledger_accounts WHERE system_code IN (SELECT value FROM json_each(:investing))"""
        values["investing"] = json.dumps(INVESTING)
    elif kind.startswith("type:"):
        ledgers = "SELECT ledger_account_id FROM accounts WHERE account_type_id = :type"
        values["type"] = int(kind.removeprefix("type:"))
    else:
        ledgers = "SELECT id FROM ledger_accounts WHERE system_code = :code"
        values["code"] = kind
    conditions.append(f"p.ledger_account_id IN ({ledgers})")
    if wanted.payee_id is not None:
        conditions.append("p.payee_id = :payee")
        values["payee"] = wanted.payee_id
    elif wanted.without_payee:
        conditions.append("p.payee_id IS NULL")
    for number in {*(wanted.accounts or []), *(wanted.changes_of or [])}:
        find(session, Account, number)
    if wanted.accounts is not None:
        values["accounts"] = json.dumps(wanted.accounts)
        if kind != "account":
            conditions.append(OF_ACCOUNTS)
    if wanted.changes_of is not None:
        values["changed"] = json.dumps(wanted.changes_of)
        inside = """(SELECT ledger_account_id FROM accounts WHERE id IN (SELECT value FROM json_each(:changed))
            UNION SELECT holdings_ledger_id FROM accounts
            WHERE holdings_ledger_id IS NOT NULL AND id IN (SELECT value FROM json_each(:changed)))"""
        conditions.append(f"p.ledger_account_id NOT IN {inside}")
        conditions.append(
            f"p.transaction_id IN (SELECT transaction_id FROM postings WHERE ledger_account_id IN {inside})"  # noqa: S608
        )
        if wanted.direction is not None:
            # An entry adds up to zero, so what changed inside is the opposite of all its other lines.
            value = "base_amount_minor" if wanted.currency is None else "amount_minor"
            same = "" if wanted.currency is None else "AND o.currency_code = :currency"
            conditions.append(f"""(SELECT coalesce(sum(o.{value}), 0) FROM postings o
                WHERE o.transaction_id = p.transaction_id {same} AND o.ledger_account_id NOT IN {inside})
                {"<" if wanted.direction == "in" else ">"} 0""")  # noqa: S608
    if wanted.currency is not None:
        if session.get(Currency, wanted.currency) is None:
            raise Problem("currency_unavailable", "Choose another currency.", field="currency")
        conditions.append("p.currency_code = :currency")
        values["currency"] = wanted.currency
    return conditions, values


# The only other line of an entry, or 0 if there are several. An exchange between currencies has internal ones.
_OPPOSITE = """(SELECT CASE count(*) WHEN 1 THEN min(o.ledger_account_id) ELSE 0 END FROM postings o
    JOIN ledger_accounts l ON l.id = o.ledger_account_id AND coalesce(l.system_code, '') <> 'currency_exchange'
    WHERE o.transaction_id = p.transaction_id AND o.id <> p.id)"""
_NAME = """(SELECT coalesce(
      (SELECT iif(main.id IS NULL, c.name, main.name || ': ' || c.name) FROM categories c
         LEFT JOIN categories main ON main.id = c.parent_id WHERE c.ledger_account_id = named.id),
      (SELECT a.name FROM accounts a WHERE a.ledger_account_id = named.id),
      (SELECT a.name || ': securities' FROM accounts a WHERE a.holdings_ledger_id = named.id),
      named.system_code)
    FROM ledger_accounts named WHERE named.id = {ledger})"""


def read_lines(session: Session, wanted: LinesWanted) -> EntryLines:
    conditions, values = _where(session, wanted)
    found = f"FROM active_postings p WHERE {' AND '.join(conditions)}"
    value = "p.base_amount_minor" if wanted.currency is None else "p.amount_minor"
    sign = -1 if wanted.kind in {"income", "flows"} or wanted.changes_of is not None else 1
    [whole] = session.execute(
        text(f"""SELECT count(*) AS number, count(*) - count({value}) AS missing,
                        coalesce(sum({value}), 0) AS total {found}"""),
        values,
    )
    ledger = _OPPOSITE if wanted.kind == "account" else "p.ledger_account_id"
    rows = session.execute(
        text(f"""
            SELECT p.transaction_id, p.txn_date, p.currency_code, p.amount_minor, {value} AS value,
                   coalesce(p.memo, p.transaction_memo) AS comment, {_NAME.format(ledger=ledger)} AS side,
                   (SELECT name FROM payees WHERE id = p.payee_id) AS payee,
                   (SELECT a.id FROM postings own JOIN accounts a
                      ON own.ledger_account_id IN (a.ledger_account_id, a.holdings_ledger_id)
                    WHERE own.transaction_id = p.transaction_id ORDER BY own.line_no LIMIT 1) AS account_id
            {found} ORDER BY p.txn_date DESC, p.day_seq DESC, p.transaction_id DESC, p.line_no LIMIT :most"""),  # noqa: S608
        values | {"most": MOST_SHOWN},
    )
    return EntryLines(
        currency=wanted.currency or read_preferences(session).base_currency, count=whole.number,
        total=to_text(sign * whole.total), missing=whole.missing,
        lines=[
            EntryLine(
                transaction_id=row.transaction_id, account_id=row.account_id, date=date.fromisoformat(row.txn_date),
                payee=row.payee, comment=row.comment, side=INTERNAL.get(row.side or "", row.side or "Split"),
                currency_code=row.currency_code, amount=to_text(sign * row.amount_minor),
                value=None if row.value is None else to_text(sign * row.value),
            )
            for row in rows
        ],
    )  # fmt: skip
