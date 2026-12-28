"""What an import would do: which accounts, categories and securities there will be, and what happens to each record.

Nothing is saved here. The preview shows a plan, and the import carries out exactly the same one.
"""

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Any

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from pfm.db.models import Account, AccountType, Category, Currency, Security, SecurityTransaction, Transaction
from pfm.fields import Fields, RecordId, to_text
from pfm.money import MONEY_PLACES, PRICE_PLACES, QUANTITY_PLACES, quantity_text
from pfm.names import LONGEST, clean, comparable, quoted
from pfm.preferences import read_preferences
from pfm.quicken.content import (
    NO_CATEGORY,
    Content,
    Kind,
    Part,
    Problematic,
    QuickenSecurity,
    Register,
    Row,
    Trade,
    key,
)
from pfm.quicken.matching import Leg, match_shares, match_transfers
from pfm.quicken.qif import Encoding
from pfm.quicken.values import DateOrder

DEBTS = "Loans and other debts"
_TYPES = {
    "bank": "Bank accounts", "cash": "Cash", "ccard": "Credit cards", "oth a": "Other assets", "oth l": DEBTS,
    "invst": "Investment accounts", "port": "Investment accounts", "mutual": "Investment accounts",
    "401(k)/403(b)": "Investment accounts",
}  # fmt: skip
_WITH_PRICE = {"buy", "sell", "reinvest"}
DIVIDENDS = "dividends"  # not a category, but income of its own
_UPDATE = "balance adjustment"  # the payee that Quicken 2004 writes for "Update Balance"


class AccountChoice(Fields):
    """Which account of the application an account of Quicken becomes."""

    name: str = Field(max_length=500)  # as in Quicken
    account_id: RecordId | None  # None for a new one
    account_type_id: RecordId | None  # of a new one. None for loans and other debts
    currency_code: str | None  # of a new one. None for the one that is chosen for all


class Choices(Fields):
    """What the files do not say, or what the user wants differently."""

    encoding: Encoding | None = None
    date_order: DateOrder | None = None
    currency_code: str | None = None  # of accounts without a choice of their own. None for the base currency
    accounts: list[AccountChoice] = Field(default=[], max_length=1_000)
    with_similar: bool = False  # also enter what looks like something that the user has typed
    shares_without_cost: bool = False  # add them with a cost of zero, instead of leaving them out


@dataclass
class Target:
    """An account of Quicken, and the account that it becomes."""

    register: Register
    name: str
    currency: str
    behavior: str
    type_id: int | None
    account_id: int | None = None
    ledger: int = 0
    holdings: int | None = None
    opens_on: date = date.max
    opening: int = 0  # what the account begins with
    file_opening: int = 0  # what Quicken says
    sets_opening: bool = False  # of an account that exists already


@dataclass
class SecurityTarget:
    source: QuickenSecurity
    currency: str
    is_in_hundredths: bool = False
    security_id: int | None = None


@dataclass
class CategoryTarget:
    """In two levels, as this application has them."""

    kind: Kind
    main: str
    sub: str | None
    category_id: int | None = None
    is_listed: bool = True


@dataclass
class Plan:
    content: Content
    choices: Choices
    targets: dict[str, Target] = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)  # all of them, in the order in which they are entered
    securities: dict[str, SecurityTarget] = field(default_factory=dict)
    categories: dict[tuple[str, Kind], CategoryTarget] = field(default_factory=dict)
    partners: dict[int, list[Leg]] = field(default_factory=dict)  # by id() of the part that is entered
    share_transfers: dict[int, list[Row]] = field(default_factory=dict)  # by id() of the row with the shares that leave
    problems: list[Problematic] = field(default_factory=list)
    one_sided: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    obstacles: list[str] = field(default_factory=list)  # what has to be chosen before the import
    transfers: int = 0
    without_cost: int = 0  # shares that were added, and Quicken does not know what they cost
    # What the files say, before anything is left out. The report compares the result with it.
    file_holdings: dict[tuple[str, str], int] = field(default_factory=dict)  # by account and security
    file_flows: Counter[tuple[int, str, str | None, bool]] = field(default_factory=Counter)

    def category_of(self, name: str | None, amount: int) -> CategoryTarget:
        kind: Kind = "income" if amount > 0 else "expense"
        if name is None:
            return self.categories[NO_CATEGORY, kind]
        return self.categories.get((key(name), "income")) or self.categories[key(name), "expense"]


