"""Entering what a plan says, through the same engine and the same rules as everything that the user types.

The caller has one database transaction for all of it. A record that a rule refuses is not entered, and is listed with
the reason. Every other problem stops the import, and then nothing of it is saved.
"""

import json
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from pfm import accounts, categories, ledger, payees
from pfm.db.models import (
    Account,
    Category,
    ImportBatch,
    ImportRow,
    Reconciliation,
    SecurityPrice,
    Transaction,
)
from pfm.errors import Problem
from pfm.fields import LATEST, to_text
from pfm.investments import securities, trades
from pfm.money import price_text, quantity_text
from pfm.names import LONGEST, comparable, quoted
from pfm.quicken.content import Part, Problematic, Row, Trade
from pfm.quicken.plan import DEBTS, CategoryTarget, Plan, Target, fingerprint, uses
from pfm.reconciliation import statements

_AT_ONCE = 500  # entries, before the session forgets them. With many thousand of them, it becomes slow
_STATES = {
    "new": "created", "merged": "matched", "matched": "matched", "similar": "ignored", "early": "ignored",
    "problem": "error",
}  # fmt: skip


@dataclass
class Written:
    """How many records were created. The rows of the plan know their entries."""

    entries: int = 0
    accounts: int = 0
    categories: int = 0
    payees: int = 0
    securities: int = 0
    prices: int = 0
    reconciled: int = 0
    cleared: int = 0
    notes: list[str] = field(default_factory=list)


def _short(value: str | None, longest: int) -> str | None:
    return value[:longest].strip() or None if value else None


def _joined(*texts: str | None) -> str | None:
    return " - ".join(dict.fromkeys(filter(None, texts))) or None


