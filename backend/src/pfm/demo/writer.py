"""Short ways to do what a user does, by names instead of numbers. All rules are those of the application."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from pfm import accounts, categories, currencies, payees
from pfm.budgets import budgets
from pfm.db.models import Account
from pfm.fields import to_text
from pfm.investments import prices, securities, trades
from pfm.ledger import account_balances
from pfm.reconciliation import statements
from pfm.recurring import schedules
from pfm.recurring.occurrences import key_of
from pfm.register import entries

Amount = Decimal | str
# A category as "Food: Restaurants", or an account, with the amount. The rest is optional: the amount in the currency of
# the other account, and a comment.
Line = tuple[str, Amount] | tuple[str, Amount, Amount | None] | tuple[str, Amount, Amount | None, str | None]

OF_TRADES = {"dividend": "Dividends", "reinvest": "Dividends", "interest": "Interest", "fee": "Bank fees"}


@dataclass
class Writer:
    """`session` is replaced from time to time, because one with many thousand records becomes slow."""

    session: Session
    accounts: dict[str, int] = field(default_factory=dict)
    closed_with: dict[str, Decimal] = field(default_factory=dict)  # the balance on the last statement of each account
    categories: dict[str, int] = field(default_factory=dict)
    securities: dict[str, int] = field(default_factory=dict)

    def account_type(self, name: str, ledger_class: str) -> None:
        fields = accounts.TypeFields(name=name, ledger_class=ledger_class, behavior="standard", is_active=True)  # type: ignore[arg-type]
        accounts.create_account_type(self.session, fields)

    def account(self, name: str, type_name: str, first: date, balance: Amount, **other: Any) -> None:
        types = {one.name: one for one in accounts.list_account_types(self.session)}
        subtype = other.pop("subtype", None)
        if subtype is not None:
            known = {one.name: one.id for one in types[type_name].subtypes}
            wanted = accounts.SubtypeFields(name=subtype, is_active=True)
            subtype = known.get(subtype) or accounts.create_subtype(self.session, types[type_name].id, wanted)
        fields: dict[str, Any] = {
            "name": name, "account_type_id": types[type_name].id, "account_subtype_id": subtype,
            "currency_code": "ILS", "opening_date": first, "opening_balance": str(balance), "opening_rate": None,
            "institution": None, "reference": None, "comments": None, "is_favorite": False, "is_archived": False,
            "linked_account_id": None, "cost_method": None,
        }  # fmt: skip
        self.closed_with[name] = Decimal(balance)
        self.accounts[name] = accounts.create_account(self.session, accounts.AccountFields(**fields | other))

    def archive(self, name: str) -> None:
        now = next(one for one in accounts.list_accounts(self.session) if one.name == name)
        wanted: dict[str, Any] = {key: getattr(now, key) for key in accounts.AccountChange.model_fields}
        wanted |= {"opening_rate": None, "is_archived": True}
        accounts.change_account(self.session, now.id, accounts.AccountChange(**wanted))

    def balance(self, name: str, day: date) -> Decimal:
        """At the end of a day. Of an investment account, only its cash."""
        number = self.session.get_one(Account, self.accounts[name]).ledger_account_id
        found = account_balances(self.session, day).get(number)
        return Decimal(to_text(found.today)) if found else Decimal(0)

    def category(self, name: str, kind: str) -> None:
        parent, _, own = name.rpartition(": ")
        fields = categories.CategoryFields(
            name=own, kind=kind, parent_id=self.categories[parent] if parent else None, is_active=True  # type: ignore[arg-type]
        )  # fmt: skip
        self.categories[name] = categories.create_category(self.session, fields)

    def _line(self, line: Line) -> dict[str, Any]:
        name, amount = line[:2]
        other_amount, comment = (*line[2:], None, None)[:2]
        return {
            "category_id": self.categories.get(name),
            "account_id": None if name in self.categories else self.accounts[name], "amount": str(amount),
            "other_amount": None if other_amount is None else str(other_amount), "comment": comment,
        }  # fmt: skip

    def _entry(self, day: date, account: str, payee: str | None, lines: Sequence[Line], **other: Any) -> dict[str, Any]:
        """The amount is the sum of its lines."""
        return {
            "account_id": self.accounts[account], "date": day, "reference": None, "payee_id": None, "payee_name": payee,
            "comment": None, "amount": str(sum(Decimal(line[1]) for line in lines)), "original_currency": None,
            "original_amount": None, "rate": None, "lines": [self._line(line) for line in lines],
        } | other  # fmt: skip

    def enter(self, day: date, account: str, payee: str | None, *lines: Line, **other: Any) -> int:
        """What leaves the account is negative."""
        fields: dict[str, Any] = {"request_id": uuid.uuid4()} | self._entry(day, account, payee, lines, **other)
        return entries.create_entry(self.session, entries.NewEntry(**fields))

    def delete(self, transaction_id: int) -> None:
        entries.delete_entry(self.session, transaction_id, 1, None)

    def repeat(self, first: date, account: str, payee: str | None, *lines: Line, **other: Any) -> int:
        """Monthly, automatic and always the same, unless something else is said."""
        plan = {
            "unit": "month", "interval": 1, "end_date": None, "times": None, "is_variable": False,
            "is_automatic": True, "remind_days": 3, "entered_until": None,
        } | other  # fmt: skip
        fields = self._entry(first, account, payee, lines, **plan)
        return schedules.create_schedule(self.session, schedules.NewSchedule(**fields), first)

    def approve(self, schedule: int, due: date, account: str, payee: str | None, *lines: Line) -> None:
        """An amount that varies: the planned entry with its real amount."""
        self.enter(due, account, payee, *lines, request_id=key_of(schedule, due))

    def security(self, name: str, symbol: str, currency: str, kind: str, *, in_hundredths: bool = False) -> None:
        fields: dict[str, Any] = {
            "name": name, "symbol": symbol, "exchange": "Demo Exchange", "currency_code": currency,
            "security_type": kind, "is_in_hundredths": in_hundredths, "whole_shares_only": in_hundredths,
            "notes": None, "is_active": True,
        }  # fmt: skip
        self.securities[name] = securities.create_security(self.session, securities.SecurityFields(**fields))

    def trade(self, kind: str, day: date, account: str | None, security: str | None, **other: Any) -> None:
        fields: dict[str, Any] = {
            "kind": kind, "account_id": self.accounts[account] if account else None, "date": day,
            "security_id": self.securities[security] if security else None, "to_account_id": None, "quantity": None,
            "price": None, "amount": None, "commission": "0.00", "tax_withheld": "0.00", "cost_method": None,
            "lots": [], "chooses_again": False, "acquired_on": None, "split_new": None, "split_old": None,
            "total": None, "calculated": None, "fee_account_id": None, "fee_amount": None,
            "cash_account_id": None, "cash_amount": None, "category_id": self.categories.get(OF_TRADES.get(kind, "")),
            "reference": None, "comment": None,
            "rate": None, "request_id": uuid.uuid4(), "confirmed": None,
        }  # fmt: skip
        texts: dict[str, Any] = {
            name: str(value) if isinstance(value, Decimal) else value for name, value in other.items()
        }
        trades.create_trade(self.session, trades.NewTrade(**fields | texts))

    def prices(self, day: date, known: dict[str, Decimal]) -> None:
        typed = [prices.TypedPrice(security_id=self.securities[name], price=str(one)) for name, one in known.items()]
        prices.save_prices(self.session, prices.PricesOfDay(date=day, prices=typed))

    def rate(self, day: date, currency: str, rate: Decimal) -> None:
        fields = currencies.RateFields(from_currency=currency, to_currency="ILS", date=day, rate=str(rate))
        currencies.save_rate(self.session, fields)

    def value(self, day: date, account: str, value: Decimal, comment: str | None = None) -> None:
        fields = accounts.NewValuation(date=day, value=str(value), comment=comment, request_id=uuid.uuid4())
        accounts.create_valuation(self.session, self.accounts[account], fields)

    def begin_statement(self, account: str, start: date, end: date, apart: Amount = "0") -> int:
        """With the balances that the bank would print on it. They can be apart from those of the household."""
        closing = self.balance(account, end) + Decimal(apart)
        fields = statements.StatementFields(
            statement_start=start, statement_end=end, opening_balance=str(self.closed_with[account]),
            closing_balance=str(closing),
        )  # fmt: skip
        self.closed_with[account] = closing
        return statements.begin_statement(self.session, self.accounts[account], fields)

    def reconcile(
        self,
        account: str,
        start: date,
        end: date,
        apart: Amount = "0",
        note: str | None = None,
        *,
        adjusts: bool = False,
    ) -> None:
        """A difference is only written down with the note, or balanced with an adjustment."""
        number = self.begin_statement(account, start, end, apart)
        statements.tick_entries(self.session, number, statements.Ticks(is_cleared=True, posting_ids=None))
        now = statements.read_statement(self.session, number)
        adjustment = now.needed_adjustment if adjusts else None
        seen = statements.Completion(difference=now.difference, note=note, adjustment=adjustment)
        statements.complete_statement(self.session, number, seen)

    def budget(self, year: int, category: str | None, unit: str, *amounts: str, carry_forward: bool = False) -> None:
        """One amount for every period, or one for each."""
        periods = {"month": 12, "quarter": 4, "year": 1}[unit]
        fields = budgets.BudgetLineFields(
            category_id=self.categories[category] if category else None, unit=unit, carry_forward=carry_forward,  # type: ignore[arg-type]
            amounts=list(amounts) if len(amounts) == periods else [amounts[0]] * periods,
        )  # fmt: skip
        budgets.create_line(self.session, year, fields)

    def merge_payees(self, name: str, into: str) -> None:
        one, other = payees.find_payee(self.session, name), payees.find_payee(self.session, into)
        if one is not None and other is not None:
            fields = payees.MergeFields(into_id=other.id, version=one.version, into_version=other.version)
            payees.merge_payees(self.session, one.id, fields)
