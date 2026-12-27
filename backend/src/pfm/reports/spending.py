"""What was earned and spent, by category. Budgets and reports use the same sums, so they always agree.

An entry counts on its date, in the base currency, with the value that it has stored. A refund is a negative expense.
Transfers, purchases of investments and stated values have no category, so they are never here.
"""

import json
from collections.abc import Collection
from datetime import date
from typing import NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from pfm.db.models import CategoryKind
from pfm.reports.lines import OF_ACCOUNTS


class Sum(NamedTuple):
    category_id: int  # exactly this one, without its subcategories
    kind: CategoryKind
    year: int
    month: int
    amount: int  # an expense and an income are both positive
    missing: int  # how many lines have no value, because an exchange rate is missing


def sums_by_month(
    session: Session, date_from: date, date_to: date, *,
    kind: CategoryKind | None = None, accounts: Collection[int] | None = None,
) -> list[Sum]:  # fmt: skip
    """One sum for each category and month in which something happened."""
    conditions = ["p.txn_date BETWEEN :date_from AND :date_to"]
    values: dict[str, str] = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
    if kind is not None:
        conditions.append("c.kind = :kind")
        values["kind"] = kind
    if accounts is not None:
        conditions.append(OF_ACCOUNTS)
        values["accounts"] = json.dumps(sorted(accounts))
    rows = session.execute(
        text(f"""
            SELECT c.id, c.kind, substr(p.txn_date, 1, 7) AS month, coalesce(sum(p.base_amount_minor), 0) AS amount,
                   count(*) - count(p.base_amount_minor) AS missing
            FROM categories c JOIN active_postings p ON p.ledger_account_id = c.ledger_account_id
            WHERE {" AND ".join(conditions)}
            GROUP BY c.id, month"""),  # noqa: S608
        values,
    )
    return [
        Sum(row.id, row.kind, int(row.month[:4]), int(row.month[5:]),
            row.amount if row.kind == "expense" else -row.amount, row.missing)
        for row in rows
    ]  # fmt: skip
