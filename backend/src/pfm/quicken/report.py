"""Comparing the result of an import with what the files say. Every difference is shown, and none is corrected."""

import json
from collections import Counter, defaultdict
from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.fields import to_text
from pfm.money import quantity_text
from pfm.quicken.content import Problematic, Row
from pfm.quicken.plan import DIVIDENDS, Plan, counted
from pfm.quicken.writing import Written

# Quicken shows six decimals of a number of shares, so smaller differences come from rounding.
_SAME_SHARES = 100


class ReviewItem(BaseModel):
    """A record that needs the attention of the user."""

    kind: Literal["problem", "left_out", "one_sided"]
    file: str
    line: int
    account: str | None
    date: date | None
    amount: str | None
    text: str  # what the record says, as far as it helps to find it in Quicken
    reason: str


class AccountCheck(BaseModel):
    quicken_name: str
    account_id: int
    name: str
    currency_code: str
    records: int  # in the files, without the opening balance
    imported: int  # of them, also those from an earlier import
    quicken_balance: str | None  # the cash of an investment account. None if its entries are not in the files
    balance: str
    difference: str | None
    reasons: list[str]  # that can explain a difference


class HoldingCheck(BaseModel):
    account_id: int
    account: str
    security: str
    quicken_quantity: str
    quantity: str
    cost: str
    currency_code: str
    is_same: bool


class YearCheck(BaseModel):
    """Income and expenses with categories, and dividends. Without realized gains, which Quicken's files do not say."""

    year: int
    currency_code: str
    quicken_income: str
    income: str
    quicken_expenses: str
    expenses: str
    is_same: bool


class QuickenCounts(BaseModel):
    records: int
    entries: int  # that were created
    transfers: int  # that were found in both accounts
    one_sided: int
    known: int  # from an earlier import
    left_out: int
    problems: int
    reconciled: int
    cleared: int
    accounts: int
    categories: int
    payees: int
    securities: int
    quotes: int  # how many prices of securities


class QuickenReport(BaseModel):
    files: list[str]
    backup: str  # from before the import
    counts: QuickenCounts
    accounts: list[AccountCheck]
    holdings: list[HoldingCheck]
    years: list[YearCheck]
    notes: list[str]
    review: list[ReviewItem]


def _describe(one: Row | Problematic) -> str:
    """Payee, category and the like, in the order of the file."""
    return ", ".join(value for name, value in one.record.fields if name in "NYPLMQ" and value)[:300]


def review_items(plan: Plan) -> list[ReviewItem]:
    def item(kind: Literal["problem", "left_out", "one_sided"], one: Row | Problematic, reason: str) -> ReviewItem:
        account = one.account if isinstance(one, Problematic) else plan.content.registers[one.account].name
        return ReviewItem(
            kind=kind, file=one.record.file, line=one.record.line, account=account, date=one.day,
            amount=to_text(one.amount) if one.amount else None, text=_describe(one),
            reason=f"{reason[:1].upper()}{reason[1:].removesuffix('.')}.",
        )  # fmt: skip

    found = [item("problem", one, one.reason) for one in plan.problems]
    found += [
        item("left_out", row, row.reason or "") for row in plan.rows if row.state in {"similar", "early", "changed"}
    ]
    for row in plan.one_sided:
        others = [plan.targets[part.account] for part in row.parts if part.account and id(part) not in plan.partners]
        if row.state == "new" and any(one.register.has_records for one in others):
            names = ", ".join(one.register.name for one in others)
            found.append(item("one_sided", row, f"This transfer is missing in the entries of {names}"))
    place = {file: number for number, file in enumerate(dict.fromkeys(one.record.file for one in plan.rows))}
    return sorted(found, key=lambda one: (place.get(one.file, len(place)), one.file, one.line))


def left_out(plan: Plan) -> int:
    return sum(row.state in {"similar", "early", "changed"} for row in plan.rows)


def quicken_balances(plan: Plan) -> dict[str, int]:
    """At the end of the files: what each account begins with, and everything that happened."""
    balances = {name: target.file_opening for name, target in plan.targets.items()}
    for row in plan.rows:
        balances[row.account] += row.amount
    by_name = {target.register.name: name for name, target in plan.targets.items()}
    for problem in plan.content.problems:
        if problem.account and problem.cash:
            balances[by_name[problem.account]] += problem.cash
    return balances