class _Writer:
    def __init__(self, session: Session, plan: Plan) -> None:
        self.session, self.plan, self.done = session, plan, Written()
        self.payees: dict[str, int] = {}
        self.ledgers: dict[int, int] = {}  # of the categories
        self.adjustments = ledger.adjustments_account(session).id
        self.openings = ledger.opening_balances_account(session).id
        self.is_first = session.scalar(select(ImportBatch.id).where(ImportBatch.purpose == "migration")) is None

    def write(self) -> Written:
        entered = [row for row in self.plan.rows if row.state == "new"]
        self._accounts()
        self._categories(entered)
        self._securities(entered)
        self._prices()
        count = self.session.scalar(text("SELECT count(*) FROM payees")) or 0
        for place, row in enumerate(sorted(entered, key=lambda one: one.is_valuation), start=1):
            self._enter(row)
            if place % _AT_ONCE == 0:
                self.session.flush()
                self.session.expunge_all()
        self.done.payees = (self.session.scalar(text("SELECT count(*) FROM payees")) or 0) - count
        self._states()
        return self.done

    # --- The lists ------------------------------------------------------------------------------------------------

    def _debts(self) -> int:
        known = {one.name: one.id for one in accounts.list_account_types(self.session)}
        fields = accounts.TypeFields(name=DEBTS, ledger_class="liability", behavior="standard", is_active=True)
        return known.get(DEBTS) or accounts.create_account_type(self.session, fields)

    def _accounts(self) -> None:
        for target in self.plan.targets.values():
            if target.account_id is None:
                fields: dict[str, Any] = {
                    "name": target.name, "account_type_id": target.type_id or self._debts(),
                    "account_subtype_id": None, "currency_code": target.currency, "opening_date": target.opens_on,
                    "opening_balance": to_text(target.opening), "opening_rate": None, "institution": None,
                    "reference": None, "comments": _short(target.register.description, 5000), "is_favorite": False,
                    "is_archived": False, "linked_account_id": None, "cost_method": None,
                }  # fmt: skip
                target.account_id = accounts.create_account(self.session, accounts.AccountFields(**fields))
                self.done.accounts += 1
            elif target.sets_opening:
                now = next(one for one in accounts.list_accounts(self.session) if one.id == target.account_id)
                wanted: dict[str, Any] = {name: getattr(now, name) for name in accounts.AccountChange.model_fields}
                wanted |= {"opening_rate": None, "opening_date": target.opens_on}
                wanted["opening_balance"] = to_text(target.opening)
                accounts.change_account(self.session, target.account_id, accounts.AccountChange(**wanted))
            account = self.session.get_one(Account, target.account_id)
            target.ledger, target.holdings = account.ledger_account_id, account.holdings_ledger_id

    def _categories(self, entered: list[Row]) -> None:
        """All of them the first time. Later only what is needed, because the user may have renamed the others."""
        used = {id(self.plan.category_of(name, amount)) for row in entered for name, amount in uses(row)}
        mains: dict[tuple[str, str], int] = {}

        def create(target: CategoryTarget, name: str, parent: int | None) -> int:
            self.done.categories += 1
            fields = categories.CategoryFields(name=name, kind=target.kind, parent_id=parent, is_active=True)
            return categories.create_category(self.session, fields)

        def known(target: CategoryTarget, name: str, parent: int | None) -> int | None:
            own = Category.kind == target.kind, Category.parent_id.is_not_distinct_from(parent)
            found = self.session.execute(select(Category.name, Category.id).where(*own))
            return next((number for other, number in found if comparable(other) == comparable(name)), None)

        for target in self.plan.categories.values():
            if target.category_id is None and (id(target) in used or (self.is_first and target.is_listed)):
                place = target.kind, comparable(target.main)
                main = mains.get(place) or known(target, target.main, None) or create(target, target.main, None)
                mains[place] = main
                target.category_id = main
                if target.sub is not None:
                    target.category_id = known(target, target.sub, main) or create(target, target.sub, main)
        self.ledgers = dict(self.session.execute(select(Category.id, Category.ledger_account_id)).all())

    def _securities(self, entered: list[Row]) -> None:
        used = {row.trade.security for row in entered if row.trade}
        symbols = {comparable(one.symbol) for one in securities.list_securities(self.session) if one.symbol}
        for name, target in self.plan.securities.items():
            if target.security_id is not None or not (name in used or self.is_first):
                continue
            source = target.source
            symbol = _short(source.symbol, LONGEST)
            if symbol and comparable(symbol) in symbols:
                self.done.notes.append(f"{quoted(source.name)} has no symbol, because another security has the same.")
                symbol = None
            symbols.add(comparable(symbol or ""))
            fields: dict[str, Any] = {
                "name": source.name[:LONGEST].strip(), "symbol": symbol, "exchange": None,
                "currency_code": target.currency, "security_type": source.type,
                "is_in_hundredths": target.is_in_hundredths, "whole_shares_only": False, "notes": source.notes,
                "is_active": True,
            }  # fmt: skip
            target.security_id = securities.create_security(self.session, securities.SecurityFields(**fields))
            self.done.securities += 1

    def _prices(self) -> None:
        """A price that is there already stays, because the user may have typed it."""
        found = self.session.execute(select(SecurityPrice.security_id, SecurityPrice.price_date))
        known = {(number, day) for number, day in found}
        rows = [
            {"security_id": number, "price_date": day, "price_e8": price, "source": "import"}
            for (name, day), price in self.plan.content.prices.items()
            if (number := self.plan.securities[name].security_id) and (number, day) not in known
        ]
        if rows:
            self.session.execute(insert(SecurityPrice), rows)
        self.done.prices = len(rows)

    # --- Entries --------------------------------------------------------------------------------------------------

    def _enter(self, row: Row) -> None:
        open_parts = [part for part in row.parts if not part.is_done]
        try:
            with self.session.begin_nested():
                if row.is_valuation:
                    self._value(row)
                elif open_parts:
                    self._entry(row, open_parts)
                if row.trade is not None:
                    self._trade(row, row.trade)
        except Problem as problem:
            self._refuse(row, open_parts, " ".join(filter(None, [problem.title, problem.advice])))

    def _refuse(self, row: Row, parts: list[Part], reason: str) -> None:
        others = [leg.row for part in parts for leg in self.plan.partners.get(id(part), ())]
        for one in (row, *others, *self.plan.share_transfers.get(id(row), ())):
            one.state, one.reason, one.postings = "problem", reason, []
            name = self.plan.targets[one.account].register.name
            self.plan.problems.append(Problematic(one.record, name, reason, one.day, one.amount))

    def _payee(self, name: str | None) -> int | None:
        if name is None:
            return None
        own = name[:LONGEST].strip()
        place = comparable(own)
        if place not in self.payees:
            self.payees[place] = payees.payee_named(self.session, own)
        return self.payees[place]

    def _side(self, own: Target, part: Part) -> ledger.Side:
        given = -part.amount
        currency, amount = own.currency, given
        if part.account is not None:
            other = self.plan.targets[part.account]
            number = self.openings if part.is_before_opening else other.ledger
            if other.currency != own.currency and not part.is_before_opening:
                currency, amount = other.currency, part.other_amount or 0
        elif part.is_adjustment:
            number = self.adjustments
        else:
            category = self.plan.category_of(part.category, part.amount)
            number = self.ledgers[category.category_id or 0]
        return ledger.Side(ledger.Line(number, currency, amount, memo=_short(part.memo, 1000)), given)

    def _entry(self, row: Row, parts: list[Part]) -> None:
        own = self.plan.targets[row.account]
        first = ledger.Line(own.ledger, own.currency, sum(part.amount for part in parts))
        lines, rates = ledger.valued(
            self.session, row.day, first, [self._side(own, part) for part in parts],
            typed_rate=None, typed_for=own.currency, earlier=None,
        )  # fmt: skip
        too_long = row.payee if row.payee and len(row.payee) > LONGEST else None
        entry = ledger.Entry(
            kind="ordinary", date=row.day, lines=lines, payee_id=self._payee(row.payee),
            reference=_short(row.number, 100), memo=_short(_joined(row.memo, too_long), 1000), rates=rates,
        )  # fmt: skip
        postings = [one.id for one in ledger.post(self.session, entry, str(uuid.uuid4())).postings]
        self.done.entries += 1
        row.postings.append(postings[0])
        for part, posting in zip(parts, postings[1:], strict=False):  # an exchange has more lines at the end
            for leg in self.plan.partners.get(id(part), ()):
                leg.row.postings.append(posting)

    def _value(self, row: Row) -> None:
        """What an asset was worth at the end of this day, as its register in Quicken says it. Also after an earlier
        import, whose records count too."""
        own = self.plan.targets[row.account]
        value = own.opening + sum(
            one.amount for one in own.register.rows if one.day <= row.day and one.state not in {"problem", "early"}
        )
        fields = accounts.NewValuation(
            date=row.day, value=to_text(value), comment=_short(_joined(row.payee, row.parts[0].memo, row.memo), 1000),
            request_id=uuid.uuid4(),
        )  # fmt: skip
        number = accounts.create_valuation(self.session, own.account_id or 0, fields)
        row.postings.append(self.session.get_one(Transaction, number).postings[0].id)
        self.done.entries += 1

    def _trade(self, row: Row, trade: Trade) -> None:
        own = self.plan.targets[row.account]
        arriving = self.plan.share_transfers.get(id(row))
        kind = "share_transfer" if arriving else trade.kind
        security = self.plan.securities[trade.security].security_id
        category = None
        if trade.kind in {"interest", "fee"}:
            category = self.plan.category_of(trade.category, trade.cash).category_id
        amount = None if trade.amount is None or trade.kind in {"shares_out", "split"} else to_text(trade.amount)
        fields: dict[str, Any] = {
            "kind": kind, "account_id": None if kind == "split" else own.account_id, "date": row.day,
            "security_id": security, "to_account_id": None,
            "quantity": None if trade.quantity is None else quantity_text(trade.quantity),
            "price": None if trade.price is None else price_text(trade.price), "amount": amount,
            "commission": to_text(trade.commission), "total": None, "calculated": None, "fee_account_id": None,
            "fee_amount": None, "tax_withheld": "0.00", "cost_method": None, "lots": [], "chooses_again": False,
            "acquired_on": None, "split_new": trade.split.numerator if trade.split else None,
            "split_old": trade.split.denominator if trade.split else None, "cash_account_id": own.account_id,
            "cash_amount": None, "category_id": category, "reference": _short(row.number, 100),
            "comment": _short(_joined(row.payee, row.memo, trade.note), 1000), "rate": None,
            "request_id": uuid.uuid4(), "confirmed": None,
        }  # fmt: skip
        if arriving:
            fields["to_account_id"] = self.plan.targets[arriving[0].account].account_id
        number = trades.create_trade(self.session, trades.NewTrade(**fields))
        self.done.entries += 1
        found = {one.ledger_account_id: one.id for one in self.session.get_one(Transaction, number).postings}
        for one in (row, *(arriving or ())):
            target = self.plan.targets[one.account]
            posting = found.get(target.ledger) or found.get(target.holdings or 0)
            one.postings.extend([posting] if posting else [])

    # --- What Quicken has compared with the bank ------------------------------------------------------------------

    def _states(self) -> None:
        marked: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
        for row in self.plan.rows:
            if row.state in {"new", "merged", "matched"} and row.status != "none":
                marked[row.account, row.status].extend(row.postings)
        for name, target in self.plan.targets.items():
            reconciled, cleared = marked[name, "reconciled"], marked[name, "cleared"]
            if not reconciled and not cleared:
                continue
            if target.behavior == "valued":
                self.done.notes.append(f"{quoted(target.name)} is valued by hand, so it has no reconciled entries.")
                continue
            if reconciled and self._can_be_reconciled(target):
                self.done.reconciled += self._reconcile(target, reconciled)
            elif reconciled:
                self.done.notes.append(f"{quoted(target.name)} already has statements. Its reconciled entries of "
                                       "Quicken are only marked as cleared.")  # fmt: skip
                cleared = [*cleared, *reconciled]
            if cleared:
                ledger.tick(self.session, target.ledger, LATEST, is_cleared=True, postings=cleared)
                self.done.cleared += len(cleared)

    def _can_be_reconciled(self, target: Target) -> bool:
        """The first statement can only contain what Quicken says."""
        has_statements = select(Reconciliation.id).where(Reconciliation.account_id == target.account_id)
        ticked = text("SELECT 1 FROM active_postings WHERE ledger_account_id = :ledger AND clear_status = 'cleared'")
        return (
            self.session.scalar(has_statements.limit(1)) is None
            and self.session.scalar(ticked, {"ledger": target.ledger}) is None
        )

    def _reconcile(self, target: Target, postings: list[int]) -> int:
        """One statement contains everything that Quicken calls reconciled. Shares without cash are on no statement."""
        count, total, last = self.session.execute(
            text("""SELECT count(*), sum(amount_minor), max(txn_date) FROM active_postings
                    WHERE id IN (SELECT value FROM json_each(:postings)) AND ledger_account_id = :ledger"""),
            {"postings": json.dumps(postings), "ledger": target.ledger},
        ).one()
        if not count:
            return 0
        ledger.tick(self.session, target.ledger, LATEST, is_cleared=True, postings=postings)
        fields = statements.StatementFields(
            statement_start=target.opens_on, statement_end=date.fromisoformat(last),
            opening_balance=to_text(target.opening), closing_balance=to_text(target.opening + total),
        )  # fmt: skip
        number = statements.begin_statement(self.session, target.account_id or 0, fields)
        statements.complete_statement(self.session, number, statements.Completion(difference="0.00", note=None))
        return int(count)