def counted(count: int, one: str, more: str | None = None) -> str:
    return f"{count:,} {one if count == 1 else more or one + 's'}"


class _Planner:
    def __init__(self, session: Session, content: Content, choices: Choices) -> None:
        self.session, self.content, self.choices = session, content, choices
        self.base = read_preferences(session).base_currency
        self.plan = Plan(content, choices, problems=[*content.problems])
        self.accounts = {account.id: account for account in session.scalars(select(Account))}
        self.types = {one.id: one for one in session.scalars(select(AccountType))}
        self.new: list[Row] = []
        self.earlier = self._earlier_accounts()

    def make(self) -> Plan:
        plan, content = self.plan, self.content
        if not content.order_is_certain and self.choices.date_order is None:
            plan.obstacles.append("Say whether the day or the month comes first in the dates.")
        for name, register in content.registers.items():
            plan.targets[name] = self._target(register)
        order = {name: place for place, name in enumerate(content.registers)}
        rows = [(row.day, order[name], place, row) for name, one in content.registers.items()
                for place, row in enumerate(one.rows)]  # fmt: skip
        plan.rows = [row for *_, row in sorted(rows, key=lambda one: one[:3])]
        self._updated_balances()
        plan.file_holdings = _holdings_in_files(plan.rows)
        for row in plan.rows:
            for category, amount in _flows(row):
                plan.file_flows[row.day.year, row.account, category, amount > 0] += amount
        chosen = Counter(target.account_id for target in plan.targets.values() if target.account_id)
        for number in (number for number, count in chosen.items() if count > 1):
            plan.obstacles.append(f"Only one account of Quicken can become {quoted(self.accounts[number].name)}.")
        self._openings()
        self._known_rows()
        self._transfers()
        self._similar_rows()
        self._securities()
        self._trades()
        self._categories()
        self._valuations()
        self._notes()
        return plan

    def _refuse(self, row: Row, reason: str) -> None:
        """The trade cannot be entered. A transfer of money that belongs to it still can."""
        shown = row.amount or (row.trade.amount or 0 if row.trade else 0)
        self.plan.problems.append(Problematic(row.record, self._name(row), reason, row.day, shown))
        row.trade = None
        if not row.parts:
            row.state, row.reason = "problem", reason

    def _name(self, row: Row) -> str:
        return self.content.registers[row.account].name

    # --- Accounts -------------------------------------------------------------------------------------------------

    def _earlier_accounts(self) -> dict[str, int]:
        """What the accounts of Quicken became in earlier imports. The user may have given them other names since."""
        reports = self.session.scalars(
            text("SELECT report_json FROM import_batches WHERE purpose = 'migration' AND report_json IS NOT NULL")
        )
        return {key(one["quicken_name"]): one["account_id"] for report in reports
                for one in json.loads(report)["accounts"]}  # fmt: skip

    def _target(self, register: Register) -> Target:
        choice = next((one for one in self.choices.accounts if key(one.name) == key(register.name)), None)
        by_name = {comparable(account.name): account for account in self.accounts.values()}
        if choice is None:
            earlier = self.accounts.get(self.earlier.get(key(register.name), 0))
            existing = earlier or by_name.get(comparable(register.name))
            if existing is not None and not self._fits(register, existing):
                existing = None
        else:
            existing = self.accounts.get(choice.account_id) if choice.account_id else None
        if existing is not None:
            if not self._fits(register, existing):
                self.plan.obstacles.append(f"{quoted(register.name)} does not fit to {quoted(existing.name)}.")
            opening = self.session.get_one(Transaction, existing.opening_transaction_id)
            amount = next(one.amount_minor for one in opening.postings
                          if one.ledger_account_id == existing.ledger_account_id)  # fmt: skip
            return Target(
                register, existing.name, existing.currency_code, self.types[existing.account_type_id].behavior,
                existing.account_type_id, existing.id, existing.ledger_account_id, existing.holdings_ledger_id,
                opening.txn_date, amount,
            )  # fmt: skip
        type_ = self._type(register, choice)
        wanted = choice.currency_code if choice else None
        currency = wanted or self.choices.currency_code or self.base
        known = self.session.get(Currency, currency)
        if known is None or not known.is_active:
            self.plan.obstacles.append(f"Choose another currency for {quoted(register.name)}.")
        if register.is_investment and (type_ is None or type_.behavior != "investment"):
            self.plan.obstacles.append(f"{quoted(register.name)} has securities, so it needs an investment type.")
        name = clean(register.name)[:LONGEST].strip()
        if comparable(name) in by_name:
            name = f"{name[: LONGEST - 10].strip()} (Quicken)"
        return Target(register, name, currency, type_.behavior if type_ else "standard", type_.id if type_ else None)

    def _fits(self, register: Register, account: Account) -> bool:
        is_investment = account.holdings_ledger_id is not None
        return account.cash_mode != "linked" and (is_investment or not register.is_investment)

    def _type(self, register: Register, choice: AccountChoice | None) -> AccountType | None:
        if choice is not None and choice.account_type_id is not None:
            return self.types.get(choice.account_type_id)
        wanted = "invst" if register.is_investment else register.quicken_type.lower()
        name = DEBTS if choice is not None and choice.account_id is None else _TYPES.get(wanted, "Bank accounts")
        return next((one for one in self.types.values() if one.name == name), None)

    def _openings(self) -> None:
        """An account begins with its first entry, also if this is only a transfer from another account."""
        first: defaultdict[str, date] = defaultdict(lambda: date.max)
        for row in self.plan.rows:
            for name in {row.account, *(part.account for part in row.parts if part.account)}:
                first[name] = min(first[name], row.day)
        for name, target in self.plan.targets.items():
            opening = target.register.opening
            target.file_opening = opening.amount if opening else 0
            needed = min(first[name], opening.day if opening else date.max)
            if target.account_id is None:
                target.opens_on = needed if needed != date.max else date.today()  # noqa: DTZ011
                target.opening = target.file_opening
            elif target.opening == 0 and (needed < target.opens_on or target.file_opening):
                target.sets_opening = True
                target.opens_on, target.opening = min(needed, target.opens_on), target.file_opening
        for row in self.plan.rows:
            own = self.plan.targets[row.account]
            if row.day < own.opens_on:
                row.state = "early"
                row.reason = f"It is before {own.opens_on:%d/%m/%Y}, the opening date of {quoted(own.name)}"
            for part in row.parts:
                part.is_before_opening = part.account is not None and row.day < self.plan.targets[part.account].opens_on

    def _updated_balances(self) -> None:
        """For "Update Balance", Quicken 2004 writes an entry with a category that the user had to choose. In an account
        that is valued by hand it says what the account was worth, so it is growth, and neither income nor expense."""
        for row in self.plan.rows:
            is_update = key(row.payee or "") == _UPDATE and row.trade is None and len(row.parts) == 1
            if is_update and self.plan.targets[row.account].behavior == "valued" and row.parts[0].account is None:
                part = row.parts[0]
                memo = " - ".join(filter(None, [part.category, part.memo])) or None
                row.parts = [Part(part.amount, is_adjustment=True, memo=memo)]

    # --- What is there already ------------------------------------------------------------------------------------

    def _known_rows(self) -> None:
        """The same record can come again, in the same file or in a newer one."""
        ledgers = {
            number: name
            for name, target in self.plan.targets.items()
            for number in (target.ledger, target.holdings)
            if target.account_id and number
        }
        found = self.session.execute(
            text("""
                SELECT r.fingerprint, p.ledger_account_id, r.txn_date, r.amount_minor, p.id
                FROM import_rows r JOIN import_batches b ON b.id = r.batch_id AND b.purpose = 'migration'
                JOIN active_postings p ON p.id = r.posting_id
                WHERE p.ledger_account_id IN (SELECT value FROM json_each(:ledgers))"""),
            {"ledgers": json.dumps(list(ledgers))},
        ).all()
        earlier = {one.fingerprint: one for one in found}
        seen: Counter[str] = Counter()
        for row in self.plan.rows:
            said = f"{row.account} {_said(row)}"
            seen[said] += 1
            row.identity = f"{_said(row)} {seen[said]}"
            number = self.plan.targets[row.account].account_id
            if number and (one := earlier.pop(fingerprint(row, number), None)):
                row.state, row.postings = "known", [one.id]
        # What is left was imported with other words. If its day and amount are still there, it is the same entry.
        others = defaultdict(list)
        for one in earlier.values():
            if one.amount_minor:
                others[ledgers[one.ledger_account_id], one.txn_date, one.amount_minor].append(one.id)
        for row in self.plan.rows:
            place = row.account, row.day.isoformat(), row.amount
            if row.state == "new" and others.get(place):
                row.state, row.postings = "changed", [others[place].pop(0)]
                row.reason = "It was imported before with another payee, category or comment, and stays as it is"
        self.new = [row for row in self.plan.rows if row.state == "new"]

    def _free_postings(self) -> dict[tuple[int, str, int], list[tuple[int, set[int]]]]:
        """Entries in the accounts of these files that no import has made: by ledger account, day and amount."""
        ledgers = [target.ledger for target in self.plan.targets.values() if target.account_id]
        found: defaultdict[tuple[int, str, int], list[tuple[int, set[int]]]] = defaultdict(list)
        if ledgers and self.new:
            rows = self.session.execute(
                text("""
                    SELECT p.id, p.ledger_account_id, p.txn_date, p.amount_minor,
                      (SELECT json_group_array(o.ledger_account_id) FROM postings o
                       WHERE o.transaction_id = p.transaction_id AND o.id <> p.id) AS others
                    FROM active_postings p
                    WHERE p.ledger_account_id IN (SELECT value FROM json_each(:ledgers))
                      AND p.kind NOT IN ('opening_balance', 'valuation') AND p.amount_minor <> 0
                      AND p.txn_date BETWEEN :first AND :last
                      AND p.id NOT IN (SELECT r.posting_id FROM import_rows r JOIN import_batches b
                        ON b.id = r.batch_id AND b.purpose = 'migration' WHERE r.posting_id IS NOT NULL)
                    ORDER BY p.txn_date, p.id"""),
                {
                    "ledgers": json.dumps(ledgers), "first": self.new[0].day.isoformat(),
                    "last": self.new[-1].day.isoformat(),
                },
            )  # fmt: skip
            for one in rows:
                place = one.ledger_account_id, one.txn_date, one.amount_minor
                found[place].append((one.id, set(json.loads(one.others))))
        return found

    # --- Transfers ------------------------------------------------------------------------------------------------

    def _transfers(self) -> None:
        plan, targets = self.plan, self.plan.targets
        matched = match_transfers(self.new, lambda name: targets[name].currency)
        plan.partners = matched.carried
        self.free = self._free_postings()
        for row in self.new:
            for part in row.parts:
                if part.account is None:
                    continue
                own, other = targets[row.account], targets[part.account]
                if id(part) in matched.absorbed:
                    part.is_done = True
                elif legs := matched.carried.get(id(part)):
                    if own.currency != other.currency:
                        part.other_amount = legs[0].part.amount
                    plan.transfers += 1
                elif self._is_there(row, part, own, other):
                    part.is_done = True
                elif part.is_before_opening:
                    memo = f"[{other.name}]"
                    part.memo = f"{part.memo} - {memo}" if part.memo else memo
                elif own.currency != other.currency:
                    reason = f"It is a transfer to {quoted(other.name)} in {other.currency}, and that amount is missing"
                    row.state, row.reason = "problem", reason
                    plan.problems.append(Problematic(row.record, self._name(row), reason, row.day, row.amount))
                    break
                else:
                    plan.transfers += 1
                    plan.one_sided.append(row)
            is_nothing_left = row.parts and all(part.is_done for part in row.parts) and row.trade is None
            if is_nothing_left and row.state == "new":
                row.state = "matched" if row.postings else "merged"
        for row in [one for one in self.new if one.state == "problem"]:
            for part in row.parts:
                for leg in plan.partners.get(id(part), ()):
                    leg.row.state, leg.row.reason = "problem", row.reason
                    plan.problems.append(Problematic(leg.row.record, self._name(leg.row), row.reason or "",
                                                     leg.row.day, leg.row.amount))  # fmt: skip
        self.new = [row for row in self.new if row.state in {"new", "merged"}]

    def _is_there(self, row: Row, part: Part, own: Target, other: Target) -> bool:
        """The other account was imported before, or the user has typed this transfer."""
        if own.account_id is None or other.account_id is None:
            return False
        waiting = self.free.get((own.ledger, row.day.isoformat(), part.amount), [])
        for place, (number, others) in enumerate(waiting):
            if other.ledger in others:
                row.postings.append(number)
                del waiting[place]
                return True
        return False

    def _similar_rows(self) -> None:
        """In an account that the user already keeps here, the same entry can be there without any import."""
        carriers = {id(leg.row): row for row in self.new for part in row.parts
                    for leg in self.plan.partners.get(id(part), ())}  # fmt: skip
        for row in self.new:
            own = self.plan.targets[row.account]
            waiting = self.free.get((own.ledger, row.day.isoformat(), row.amount), []) if own.account_id else []
            if not waiting or row.amount == 0:
                continue
            waiting.pop(0)
            for one in (row, carriers.get(id(row))):
                if one is not None and one.state != "similar" and not self.choices.with_similar:
                    one.state = "similar"
                    one.reason = f"{quoted(own.name)} already has an entry of this day with the same amount"
        for row in self.new:
            for part in row.parts if row.state == "similar" else ():
                for leg in self.plan.partners.get(id(part), ()):
                    leg.row.state, leg.row.reason = "similar", row.reason
        self.new = [row for row in self.new if row.state in {"new", "merged"}]

    # --- Securities -----------------------------------------------------------------------------------------------

    def _securities(self) -> None:
        existing = list(self.session.scalars(select(Security)))
        by_name = {comparable(one.name): one for one in existing}
        by_symbol = {comparable(one.symbol): one for one in existing if one.symbol}
        currencies: dict[str, str] = {}
        for row in self.plan.rows:
            if row.trade is not None:
                currencies.setdefault(row.trade.security, self.plan.targets[row.account].currency)
        with_prices, in_hundredths = {name for name, _ in self.content.prices}, self._in_hundredths()
        for name, source in self.content.securities.items():
            if name not in currencies and name not in with_prices:
                continue
            known = by_name.get(comparable(source.name)) or by_symbol.get(comparable(source.symbol or "-"))
            if known is not None:
                self.plan.securities[name] = SecurityTarget(
                    source, known.currency_code, known.quote_divisor == 100, known.id
                )
                continue
            usual = self.choices.currency_code or self.base
            self.plan.securities[name] = SecurityTarget(source, currencies.get(name, usual), name in in_hundredths)

    def _in_hundredths(self) -> set[str]:
        """Prices in agorot: the amount is a hundredth of shares times price."""
        votes: Counter[str] = Counter()
        for row in self.plan.rows:
            if (trade := row.trade) and trade.kind in _WITH_PRICE and trade.price:
                worth, amount = _worth(trade), trade.amount or 0
                votes[trade.security] += _is_close(worth / 100, amount) - _is_close(worth, amount)
        return {name for name, count in votes.items() if count > 0}

    # --- Trades ---------------------------------------------------------------------------------------------------

    def _trades(self) -> None:
        plan = self.plan
        for out, ins in match_shares(row for row in self.new if row.state == "new").values():
            assert out.trade is not None
            same = {plan.targets[row.account].currency for row in (out, *ins)}
            if len(same) == 1:
                plan.share_transfers[id(out)] = ins
                for row in ins:
                    row.state = "merged"
        inconsistent = 0
        there = {(security, day): Fraction(new, old) for security, day, new, old in self._known_splits()}
        splits = dict(there)
        holdings: defaultdict[tuple[str, str], Fraction] = defaultdict(Fraction)
        used = set(self.session.scalars(select(SecurityTransaction.security_id).distinct()))
        for row in self.new:
            trade = row.trade
            if trade is None or row.state != "new":
                continue
            target, own = plan.securities[trade.security], plan.targets[row.account]
            place = row.account, trade.security
            if own.currency != target.currency:
                self._refuse(row, f"{quoted(target.source.name)} is in {target.currency}, but the account is in "
                             f"{own.currency}")  # fmt: skip
                continue
            if trade.kind == "split":
                if known := splits.get((trade.security, row.day)):
                    if known == trade.split:
                        # Quicken writes it once for each account. Here, it counts for all of them.
                        row.state = "known" if (trade.security, row.day) in there else "merged"
                    else:
                        self._refuse(row, "There is another split of this security on the same day")
                    continue
                if not self._split(row, trade, holdings):
                    continue
                splits[trade.security, row.day] = trade.split or Fraction(1)
            elif trade.kind == "shares_in" and trade.amount is None:
                plan.without_cost += 1
                if not self.choices.shares_without_cost:
                    self._refuse(row, "Quicken does not say what these shares cost")
                    continue
                trade.amount = 0
                trade.note = f"{trade.note} - Cost unknown" if trade.note else "Cost unknown"
            elif trade.kind in _WITH_PRICE and trade.price is not None:
                worth = _worth(trade) / (100 if target.is_in_hundredths else 1)
                if not _is_close(worth, trade.amount or 0):
                    trade.price, inconsistent = None, inconsistent + 1
            if trade.kind in {"sell", "shares_out"} and target.security_id not in used:
                held = holdings[place]
                if (trade.quantity or 0) > held:
                    has = quantity_text(int(held))
                    self._refuse(row, f"There are only {has} shares of {quoted(target.source.name)} on this day")
                    continue
            _hold(holdings, row, trade, plan.share_transfers.get(id(row)))
        if inconsistent:
            what = counted(inconsistent, "purchase or sale", "purchases or sales")
            plan.notes.append(f"In {what}, shares × price is not the amount. The amount counts, and gives the price.")

    def _split(self, row: Row, trade: Trade, holdings: dict[tuple[str, str], Fraction]) -> bool:
        ratio, name = trade.split or Fraction(1), quoted(self.plan.securities[trade.security].source.name)
        if ratio == 1 or max(ratio.numerator, ratio.denominator) > 1_000_000:
            self._refuse(row, f"The ratio of this split cannot be used: {ratio}")
            return False
        self.plan.notes.append(
            f"The split of {name} on {row.day:%d/%m/%Y} is read as {ratio.numerator} new for {ratio.denominator} old "
            "shares. It counts for every account. Compare it with Quicken."
        )
        for (account, security), quantity in holdings.items():
            has_own = any(
                one.account == account and one.day == row.day and one.trade and one.trade.kind == "split"
                and one.trade.security == security for one in self.plan.rows
            )  # fmt: skip
            if security == trade.security and quantity and not has_own:
                other = quoted(self.plan.targets[account].name)
                self.plan.notes.append(
                    f"{other} also has shares of {name} on that day, but Quicken has no split there."
                )
        return True

    def _known_splits(self) -> Iterable[tuple[str, date, int, int]]:
        numbers = {one.security_id: name for name, one in self.plan.securities.items() if one.security_id}
        query = (
            select(SecurityTransaction, Transaction.txn_date)
            .join(Transaction, Transaction.id == SecurityTransaction.transaction_id)
            .where(Transaction.kind == "split", Transaction.deleted_at.is_(None))
        )
        for facts, day in self.session.execute(query):
            if facts.security_id in numbers:
                yield numbers[facts.security_id], day, facts.split_new or 1, facts.split_old or 1

    # --- Categories -----------------------------------------------------------------------------------------------

    def _categories(self) -> None:
        plan, used = self.plan, Counter[str]()
        names: dict[str, str] = {}
        for row in plan.rows:
            for name, amount in uses(row):
                if name is None:
                    kind: Kind = "income" if amount > 0 else "expense"
                    plan.categories.setdefault((NO_CATEGORY, kind), CategoryTarget(kind, NO_CATEGORY, None))
                    continue
                names.setdefault(key(name), name)
                used[key(name)] += amount
        listed = self.content.categories
        for name, category in listed.items():
            if name in used or not category.name.startswith("_"):  # those are of Quicken's own calculations
                names.setdefault(name, category.name)
        missing = []
        for name, original in sorted(names.items()):
            main, _, rest = original.partition(":")
            top, own = listed.get(key(main)), listed.get(name)
            kind = (top and top.kind) or (own and own.kind) or ("income" if used[name] > 0 else "expense")
            sub = clean(" - ".join(filter(None, rest.split(":"))))[:LONGEST].strip() or None
            missing += [quoted(original)] if own is None else []
            plan.categories[name, kind] = CategoryTarget(kind, main[:LONGEST].strip(), sub, is_listed=own is not None)
        if missing and listed:
            names_shown = ", ".join(missing[:10]) + (" and others" if len(missing) > 10 else "")
            what = counted(len(missing), "category is", "categories are")
            plan.notes.append(f"{what} not in Quicken's list: {names_shown}. Whether it is income or an expense "
                              "follows from the amounts.")  # fmt: skip
        self._existing_categories()
        self._category_trades()

    def _existing_categories(self) -> None:
        found = {(one.kind, one.parent_id, comparable(one.name)): one.id
                 for one in self.session.scalars(select(Category))}  # fmt: skip
        for one in self.plan.categories.values():
            main = found.get((one.kind, None, comparable(one.main)))
            one.category_id = found.get((one.kind, main, comparable(one.sub))) if one.sub and main else None
            if one.sub is None:
                one.category_id = main

    def _category_trades(self) -> None:
        """Interest is income, and a fee is an expense. With another category, it is an ordinary entry."""
        for row in self.new:
            trade = row.trade
            if trade is None or trade.kind not in {"interest", "fee"}:
                continue
            signed = trade.cash
            kind = self.plan.category_of(trade.category, signed).kind
            if kind != ("income" if trade.kind == "interest" else "expense"):
                name = self.plan.securities[trade.security].source.name
                row.parts.insert(0, Part(signed, category=trade.category, memo=name))
                row.trade = None

    # --- The rest -------------------------------------------------------------------------------------------------

    def _valuations(self) -> None:
        """An adjustment of an asset states its value on that day."""
        today = date.today()  # noqa: DTZ011
        last: dict[tuple[str, date], Row] = {}
        for row in self.new:
            target = self.plan.targets[row.account]
            is_adjustment = len(row.parts) == 1 and row.parts[0].is_adjustment and row.trade is None
            if is_adjustment and target.behavior == "valued" and row.day <= today:
                row.is_valuation = True
                if earlier := last.get((row.account, row.day)):
                    earlier.state = "merged"  # one value at the end of a day contains both
                last[row.account, row.day] = row

    def _notes(self) -> None:
        plan, content = self.plan, self.content
        notes = plan.notes
        adjusted = Counter(row.account for row in self.new for part in row.parts
                           if part.is_adjustment and not row.is_valuation)  # fmt: skip
        for name, count in adjusted.items():
            what = counted(count, "adjustment of the balance", "adjustments of the balance")
            notes.append(
                f"{quoted(plan.targets[name].name)} has {what} that you made in Quicken. Nothing is added to it."
            )
        for name, count in Counter(row.account for row in self.new if row.is_valuation).items():
            what = counted(count, "update of its balance", "updates of its balance")
            notes.append(f"{quoted(plan.targets[name].name)} has {what}. This becomes a stated value, so the change "
                         "counts as growth, and neither as income nor as an expense.")  # fmt: skip
        for target in plan.targets.values():
            opening = target.register.opening
            if not target.register.has_records:
                notes.append(f"The files do not contain the entries of {quoted(target.register.name)}, only transfers "
                             "from other accounts. Its balance is not complete.")  # fmt: skip
            elif target.account_id is None and opening is None:
                notes.append(f"{quoted(target.name)} has no opening balance in Quicken. It begins with zero.")
            elif opening and target.opens_on < opening.day:
                notes.append(f"{quoted(target.name)} has entries before its opening balance of {opening.day:%d/%m/%Y}. "
                             f"It begins on {target.opens_on:%d/%m/%Y} with the same amount.")  # fmt: skip
            if target.account_id and target.sets_opening:
                notes.append(f"{quoted(target.name)} will begin on {target.opens_on:%d/%m/%Y} with "
                             f"{_shown(target.opening)} {target.currency}, as in Quicken.")  # fmt: skip
            elif target.account_id and opening and target.file_opening != target.opening:
                notes.append(f"{quoted(target.name)} keeps its opening balance of {_shown(target.opening)}. In "
                             f"Quicken, it is {_shown(target.file_opening)}.")  # fmt: skip
        unused = [one for name, one in content.securities.items() if name not in plan.securities]
        if unused:
            what = counted(len(unused), "security", "securities")
            notes.append(f"{what} without any transaction or price will not be imported.")
        for name, count in content.unknown_prices.items():
            what = counted(count, "price", "prices")
            notes.append(f"{what} of {quoted(name)} will not be imported, because no security has this symbol or name.")
        for name, count in content.other_lists.items():
            notes.append(f"{counted(count, 'record', 'records')} of the list {quoted(name)} will not be imported.")
        for name, count in sorted(content.unused_fields.items()):
            what = counted(count, "record has", "records have")
            notes.append(f"{what} a field {quoted(name)} that this application does not have.")
        if content.repeated:
            what = counted(content.repeated, "record is", "records are")
            notes.append(f"{what} in more than one of the files, and counted once.")
        if any(part.is_before_opening for row in self.new for part in row.parts):
            notes.append("Transfers from before the opening date of the other account count as part of its opening "
                         "balance.")  # fmt: skip