def _accounts(session: Session, plan: Plan) -> list[AccountCheck]:
    balances, checks = quicken_balances(plan), []
    unread = Counter(problem.account for problem in plan.content.problems)
    unclear = Counter(problem.account for problem in plan.content.problems if problem.cash is None)
    one_sided = Counter(part.account for row in plan.one_sided if row.state == "new" for part in row.parts
                        if part.account and id(part) not in plan.partners and not part.is_done)  # fmt: skip
    for name, target in plan.targets.items():
        rows = [row for row in plan.rows if row.account == name]
        own = {number for row in rows for number in row.postings}
        found = session.execute(
            text("""SELECT id, amount_minor, kind FROM active_postings WHERE ledger_account_id = :ledger"""),
            {"ledger": target.ledger},
        ).all()
        balance = sum(one.amount_minor for one in found)
        others = sum(one.id not in own and one.kind != "opening_balance" for one in found) - one_sided[name]
        missing = sum(row.state in {"similar", "early", "problem"} for row in rows) + unread[target.register.name]
        reasons = []
        if missing:
            reasons.append(f"Not imported: {counted(missing, 'record')}")
        if one_sided[name]:
            reasons.append(f"Only in the other account: {counted(one_sided[name], 'transfer')}")
        if others > 0:
            reasons.append(f"Not from these files: {counted(others, 'entry', 'entries')}")
        if target.register.has_records and target.opening != target.file_opening:
            reasons.append("The opening balances differ")
        is_known, difference = target.register.has_records, balance - balances[name]
        if unclear[target.register.name]:
            reasons.append("Quicken's own balance is not certain, because of a record that is not supported")
        checks.append(
            AccountCheck(
                quicken_name=target.register.name, account_id=target.account_id or 0, name=target.name,
                currency_code=target.currency, records=len(rows) + unread[target.register.name],
                imported=sum(row.state in {"new", "merged", "matched", "known", "changed"} for row in rows),
                quicken_balance=to_text(balances[name]) if is_known else None, balance=to_text(balance),
                difference=to_text(difference) if is_known else None,
                reasons=reasons if difference or unclear[target.register.name] else [],
            )
        )  # fmt: skip
    return checks


def _holdings(session: Session, plan: Plan) -> list[HoldingCheck]:
    numbers = {name: one.security_id for name, one in plan.securities.items() if one.security_id}
    histories = ledger.history_of(session, *numbers.values()) if numbers else {}
    checks = []
    for (account, security), quicken in sorted(plan.file_holdings.items()):
        target, own = plan.targets[account], plan.securities[security]
        lots = histories[numbers[security]].open_lots(target.account_id) if security in numbers else []
        quantity = sum(lot.quantity for lot in lots)
        if quantity == 0 and quicken == 0:
            continue
        checks.append(
            HoldingCheck(
                account_id=target.account_id or 0, account=target.name, security=own.source.name,
                quicken_quantity=quantity_text(quicken), quantity=quantity_text(quantity),
                cost=to_text(sum(lot.cost for lot in lots)), currency_code=own.currency,
                is_same=abs(quantity - quicken) <= _SAME_SHARES,
            )
        )  # fmt: skip
    return checks


def _years(session: Session, plan: Plan) -> list[YearCheck]:
    in_files: defaultdict[tuple[int, str, str], int] = defaultdict(int)
    for (year, account, name, is_positive), amount in plan.file_flows.items():
        kind = "income" if name == DIVIDENDS else plan.category_of(name, 1 if is_positive else -1).kind
        in_files[year, plan.targets[account].currency, kind] += amount if kind == "income" else -amount
    postings = [number for row in plan.rows for number in row.postings]
    found = session.execute(
        text("""
            SELECT CAST(strftime('%Y', p.txn_date) AS INTEGER) AS year, p.currency_code, l.ledger_class,
                   sum(p.amount_minor) AS total
            FROM active_postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
            WHERE (l.role = 'category' OR l.system_code = 'dividends') AND p.transaction_id IN (
              SELECT transaction_id FROM postings WHERE id IN (SELECT value FROM json_each(:postings)))
            GROUP BY 1, 2, 3"""),
        {"postings": json.dumps(postings)},
    )
    here = {(one.year, one.currency_code, one.ledger_class): one.total for one in found}
    checks = []
    for year, currency in sorted({place[:2] for place in (*in_files, *here)}):
        income, expenses = -here.get((year, currency, "income"), 0), here.get((year, currency, "expense"), 0)
        quicken = in_files[year, currency, "income"], in_files[year, currency, "expense"]
        checks.append(
            YearCheck(
                year=year, currency_code=currency, quicken_income=to_text(quicken[0]), income=to_text(income),
                quicken_expenses=to_text(quicken[1]), expenses=to_text(expenses),
                is_same=(income, expenses) == quicken,
            )
        )  # fmt: skip
    return checks


def make_report(session: Session, plan: Plan, written: Written, files: list[str], backup: str) -> QuickenReport:
    states = Counter(row.state for row in plan.rows)
    review = review_items(plan)
    return QuickenReport(
        files=files, backup=backup,
        counts=QuickenCounts(
            records=plan.content.records, entries=written.entries, transfers=plan.transfers - len(plan.one_sided),
            one_sided=len(plan.one_sided), known=states["known"] + states["changed"], left_out=left_out(plan),
            problems=len(plan.problems), reconciled=written.reconciled, cleared=written.cleared,
            accounts=written.accounts, categories=written.categories, payees=written.payees,
            securities=written.securities, quotes=written.prices,
        ),
        accounts=_accounts(session, plan), holdings=_holdings(session, plan), years=_years(session, plan),
        notes=[*plan.notes, *written.notes], review=review,
    )  # fmt: skip
