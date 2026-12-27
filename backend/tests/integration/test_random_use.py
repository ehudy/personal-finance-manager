"""After 10,000 random operations, every accounting rule still holds.

Before a release, it really does 10,000. Otherwise fewer, because they need more than a minute.

Beside the real database runs a deliberately simple model in plain Python. Every register, every balance and the
sum of every category must agree with it, and everything that has to be refused must change nothing.
"""

import os
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from household import Household, to_account, to_category
from pfm.errors import Problem

FIRST_DAY = date(2026, 1, 1)
OPERATIONS = 10_000 if os.environ.get("PFM_TEST_EVERY_LINE") else 2_000


@dataclass
class Entry:
    account: int
    day: date
    amount: Decimal
    lines: list[dict[str, Any]]
    payee: int | None
    in_bin: bool = False

    def of(self, account: int) -> list[Decimal]:
        """What it changes in an account, line by line."""
        own = [self.amount] if self.account == account else []
        return own + [-Decimal(line["amount"]) for line in self.lines if line["account_id"] == account]


@dataclass
class Model:
    openings: dict[int, tuple[date, Decimal]] = field(default_factory=dict)
    entries: dict[int, Entry] = field(default_factory=dict)
    days: defaultdict[date, list[int]] = field(default_factory=lambda: defaultdict(list))

    def register(self, account: int) -> list[tuple[int, str, str]]:
        """Every row with the balance after it, added up in the simplest possible way."""
        balance, rows = self.openings[account][1], []
        for day in sorted(self.days):
            for number in self.days[day]:
                for amount in [] if self.entries[number].in_bin else self.entries[number].of(account):
                    balance += amount
                    rows.append((number, f"{amount:.2f}", f"{balance:.2f}"))
        return rows

    def spent(self) -> dict[int, Decimal]:
        totals: defaultdict[int, Decimal] = defaultdict(Decimal)
        for entry in self.entries.values():
            for line in entry.lines if not entry.in_bin else []:
                if line["category_id"]:
                    totals[line["category_id"]] -= Decimal(line["amount"])
        return {number: total for number, total in totals.items() if total}