def _shown(amount: int) -> str:
    return f"{Decimal(to_text(amount)):,}"


def _said(row: Row) -> str:
    """Everything that a record says, apart from its state. Files that are exported later have another state."""
    trade = row.trade
    what: list[Any] = [
        row.day.isoformat(), row.amount, *(comparable(value or "") for value in (row.payee, row.memo, row.number)),
        [[key(part.category or ""), part.account, part.amount] for part in row.parts],
        [trade.kind, trade.security, trade.quantity, trade.amount, str(trade.split)] if trade else None,
    ]  # fmt: skip
    return json.dumps(what)


def fingerprint(row: Row, account_id: int) -> str:
    """By which the same record is recognized the next time."""
    return hashlib.sha256(f"{account_id} {row.identity}".encode()).hexdigest()


def _flows(row: Row) -> Iterable[tuple[str | None, int]]:
    """Income and expenses, as the files say them."""
    yield from uses(row)
    if row.trade is not None and row.trade.kind in {"dividend", "reinvest"}:
        yield DIVIDENDS, row.trade.amount or 0


def uses(row: Row) -> Iterable[tuple[str | None, int]]:
    """The categories of a record, with their amounts."""
    for part in row.parts:
        if part.account is None and not part.is_adjustment:
            yield part.category, part.amount
    if row.trade is not None and row.trade.kind in {"interest", "fee"}:
        yield row.trade.category, row.trade.cash


