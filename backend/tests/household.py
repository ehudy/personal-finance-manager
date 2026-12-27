"""A fictional household for the tests."""

import base64
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest

from pfm import accounts, categories, currencies, ledger, payees
from pfm.budgets import budgets
from pfm.db.checks import integrity_problems
from pfm.db.connection import Database, connect_file
from pfm.db.models import Transaction
from pfm.errors import Problem
from pfm.investments import details, performance, portfolio, prices, securities, trades
from pfm.ledger import accounting_problems
from pfm.reconciliation import imports, statements
from pfm.recurring import schedules
from pfm.register import entries, rows

Lines = list[dict[str, Any]]


def to_category(category_id: int | None, amount: str, comment: str | None = None) -> dict[str, Any]:
    return {
        "category_id": category_id, "account_id": None, "is_adjustment": False, "amount": amount, "other_amount": None,
        "comment": comment,
    }  # fmt: skip


def to_account(
    account_id: int | None, amount: str, comment: str | None = None, *, other_amount: str | None = None
) -> dict[str, Any]:
    """In another currency, both amounts have the same direction: out of this account, and into the other one."""
    return {
        "category_id": None, "account_id": account_id, "is_adjustment": False, "amount": amount,
        "other_amount": other_amount,
        "comment": comment,
    }  # fmt: skip