class RandomUser:
    def __init__(self, household: Household, seed: int) -> None:
        self.household, self.model, self.chance = household, Model(), random.Random(seed)  # noqa: S311
        for number, kind in enumerate(["Bank accounts", "Savings", "Credit cards", "Pension funds"]):
            opening = FIRST_DAY + timedelta(days=number)
            account = household.open_account(f"Account {number}", kind, opening_date=opening, opening_balance="100.00")
            self.model.openings[account] = (opening, Decimal(100))
        self.accounts = list(self.model.openings)
        self.categories = [household.add_category(f"Category {n}", ["expense", "income"][n % 2]) for n in range(6)]
        self.payees = [household.add_payee(f"Payee {n}") for n in range(8)]
        self.refused = 0

    def content(self) -> tuple[int, str, list[dict[str, Any]], str, int | None]:
        chance = self.chance
        account = chance.choice(self.accounts)
        amounts = [chance.randrange(-100000, 100000) for _ in range(chance.choice([1, 1, 1, 2, 5]))]
        lines = []
        for value in amounts:
            amount = f"{Decimal(value) / 100:.2f}"
            to = chance.choice([one for one in self.accounts if one != account])
            lines.append(
                to_account(to, amount) if chance.random() < 0.3 else to_category(chance.choice(self.categories), amount)
            )
        total = sum(amounts) + (chance.randrange(1, 100) if chance.random() < 0.02 else 0)  # sometimes it is wrong
        day = FIRST_DAY + timedelta(days=chance.randrange(40))
        payee = chance.choice([None, *self.payees])
        return account, f"{Decimal(total) / 100:.2f}", lines, str(day), payee

    def is_allowed(self, account: int, amount: str, lines: list[dict[str, Any]], day: str) -> bool:
        involved = {account, *(line["account_id"] for line in lines if line["account_id"])}
        begun = all(self.model.openings[one][0] <= date.fromisoformat(day) for one in involved)
        return begun and sum(Decimal(line["amount"]) for line in lines) == Decimal(amount)

    def save(self, earlier: int | None = None) -> None:
        account, amount, lines, day, payee = self.content()
        try:
            if earlier is None:
                number = self.household.enter(account, amount, lines, day, payee_id=payee)
            else:
                number = earlier
                self.household.change_entry(number, account, amount, lines, day, payee_id=payee)
        except Problem as problem:
            assert problem.code in {"before_opening", "does_not_add_up"}
            assert not self.is_allowed(account, amount, lines, day)
            self.refused += 1
            return
        assert self.is_allowed(account, amount, lines, day)
        before = self.model.entries.get(number)
        if before and len(lines) == 1 and lines[0]["account_id"] == before.account:
            # Changed in the register of the other account, but it still belongs to the first one.
            account, lines, amount = (
                before.account,
                [to_account(account, f"{-Decimal(amount):.2f}")],
                f"{-Decimal(amount):.2f}",
            )
        self.model.entries[number] = Entry(account, date.fromisoformat(day), Decimal(amount), lines, payee)
        if before is None or before.day != date.fromisoformat(day):
            if before:
                self.model.days[before.day].remove(number)
            self.model.days[date.fromisoformat(day)].append(number)

    def pick(self, *, in_bin: bool = False) -> int | None:
        numbers = [number for number, entry in self.model.entries.items() if entry.in_bin == in_bin]
        return self.chance.choice(numbers) if numbers else None

    def move(self, number: int) -> None:
        entry, step = self.model.entries[number], self.chance.choice([-1, 1])
        account = self.chance.choice(self.accounts)
        day = self.model.days[entry.day]
        shown = [one for one in day if self.model.entries[one].of(account) and not self.model.entries[one].in_bin]
        place = shown.index(number) + step if number in shown else -1
        expected = 0 <= place < len(shown)
        assert self.household.move_entry(number, account, step) == expected
        if expected:
            day.remove(number)
            day.insert(day.index(shown[place]) + (step == 1), number)

    def correct_opening(self) -> None:
        account = self.chance.choice(self.accounts)
        opening = FIRST_DAY + timedelta(days=self.chance.randrange(15))
        balance = Decimal(self.chance.randrange(-100000, 100000)) / 100
        first = min((entry.day for entry in self.model.entries.values() if entry.of(account)), default=date.max)
        try:
            self.household.change_account(account, opening_date=opening, opening_balance=f"{balance:.2f}")
        except Problem as problem:
            assert (problem.code, first < opening) == ("opening_date_too_late", True)
            self.refused += 1
        else:
            assert opening <= first
            self.model.openings[account] = (opening, balance)

    def merge_payees(self) -> None:
        if len(self.payees) > 3:
            old, new = self.chance.sample(self.payees, 2)
            entries = [entry for entry in self.model.entries.values() if entry.payee == old]
            assert self.household.merge_payees(old, new) == len(entries)
            self.payees.remove(old)
            for entry in entries:
                entry.payee = new
        else:
            self.payees.append(self.household.add_payee(f"Payee {self.chance.random()}"))

    def do_something(self) -> None:
        what = self.chance.random()
        active, deleted = self.pick(), self.pick(in_bin=True)
        if what < 0.45 or active is None:
            self.save()
        elif what < 0.65:
            self.save(active)
        elif what < 0.75:
            self.move(active)
        elif what < 0.87:
            self.household.delete_entry(active)
            self.model.entries[active].in_bin = True
        elif what < 0.93 and deleted is not None:
            self.household.restore_entry(deleted)
            self.model.entries[deleted].in_bin = False
        elif what < 0.97 and deleted is not None:
            self.household.erase_entry(deleted)
            self.model.days[self.model.entries.pop(deleted).day].remove(deleted)
        elif what < 0.99:
            self.correct_opening()
        else:
            self.merge_payees()

    def compare(self) -> None:
        household, model = self.household, self.model
        for account in self.accounts:
            page = household.register(account, offset=0)
            opening, *rows = page.rows
            while len(rows) + 1 < page.count:
                rows += household.register(account, offset=len(rows) + 1).rows
            assert (opening.date, Decimal(opening.balance)) == model.openings[account]
            assert [(row.transaction_id, row.amount, row.balance) for row in rows] == model.register(account)
            assert household.account(account).balance == (rows or [opening])[-1].balance
        spent = household.rows("""
            SELECT c.id, sum(p.amount_minor) FROM active_postings p JOIN categories c USING (ledger_account_id)
            GROUP BY c.id HAVING sum(p.amount_minor) <> 0""")
        assert {number: Decimal(total) / 100 for number, total in spent} == model.spent()
        payees = household.rows("SELECT id, payee_id FROM transactions WHERE kind = 'ordinary'")
        assert dict(payees) == {number: entry.payee for number, entry in model.entries.items()}
        assert household.problems() == []


def test_random_operations(household: Household) -> None:
    user = RandomUser(household, seed=2004)
    for number in range(1, OPERATIONS + 1):
        user.do_something()
        if number in {10, 100} or number % 1000 == 0:
            user.compare()
    assert user.refused > OPERATIONS / 100
    assert len(user.model.entries) > OPERATIONS / 10