def _worth(trade: Trade) -> Fraction:
    places = PRICE_PLACES + QUANTITY_PLACES - MONEY_PLACES
    return Fraction((trade.price or 0) * (trade.quantity or 0), 10**places)


def _is_close(worth: Fraction, amount: int) -> bool:
    """The same limit as for a typed purchase: prices are rounded, and amounts are what was paid."""
    return abs(worth - amount) * 100 <= max(Fraction(amount), worth) or abs(worth - amount) <= 1


def _hold(
    holdings: dict[tuple[str, str], Fraction], row: Row, trade: Trade, arriving: Sequence[Row] | None = None
) -> None:  # fmt: skip
    """How many shares there are after a trade."""
    place, quantity = (row.account, trade.security), trade.quantity or 0
    if trade.kind in {"buy", "reinvest", "shares_in"}:
        holdings[place] += quantity
    elif trade.kind in {"sell", "shares_out"}:
        holdings[place] -= quantity
        for other in arriving or ():
            holdings[other.account, trade.security] += other.trade.quantity or 0 if other.trade else 0
    elif trade.kind == "split":
        for one in list(holdings):
            if one[1] == trade.security:
                holdings[one] *= trade.split or 1


def _holdings_in_files(rows: Iterable[Row]) -> dict[tuple[str, str], int]:
    """How many shares each account has at the end, only from what the files say. A split counts for its account."""
    holdings: defaultdict[tuple[str, str], Fraction] = defaultdict(Fraction)
    for row in rows:
        if row.trade is None:
            continue
        if row.trade.kind == "split":
            holdings[row.account, row.trade.security] *= row.trade.split or 1
        else:
            _hold(holdings, row, row.trade)
    return {place: int(one + Fraction(1, 2)) if one > 0 else -int(Fraction(1, 2) - one) for place, one in
            holdings.items()}  # fmt: skip


def make_plan(session: Session, content: Content, choices: Choices) -> Plan:
    return _Planner(session, content, choices).make()