@dataclass
class Household:
    """Short ways to do what the user does. Every call is saved separately, as in the application."""

    database: Database

    def type_id(self, name: str) -> int:
        with self.database.read() as session:
            return next(type_.id for type_ in accounts.list_account_types(session) if type_.name == name)

    def account_fields(self, name: str = "Bank A", type_name: str = "Bank accounts", **other: Any) -> dict[str, Any]:
        return {
            "name": name, "account_type_id": self.type_id(type_name), "account_subtype_id": None,
            "currency_code": "ILS", "opening_date": "2026-01-01", "opening_balance": "0.00",
            "opening_rate": None,
            "institution": None, "reference": None, "comments": None, "is_favorite": False, "is_archived": False,
            "linked_account_id": None, "cost_method": None,
        } | other  # fmt: skip

    def open_account(self, name: str = "Bank A", type_name: str = "Bank accounts", **other: Any) -> int:
        fields = accounts.AccountFields(**self.account_fields(name, type_name, **other))
        with self.database.write() as session:
            return accounts.create_account(session, fields)

    def account(self, account_id: int) -> accounts.AccountDetails:
        with self.database.read() as session:
            return next(account for account in accounts.list_accounts(session) if account.id == account_id)

    def change_account(self, account_id: int, **changes: Any) -> None:
        shown = {"id", "balance", "projected_balance", "projected_date", "base_balance", "base_rate"}
        shown |= {"opening_rate", "has_entries", "securities_value", "value", "is_at_cost", "has_old_price"}
        shown |= {"valued_on", "value_state"}
        current = self.account(account_id).model_dump(exclude=shown) | {"opening_rate": None}
        with self.database.write() as session:
            accounts.change_account(session, account_id, accounts.AccountChange(**current | changes))

    def state_value(self, account_id: int, value: str, day: str, comment: str | None = None, **other: Any) -> int:
        """What an account was worth at the end of a day."""
        request = {"request_id": str(uuid.uuid4())} | other
        fields = accounts.NewValuation(date=day, value=value, comment=comment, **request)
        with self.database.write() as session:
            return accounts.create_valuation(session, account_id, fields)

    def change_value(self, transaction_id: int, value: str, day: str, comment: str | None = None) -> None:
        version = self.version_of(transaction_id)
        fields = accounts.ValuationChange(date=day, value=value, comment=comment, version=version)
        with self.database.write() as session:
            accounts.change_valuation(session, transaction_id, fields)

    def valuations(self, account_id: int) -> accounts.Valuations:
        with self.database.read() as session:
            return accounts.list_valuations(session, account_id)

    def begin_statement(self, account_id: int, opening: str, closing: str, end: str, start: str = "2026-01-01") -> int:
        fields = statements.StatementFields(
            statement_start=start, statement_end=end, opening_balance=opening, closing_balance=closing
        )
        with self.database.write() as session:
            return statements.begin_statement(session, account_id, fields)

    def statement(self, number: int) -> statements.Statement:
        with self.database.read() as session:
            return statements.read_statement(session, number)

    def statements(self, account_id: int) -> statements.AccountStatements:
        with self.database.read() as session:
            return statements.list_statements(session, account_id)

    def tick(self, number: int, *transactions: int, is_cleared: bool = True) -> None:
        """Without any transaction, everything that can be on the statement."""
        account = self.statement(number).account_id
        rows = [row.id for row in self.register(account).rows if row.transaction_id in transactions]
        ticks = statements.Ticks(is_cleared=is_cleared, posting_ids=rows if transactions else None)
        with self.database.write() as session:
            statements.tick_entries(session, number, ticks)

    def complete(
        self, number: int, difference: str = "0.00", note: str | None = None, adjustment: str | None = None
    ) -> None:
        with self.database.write() as session:
            seen = statements.Completion(difference=difference, note=note, adjustment=adjustment)
            statements.complete_statement(session, number, seen)

    def reconcile(self, account_id: int, opening: str, closing: str, end: str, *transactions: int) -> int:
        """A complete statement with these transactions."""
        number = self.begin_statement(account_id, opening, closing, end)
        self.tick(number, *transactions)
        self.complete(number)
        return number

    def confirm_review(self, number: int, difference: str = "0.00", note: str | None = None) -> None:
        with self.database.write() as session:
            seen = statements.Completion(difference=difference, note=note)
            statements.confirm_review(session, number, seen)

    def reopen(self, number: int) -> None:
        with self.database.write() as session:
            statements.reopen_statement(session, number)

    def preview_file(self, account_id: int, content: bytes, mapping: Any = None, **other: Any) -> imports.FilePreview:
        file = {"account_id": account_id, "file_name": "fictional.csv", "content": base64.b64encode(content).decode()}
        fields = imports.PreviewFields(**file | {"mapping": mapping, "sheet": None, "encoding": None} | other)
        with self.database.read() as session:
            return imports.preview_file(session, fields)

    def import_file(self, account_id: int, content: bytes, template: str | None = None, **changes: Any) -> int:
        """With what is proposed for the columns, and these changes."""
        mapping = self.preview_file(account_id, content).mapping.model_dump() | changes
        file = {"account_id": account_id, "file_name": "fictional.csv", "content": base64.b64encode(content).decode()}
        with self.database.write() as session:
            return imports.import_file(session, imports.ImportFields(**file, mapping=mapping, template_name=template))

    def imported(self, number: int) -> imports.ImportDetails:
        with self.database.read() as session:
            return imports.read_import(session, number)

    def match(self, number: int, pairs: dict[int, int]) -> None:
        """Rows of the file by their numbers, and the postings that belong to them."""
        rows = {row.number: row.id for row in self.imported(number).rows}
        matches = [{"row_id": rows[row], "posting_id": posting} for row, posting in pairs.items()]
        with self.database.write() as session:
            imports.match_rows(session, number, imports.Matches(matches=matches))

    def accept_certain(self, number: int) -> int:
        """All suggestions that have no other possibility, as with the button."""
        rows = [row for row in self.imported(number).rows if row.is_certain and row.suggestion]
        if rows:
            self.match(number, {row.number: row.suggestion.posting_id for row in rows if row.suggestion})
        return len(rows)

    def create_missing(self, number: int, *rows: int, knows_payee: bool = False, **entry: Any) -> list[int]:
        """New entries for rows of the file, or for all that are new. They need a category, as everywhere."""
        details = self.imported(number)
        wanted = [row for row in details.rows if row.number in rows or (not rows and row.state == "new")]
        with self.database.read() as session:
            known = [one.id for one in categories.list_categories(session)] or [0]
        chosen = entry.pop("category_id", None) or (known[0] or self.add_category("Other"))
        missing = [
            {
                "row_id": row.id, "knows_payee": knows_payee,
                "entry": self.entry_fields(
                    details.account_id, row.amount or "", [to_category(row.category_id or chosen, row.amount or "")],
                    str(row.date), **{"request_id": str(uuid.uuid4()), "payee_id": row.payee_id} | entry,
                ),
            }
            for row in wanted
        ]  # fmt: skip
        with self.database.write() as session:
            imports.create_missing(session, number, imports.MissingEntries(entries=missing))
        done = {row.number: row for row in self.imported(number).rows}
        return [entry.transaction_id for row in wanted if (entry := done[row.number].entry)]

    def undo_import(self, number: int) -> None:
        with self.database.write() as session:
            imports.undo_import(session, number)

    def delete_account(self, account_id: int) -> None:
        with self.database.write() as session:
            accounts.delete_account(session, account_id, self.account(account_id).version)

    def add_category(self, name: str, kind: str = "expense", parent_id: int | None = None) -> int:
        fields = categories.CategoryFields(name=name, kind=kind, parent_id=parent_id, is_active=True)
        with self.database.write() as session:
            return categories.create_category(session, fields)

    def category(self, category_id: int) -> categories.CategoryDetails:
        with self.database.read() as session:
            return next(category for category in categories.list_categories(session) if category.id == category_id)

    def change_category(self, category_id: int, **changes: Any) -> None:
        current = self.category(category_id).model_dump(exclude={"id"})
        with self.database.write() as session:
            categories.change_category(session, category_id, categories.CategoryChange(**current | changes))

    def plan(self, category_id: int | None, amount: str, year: int, *, carry_forward: bool = False) -> int:
        """A budget of this amount for each month."""
        fields = budgets.BudgetLineFields(
            category_id=category_id, unit="month", carry_forward=carry_forward, amounts=[amount] * 12
        )
        with self.database.write() as session:
            return budgets.create_line(session, year, fields)

    def delete_category(self, category_id: int) -> None:
        with self.database.write() as session:
            categories.delete_category(session, category_id, self.category(category_id).version)

    def add_payee(self, name: str, *, is_active: bool = True) -> int:
        with self.database.write() as session:
            return payees.create_payee(session, payees.PayeeFields(name=name, is_active=is_active))

    def payee(self, payee_id: int) -> payees.PayeeDetails:
        with self.database.read() as session:
            return next(payee for payee in payees.list_payees(session) if payee.id == payee_id)

    def change_payee(self, payee_id: int, **changes: Any) -> None:
        current = self.payee(payee_id).model_dump(exclude={"id", "aliases", "last_used"})
        with self.database.write() as session:
            payees.change_payee(session, payee_id, payees.PayeeChange(**current | changes))

    def merge_payees(self, payee_id: int, into_id: int) -> int:
        versions = {"version": self.payee(payee_id).version, "into_version": self.payee(into_id).version}
        with self.database.write() as session:
            return payees.merge_payees(session, payee_id, payees.MergeFields(into_id=into_id, **versions))

    def entry_fields(self, account_id: int, amount: str, lines: Lines, day: str = "2026-02-01", **other: Any) -> Any:
        return {
            "account_id": account_id, "date": day, "reference": None, "payee_id": None, "payee_name": None,
            "comment": None, "amount": amount, "original_currency": None, "original_amount": None, "rate": None,
            "lines": lines,
        } | other  # fmt: skip

    def enter(self, account_id: int, amount: str, lines: Lines, day: str = "2026-02-01", **other: Any) -> int:
        """Type an entry into the register of an account. What goes out is negative."""
        request = {"request_id": str(uuid.uuid4())} | other
        fields = entries.NewEntry(**self.entry_fields(account_id, amount, lines, day, **request))
        with self.database.write() as session:
            return entries.create_entry(session, fields)

    def repeat(self, account_id: int, amount: str, lines: Lines, first: date, today: date, **other: Any) -> int:
        """A recurring transaction: monthly, automatic and always the same, unless something else is said."""
        plan = {
            "unit": "month", "interval": 1, "end_date": None, "times": None, "is_variable": False,
            "is_automatic": True, "remind_days": 3, "entered_until": None,
        }  # fmt: skip
        fields = self.entry_fields(account_id, amount, lines, first.isoformat(), **plan | other)
        with self.database.write() as session:
            return schedules.create_schedule(session, schedules.NewSchedule(**fields), today)

    def pay(
        self, account_id: int, category_id: int, amount: str, day: str = "2026-02-01",
        *, in_recycle_bin: bool = False, **other: Any,
    ) -> int:  # fmt: skip
        """An expense with one category."""
        going_out = amount.removeprefix("-") if amount.startswith("-") else f"-{amount}"
        number = self.enter(account_id, going_out, [to_category(category_id, going_out)], day, **other)
        if in_recycle_bin:
            self.delete_entry(number)
        return number

    def version_of(self, transaction_id: int) -> int:
        with self.database.read() as session:
            return session.get_one(Transaction, transaction_id).version

    def change_entry(self, transaction_id: int, *entry: Any, **other: Any) -> None:
        fields = self.entry_fields(*entry, **{"version": self.version_of(transaction_id), "draft_id": None} | other)
        with self.database.write() as session:
            entries.change_entry(session, transaction_id, entries.EntryChange(**fields))

    def move_entry(self, transaction_id: int, account_id: int, step: int) -> bool:
        with self.database.write() as session:
            return entries.move_entry(session, transaction_id, entries.Move(account_id=account_id, step=step))

    def delete_entry(self, transaction_id: int, confirmed: str | None = None) -> None:
        with self.database.write() as session:
            entries.delete_entry(session, transaction_id, self.version_of(transaction_id), confirmed)

    def restore_entry(self, transaction_id: int, confirmed: str | None = None) -> None:
        with self.database.write() as session:
            entries.restore_entry(session, transaction_id, self.version_of(transaction_id), confirmed)

    def erase_entry(self, transaction_id: int) -> None:
        with self.database.write() as session:
            entries.erase_entry(session, transaction_id, self.version_of(transaction_id))

    def register(self, account: int, **view: Any) -> rows.Rows:
        with self.database.read() as session:
            return rows.read_rows(session, rows.register_of(session, account), rows.Page(**{"limit": 500} | view))

    def everything(self, **view: Any) -> rows.Rows:
        with self.database.read() as session:
            return rows.read_rows(session, rows.EVERYTHING, rows.Page(**{"limit": 500} | view))

    def recycle_bin(self, **view: Any) -> rows.Rows:
        with self.database.read() as session:
            return rows.read_rows(session, rows.RECYCLE_BIN, rows.Page(**{"limit": 500} | view))

    def add_security(self, name: str = "Alpha", currency: str = "USD", **other: Any) -> int:
        fields = {
            "name": name, "symbol": None, "exchange": None, "currency_code": currency, "security_type": "stock",
            "is_in_hundredths": False, "whole_shares_only": False, "notes": None, "is_active": True,
        }  # fmt: skip
        with self.database.write() as session:
            return securities.create_security(session, securities.SecurityFields(**fields | other))

    def security(self, security_id: int) -> securities.SecurityDetails:
        with self.database.read() as session:
            return next(one for one in securities.list_securities(session) if one.id == security_id)

    def change_security(self, security_id: int, **changes: Any) -> None:
        current = self.security(security_id).model_dump(exclude={"id", "has_transactions"})
        with self.database.write() as session:
            securities.change_security(session, security_id, securities.SecurityChange(**current | changes))

    def trade_fields(
        self, kind: str, account_id: int | None, security_id: int | None, day: str = "2026-02-01", **other: Any
    ) -> dict[str, Any]:  # fmt: skip
        return {
            "kind": kind, "account_id": account_id, "date": day, "security_id": security_id, "to_account_id": None,
            "quantity": None, "price": None, "amount": None, "commission": "0.00", "tax_withheld": "0.00",
            "cost_method": None, "lots": [], "chooses_again": False, "acquired_on": None, "split_new": None,
            "split_old": None, "cash_account_id": None, "cash_amount": None, "category_id": None, "reference": None,
            "total": None, "calculated": None, "fee_account_id": None, "fee_amount": None,
            "comment": None, "rate": None,
        } | other  # fmt: skip

    def trade(self, *trade: Any, **other: Any) -> int:
        """Save an investment transaction: what it is, the account, the security and the date."""
        fields = {"request_id": str(uuid.uuid4()), "confirmed": None} | self.trade_fields(*trade, **other)
        with self.database.write() as session:
            return trades.create_trade(session, trades.NewTrade(**fields))

    def preview_trade(self, *trade: Any, transaction_id: int | None = None, **other: Any) -> trades.Outcome:
        fields = self.trade_fields(*trade, **other) | {"transaction_id": transaction_id}
        with self.database.read() as session:
            return trades.preview_trade(session, trades.TradePreview(**fields))

    def typed_trade(self, transaction_id: int) -> dict[str, Any]:
        """What the form of a saved transaction contains."""
        [row] = [row for row in self.everything().rows if row.transaction_id == transaction_id]
        assert row.trade is not None
        shown = row.trade.model_dump(
            exclude={"security", "currency_code", "cost", "gain", "lots", "commission_follows"}
        )
        lots = [{"lot_id": lot.lot_id, "quantity": lot.taken} for lot in row.trade.lots]
        fields = shown | {"kind": row.kind, "day": str(row.date), "reference": row.reference, "comment": row.comment}
        return fields | {"lots": lots if row.trade.cost_method == "specific" else []}

    def change_trade(self, transaction_id: int, *, confirmed: str | None = None, **changes: Any) -> None:
        fields = self.trade_fields(**self.typed_trade(transaction_id) | changes)
        fields |= {"version": self.version_of(transaction_id), "confirmed": confirmed}
        with self.database.write() as session:
            trades.change_trade(session, transaction_id, trades.TradeChange(**fields))

    def details_of(self, transaction_id: int) -> details.TradeDetails:
        [row] = [row for row in self.everything().rows if row.transaction_id == transaction_id]
        assert row.trade is not None
        return row.trade

    def type_prices(self, day: str, **typed: str | None) -> None:
        """Prices by the names of their securities."""
        with self.database.write() as session:
            numbers = {one.name: one.id for one in securities.list_securities(session)}
            own = [{"security_id": numbers[name], "price": price} for name, price in typed.items()]
            prices.save_prices(session, prices.PricesOfDay(date=day, prices=own))

    def portfolio(self, day: str, account_id: int | None = None) -> portfolio.Portfolio:
        with self.database.read() as session:
            return portfolio.read_portfolio(session, date.fromisoformat(day), account_id)

    def performance(self, since: str | None, until: str, account_id: int | None = None) -> performance.Performance:
        begin = None if since is None else date.fromisoformat(since)
        with self.database.read() as session:
            return performance.read_performance(session, begin, date.fromisoformat(until), account_id)

    def payee_of(self, transaction_id: int) -> int | None:
        with self.database.read() as session:
            return session.get_one(Transaction, transaction_id).payee_id

    def pay_many(self, account_id: int, category_id: int, count: int) -> None:
        """Thousands of expenses in 30 years, written directly into the file, because that is much faster."""
        numbers = f"WITH RECURSIVE n (i) AS (VALUES (1) UNION ALL SELECT i + 1 FROM n WHERE i < {count}) SELECT"
        ledger = "(SELECT ledger_account_id FROM {} WHERE id = {})"
        lines = [(1, "-", ledger.format("accounts", account_id)), (2, "", ledger.format("categories", category_id))]
        with closing(connect_file(self.database.path)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            first = connection.execute("SELECT max(id) FROM transactions").fetchone()[0]
            connection.execute(f"""
                INSERT INTO transactions (id, kind, txn_date, request_id, created_at, updated_at)
                {numbers} {first} + i, 'ordinary', date('1996-01-02', (i * 10950 / {count}) || ' days'), 'made ' || i,
                  '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z' FROM n""")
            for line, sign, place in lines:
                amount = f"{sign}(100 + i % 900)"
                connection.execute(f"""
                    INSERT INTO postings (transaction_id, line_no, ledger_account_id, currency_code, amount_minor,
                      base_amount_minor) {numbers} {first} + i, {line}, {place}, 'ILS', {amount}, {amount} FROM n""")
            connection.execute(f"UPDATE transactions SET is_posted = 1 WHERE id > {first}")
            connection.execute("COMMIT")

    def store_rate(self, rate: str, day: str, from_currency: str = "USD", to_currency: str = "ILS") -> int:
        """A rate that the user typed in the settings."""
        fields = currencies.RateFields(from_currency=from_currency, to_currency=to_currency, date=day, rate=rate)
        with self.database.write() as session:
            return currencies.save_rate(session, fields)

    def revalue(self, base: str = "ILS", *, only_missing: bool = False) -> None:
        with self.database.write() as session:
            ledger.revalue(session, base, only_missing=only_missing, save=True)

    def rows(self, query: str) -> list[Any]:
        """Look directly into the file."""
        with closing(connect_file(self.database.path)) as connection:
            return connection.execute(query).fetchall()

    def problems(self) -> list[str]:
        with closing(connect_file(self.database.path)) as connection:
            return integrity_problems(connection) + accounting_problems(connection)


def lines_of(household: Household, transaction_id: int) -> list[tuple]:
    """Whose line it is, the currency and the amount."""
    return household.rows(f"""
        SELECT coalesce(a.name, 'Holdings of ' || h.name, c.name, l.system_code), p.currency_code, p.amount_minor
        FROM postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
        LEFT JOIN accounts a ON a.ledger_account_id = l.id LEFT JOIN accounts h ON h.holdings_ledger_id = l.id
        LEFT JOIN categories c ON c.ledger_account_id = l.id
        WHERE transaction_id = {transaction_id} ORDER BY line_no""")


def held(household: Household, account: int) -> list[tuple[str, str, float]]:
    """The purchases that are still there: date, quantity and cost."""
    return household.rows(f"""
        SELECT l.acquired_on, format('%g', sum(m.quantity_e8) / 1e8), sum(m.cost_minor) / 100.0
        FROM security_lots l JOIN lot_movements m ON m.lot_id = l.id JOIN transactions t ON t.id = m.transaction_id
        WHERE t.deleted_at IS NULL AND l.account_id = {account} GROUP BY l.id HAVING sum(m.quantity_e8) <> 0
        ORDER BY l.acquired_on, l.id""")


def refused(code: str, action: Any, *arguments: Any, **options: Any) -> Problem:
    with pytest.raises(Problem) as problem:
        action(*arguments, **options)
    assert problem.value.code == code, problem.value.title
    return problem.value