def write(session: Session, plan: Plan) -> Written:
    return _Writer(session, plan).write()


def keep_records(session: Session, plan: Plan, batch: ImportBatch) -> None:
    """Every record of the files as it was, and the entry that belongs to it. Those from an earlier import are there."""
    rows: list[dict[str, Any]] = []

    def keep(one: Row | Problematic, status: str, **other: Any) -> None:
        raw = {"file": one.record.file, "line": one.record.line, "fields": one.record.lines}
        empty = {
            "reference": None, "description": None, "fingerprint": None, "posting_id": None, "currency_code": None,
        }  # fmt: skip
        rows.append(empty | {
            "batch_id": batch.id, "row_no": len(rows) + 1, "raw_json": json.dumps(raw, ensure_ascii=False),
            "txn_date": one.day, "amount_minor": one.amount, "error_text": one.reason, "status": status,
        } | other)  # fmt: skip

    for row in plan.rows:
        if row.state in {"known", "changed"}:
            continue
        target = plan.targets[row.account]
        keep(
            row, _STATES[row.state], currency_code=target.currency, reference=row.number, description=row.payee,
            fingerprint=fingerprint(row, target.account_id or 0), posting_id=row.postings[0] if row.postings else None,
        )  # fmt: skip
    for problem in plan.content.problems:
        keep(problem, "error")
    if rows:
        session.execute(insert(ImportRow), rows)
