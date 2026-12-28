"""What the records of the files mean: accounts, categories, securities, and what happened in each register.

Every amount is seen from the account in whose register it stands. What cannot be understood is kept with the
reason, so that the user learns about it. Nothing is guessed.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from typing import Literal

from pfm.money import MONEY_PLACES, PRICE_PLACES, QUANTITY_PLACES
from pfm.names import clean, comparable
from pfm.quicken.qif import REGISTERS, Record
from pfm.quicken.values import (
    DateOrder,
    DecimalSign,
    Unreadable,
    find_decimal_sign,
    find_order,
    has_new_years,
    read_date,
    read_number,
)

Status = Literal["none", "cleared", "reconciled"]
Kind = Literal["income", "expense"]
# "known": imported before. "changed": the same, but with other words since then. "matched": its transfer is already
# there. "merged": another record says the same. "similar": probably typed by the user. "early": before the opening.
State = Literal["new", "known", "changed", "matched", "merged", "similar", "early", "problem"]

NO_CATEGORY = "No category in Quicken"
# Where an investment action goes that has no category of its own.
_USUAL = {
    "intinc": "Interest", "margint": "Margin interest", "div": "Dividends", "cglong": "Capital gain distributions",
    "cgmid": "Capital gain distributions", "cgshort": "Capital gain distributions",
}  # fmt: skip
_REINVEST = {
    "reinvdiv": None, "reinvint": "Reinvested interest", "reinvlg": "Reinvested long-term gain",
    "reinvmd": "Reinvested mid-term gain", "reinvsh": "Reinvested short-term gain",
}  # fmt: skip
_COMES_IN = {"intinc", "cglong", "cgmid", "cgshort", "miscinc", "div", "xin", "contrib"}
_GOES_OUT = {"miscexp", "margint", "xout", "withdrw"}
_UNSUPPORTED = {
    "rtrncap": "a return of capital, which lowers the cost of the shares, has no form of its own yet",
    "shtsell": "short selling is not supported", "cvrshrt": "short selling is not supported",
    "grant": "stock options are not supported", "vest": "stock options are not supported",
    "exercise": "stock options are not supported", "exercis": "stock options are not supported",
    "expire": "stock options are not supported",
    "reminder": "it is only a reminder, without any effect",
}  # fmt: skip
# With an X, the money is in another account.
_CASH_OF_UNSUPPORTED = {
    "rtrncap": 1, "shtsell": 1, "cvrshrt": -1, "rtrncapx": 0, "shtsellx": 0, "cvrshrtx": 0, "grant": 0, "vest": 0,
    "expire": 0, "reminder": 0,
}  # fmt: skip
_SECURITY_TYPES = {
    "stock": "stock", "bond": "bond", "mutual fund": "mutual_fund", "etf": "etf", "cd": "bond",
    "u.s. savings bond": "bond",
}  # fmt: skip
_STATUS: dict[str, Status] = {"": "none", "*": "cleared", "c": "cleared", "x": "reconciled", "r": "reconciled"}
# Fields that are used, or that say nothing which would be missing.
_KNOWN = {"bank": set("DTUNPMLCSE$%A"), "invst": set("DTUNPMLCYIQO$A")}


@dataclass
class Part:
    """One line of an entry: a category, another account, or an adjustment of the balance."""

    amount: int
    category: str | None = None  # as in Quicken, for example "Food:Groceries:Fruit"
    account: str | None = None  # the key of the other account
    is_adjustment: bool = False
    memo: str | None = None
    # What the plan has found out:
    is_done: bool = False  # the other side of this transfer is entered, or has been before
    other_amount: int | None = None  # how the balance of the other account changes, if it has another currency
    is_before_opening: bool = False  # of the other account, whose opening balance already contains it


@dataclass
class Trade:
    """An investment action with a security. The amounts are positive."""

    kind: str
    security: str  # its key
    quantity: int | None = None
    price: int | None = None
    amount: int | None = None  # before the commission. None for shares that were added without a cost
    commission: int = 0
    split: Fraction | None = None  # new shares for each old one
    category: str | None = None
    note: str | None = None

    @property
    def cash(self) -> int:
        """What the account receives."""
        amount = self.amount or 0
        return {
            "buy": -amount - self.commission, "sell": amount - self.commission, "dividend": amount, "interest": amount,
            "fee": -amount,
        }.get(self.kind, 0)  # fmt: skip


@dataclass(eq=False)
class Row:
    """A record of a register. A purchase that another account pays has both: the trade, and the transfer for it."""

    record: Record
    account: str  # the key
    day: date
    parts: list[Part] = field(default_factory=list)
    trade: Trade | None = None
    payee: str | None = None
    memo: str | None = None
    number: str | None = None
    status: Status = "none"
    amount: int = 0  # by how much the cash of the account changes
    # What the plan and the import have found out:
    state: State = "new"
    reason: str | None = None
    identity: str = ""  # what it says, and how many equal records came before it
    is_valuation: bool = False
    postings: list[int] = field(default_factory=list)

    def calculate(self) -> None:
        self.amount = sum(part.amount for part in self.parts) + (self.trade.cash if self.trade else 0)


@dataclass(frozen=True)
class Problematic:
    """A record that is not imported, and why."""

    record: Record
    account: str | None  # its name
    reason: str
    day: date | None = None
    amount: int | None = None
    cash: int | None = None  # by how much it changes the balance in Quicken. None if that is not certain


@dataclass
class Register:
    """An account of Quicken."""

    name: str
    quicken_type: str = ""
    description: str | None = None
    rows: list[Row] = field(default_factory=list)
    opening: Row | None = None
    is_named_by_file: bool = False  # its name is that of the file, because the file does not say it
    has_records: bool = False

    @property
    def is_investment(self) -> bool:
        return self.quicken_type.lower() in {"invst", "port", "mutual", "401(k)/403(b)"} or any(
            row.trade for row in self.rows
        )


@dataclass
class QuickenCategory:
    name: str
    kind: Kind | None  # None if it is not in the list of categories
    description: str | None = None


@dataclass
class QuickenSecurity:
    name: str
    symbol: str | None = None
    type: str = "other"
    notes: str | None = None
    is_listed: bool = False


@dataclass
class Content:
    order: DateOrder = "month"
    order_is_certain: bool = False
    dates: list[str] = field(default_factory=list)  # examples
    sign: DecimalSign = "."
    registers: dict[str, Register] = field(default_factory=dict)
    categories: dict[str, QuickenCategory] = field(default_factory=dict)
    securities: dict[str, QuickenSecurity] = field(default_factory=dict)
    prices: dict[tuple[str, date], int] = field(default_factory=dict)
    problems: list[Problematic] = field(default_factory=list)
    other_lists: Counter[str] = field(default_factory=Counter)
    unused_fields: Counter[str] = field(default_factory=Counter)
    unknown_prices: Counter[str] = field(default_factory=Counter)  # names or symbols that are in no list
    repeated: int = 0  # records that are in more than one of the files
    records: int = 0


def key(name: str) -> str:
    """Two names are the same if they differ only in capital letters and spaces."""
    return comparable(name)


def _text(value: str) -> str | None:
    return clean(value) or None


def _joined(*texts: str | None, by: str = " - ") -> str | None:
    return by.join(text for text in texts if text) or None


def _is_opening_balance(payee: str) -> bool:
    return key(payee) == "opening balance"


@dataclass(frozen=True)
class _Target:
    """What stands behind L or S: a category, an account in brackets, and a class behind a slash."""

    category: str | None = None
    account: str | None = None
    group: str | None = None  # the class, which this application does not have


def _target(value: str) -> _Target:
    category = account = group = None
    for piece in value.split("|"):
        own = piece.strip()
        if own.startswith("[") and "]" in own:
            account, _, rest = own[1:].partition("]")
            group = _text(rest.lstrip("/")) or group
        elif own and not own.lower().startswith("--split--"):
            name, _, rest = own.partition("/")
            category = ":".join(filter(None, map(clean, name.split(":")))) or None
            group = _text(rest) or group
    return _Target(category, _text(account or ""), group)


def _price_line(record: Record) -> tuple[str, str, str]:
    """`"ACM",12 3/4,"1/ 5'04"`: the security, its price and the day."""
    pieces = [piece.strip() for piece in record.fields[0][1].split('"')]
    return (pieces[1], pieces[2].strip(", "), pieces[3]) if len(pieces) > 3 else ("", "", "")


class _Reader:
    def __init__(self, records: Sequence[Record], order: DateOrder | None) -> None:
        self.records = [record for record in records if record.section in REGISTERS]
        self.lists = [record for record in records if record.section not in REGISTERS]
        dates = [value for record in self.records for name, value in record.fields if name == "D"]
        dates += [_price_line(record)[2] for record in self.lists if record.section == "prices"]
        found, is_certain = find_order(dates)
        amounts = [value for record in self.records for name, value in record.fields if name in "TU$"]
        self.new_years = has_new_years(dates)
        self.content = Content(
            order=order or found, order_is_certain=is_certain, dates=list(dict.fromkeys(dates))[:5],
            sign=find_decimal_sign(amounts),
        )  # fmt: skip

    def _day(self, text: str) -> date:
        return read_date(text, self.content.order, new_years=self.new_years)

    def _money(self, text: str) -> int:
        return read_number(text, MONEY_PLACES, self.content.sign)

    def _register(self, name: str) -> Register:
        """Also for an account that is only mentioned in a transfer."""
        return self.content.registers.setdefault(key(name), Register(clean(name)))

    # --- The lists ------------------------------------------------------------------------------------------------

    def read_lists(self) -> None:
        for record in self.lists:
            name = _text(record.get("N"))
            if record.section == "account" and name:
                register = self._register(name)
                register.quicken_type = record.get("T") or register.quicken_type
                register.description = _text(record.get("D")) or register.description
            elif record.section == "cat" and name:
                path = ":".join(filter(None, map(clean, name.split(":"))))
                letters = {letter for letter, _ in record.fields}
                kind: Kind = "income" if "I" in letters else "expense"
                self.content.categories[key(path)] = QuickenCategory(path, kind, _text(record.get("D")))
            elif record.section == "security" and name:
                self.content.securities[key(name)] = QuickenSecurity(
                    name, _text(record.get("S")), _SECURITY_TYPES.get(record.get("T").lower(), "other"),
                    _joined(f"Goal: {record.get('G')}" if record.get("G") else None), is_listed=True,
                )  # fmt: skip
            elif record.section != "prices":
                self.content.other_lists[record.section] += 1

    def read_prices(self) -> None:
        """They have the symbol of the security, or its name if there is none."""
        found = self.content.securities
        by_symbol = {key(one.symbol): name for name, one in found.items() if one.symbol}
        for record in self.lists:
            if record.section != "prices":
                continue
            name, price, day = _price_line(record)
            own = by_symbol.get(key(name)) or (key(name) if key(name) in found else None)
            if own is None:
                self.content.unknown_prices[name] += 1
                continue
            try:
                self.content.prices[own, self._day(day)] = read_number(price, PRICE_PLACES, self.content.sign)
            except Unreadable as error:
                self.content.problems.append(Problematic(record, None, str(error)))

    # --- The registers --------------------------------------------------------------------------------------------

    def _own_records(self) -> Iterable[tuple[Register, Record]]:
        """Each record once, also if several files contain it. Equal ones within a file are all kept."""
        names: dict[tuple[str, str], str] = {}
        in_file: Counter[tuple[str, str, tuple[tuple[str, str], ...]]] = Counter()
        so_far: Counter[tuple[str, tuple[tuple[str, str], ...]]] = Counter()
        for record in self.records:
            name = record.account
            if name is None:
                place = (record.file, record.section)
                if place not in names:
                    names[place] = self._name_of(record)
                name = names[place]
            register = self._register(name)
            register.quicken_type = register.quicken_type or REGISTERS[record.section]
            register.has_records = True
            own = key(register.name)
            in_file[record.file, own, record.fields] += 1
            if in_file[record.file, own, record.fields] <= so_far[own, record.fields]:
                self.content.repeated += 1
                continue
            so_far[own, record.fields] += 1
            yield register, record

    def _name_of(self, first: Record) -> str:
        """Of a register without a name. Its opening balance usually says it. Otherwise, it is called like the file."""
        if _is_opening_balance(first.get("P")) and (name := _target(first.get("L")).account):
            return name
        name = _text(first.file.rsplit(".", 1)[0]) or "Quicken"
        if key(name) not in self.content.registers:
            self._register(name).is_named_by_file = True
        return name

    def read_registers(self) -> None:
        for register, record in self._own_records():
            self.content.records += 1
            is_investment = REGISTERS[record.section] == "Invst"
            known = _KNOWN["invst" if is_investment else "bank"]
            self.content.unused_fields.update({name for name, _ in record.fields} - known)
            try:
                row = self._investment(register, record) if is_investment else self._entry(register, record)
            except Unreadable as error:
                self.content.problems.append(self._problem(register, record, str(error)))
                continue
            row.calculate()
            is_first = not register.rows and register.opening is None
            if is_first and self._is_opening(register, row):
                register.opening = row
            else:
                register.rows.append(row)

    def _problem(self, register: Register, record: Record, reason: str) -> Problematic:
        """With its day and amount, if at least these can be read."""
        day = amount = cash = None
        try:
            day = self._day(record.get("D"))
            amount = self._money(record.get("T") or record.get("U") or record.get("$"))
        except Unreadable:
            pass
        if REGISTERS[record.section] != "Invst":
            cash = amount
        elif amount is not None and (sign := _CASH_OF_UNSUPPORTED.get(clean(record.get("N")).lower())) is not None:
            cash = sign * amount
        return Problematic(record, register.name, reason, day, amount, cash)

    def _is_opening(self, register: Register, row: Row) -> bool:
        """It stands at the beginning, and names its own account instead of a category."""
        is_plain = row.trade is None and len(row.parts) == 1
        names_itself = is_plain and row.parts[0].is_adjustment
        has_no_target = is_plain and row.parts[0].category is None and row.parts[0].account is None
        return names_itself or (has_no_target and _is_opening_balance(row.payee or ""))

    def _part(self, register: Register, value: str, amount: int, memo: str | None) -> Part:
        target = _target(value)
        memo = _joined(memo, f"Class: {target.group}" if target.group else None)
        if target.account is None:
            return Part(amount, category=target.category, memo=memo)
        self._register(target.account)
        if key(target.account) == key(register.name):
            return Part(amount, is_adjustment=True, memo=memo)
        return Part(amount, account=key(target.account), memo=memo)

    def _status(self, record: Record) -> Status:
        status = _STATUS.get(record.get("C").strip().lower())
        if status is None:
            raise Unreadable(f"the state {record.get('C')} is unknown")
        return status

    def _row(self, register: Register, record: Record, number: str | None) -> Row:
        address = _joined(*(clean(value) for name, value in record.fields if name == "A"), by=", ")
        return Row(
            record, key(register.name), self._day(record.get("D")), payee=_text(record.get("P")),
            memo=_joined(_text(record.get("M")), f"Address: {address}" if address else None), number=number,
            status=self._status(record),
        )  # fmt: skip

    def _entry(self, register: Register, record: Record) -> Row:
        row = self._row(register, record, _text(record.get("N")))
        amount = self._money(record.get("T") or record.get("U"))
        splits: list[list[str]] = []
        for name, value in record.fields:
            if name == "S":
                splits.append([value, "", ""])
            elif name in "E$" and splits:
                splits[-1][1 if name == "E" else 2] = value
        if not splits:
            row.parts = [self._part(register, record.get("L"), amount, None)]
            return row
        for value, memo, part in splits:
            own = self._money(part or "0")
            if own or value:
                row.parts.append(self._part(register, value, own, _text(memo)))
        if sum(part.amount for part in row.parts) != amount:
            raise Unreadable("the lines of the split do not add up to its amount")
        return row

    def _investment(self, register: Register, record: Record) -> Row:
        action = clean(record.get("N")).lower() or "cash"
        row = self._row(register, record, None)
        is_apart = action.endswith("x") and action not in {"rtrncapx"}
        base = action.removesuffix("x") if is_apart else action
        if reason := _UNSUPPORTED.get(base.removesuffix("x")):
            raise Unreadable(f"{record.get('N')}: {reason}")
        target = _target(record.get("L"))
        security = _text(record.get("Y"))
        if security:
            self.content.securities.setdefault(key(security), QuickenSecurity(security))
        if base == "cash":
            # Quicken 2004 writes the opening balance of an investment account without any amount if it is zero.
            is_own = target.account is not None and key(target.account) == key(register.name)
            total = self._total(record) or ("0" if is_own else "")
            row.parts = [self._part(register, record.get("L"), self._money(total), None)]
            if security:
                row.memo = _joined(row.memo, security)
            return row
        if base in {"xin", "xout", "contrib", "withdrw"}:
            amount = self._money(record.get("$") or self._total(record))
            row.parts = [self._part(register, record.get("L"), amount if base in _COMES_IN else -amount, None)]
            return row
        self._action(row, record, base, security, target)
        if is_apart:
            # The money does not stay in the account: it comes from another one, or goes there.
            if target.account is None:
                raise Unreadable(f"{record.get('N')}: the other account is not named")
            moved = self._money(record.get("$") or self._total(record))
            row.calculate()
            comes_in = row.amount < 0 or base in {"buy", "miscexp", "margint"}
            row.parts.append(self._part(register, f"[{target.account}]", moved if comes_in else -moved, None))
        return row

    @staticmethod
    def _total(record: Record) -> str:
        return record.get("T") or record.get("U")

    def _optional(self, text: str, places: int) -> int | None:
        return read_number(text, places, self.content.sign) if text else None

    def _action(self, row: Row, record: Record, base: str, security: str | None, target: _Target) -> None:
        """The part of the action that is not a transfer of money."""
        group = f"Class: {target.group}" if target.group else None
        if base in _COMES_IN or base in _GOES_OUT:
            amount = self._money(self._total(record))
            category = target.category or _USUAL.get(base)
            if base == "div" and security and amount > 0:
                row.trade = Trade("dividend", key(security), amount=amount, note=group)
            elif base in {"intinc", "miscexp", "margint"} and security and amount > 0 and category:
                kind = "interest" if base == "intinc" else "fee"
                row.trade = Trade(kind, key(security), amount=amount, category=category, note=group)
            else:
                signed = amount if base in _COMES_IN else -amount
                row.parts = [Part(signed, category=category, memo=_joined(security, group))]
            return
        if base not in {"buy", "sell", "shrsin", "shrsout", "stksplit", *_REINVEST}:
            raise Unreadable(f"the action {record.get('N')} is unknown")
        if security is None:
            raise Unreadable(f"{record.get('N')}: it names no security")
        quantity = self._optional(record.get("Q"), QUANTITY_PLACES)
        if quantity is None or quantity <= 0:
            raise Unreadable(f"{record.get('N')}: the number of shares is missing")
        if base == "stksplit":
            # Quicken writes how many shares there are for ten old ones.
            row.trade = Trade("split", key(security), split=Fraction(quantity, 10 * 10**QUANTITY_PLACES), note=group)
            return
        if base == "shrsout":
            row.trade = Trade("shares_out", key(security), quantity=quantity, note=group)
            return
        price = self._optional(record.get("I"), PRICE_PLACES)
        total = self._optional(self._total(record), MONEY_PLACES)
        commission = self._optional(record.get("O"), MONEY_PLACES) or 0
        if total is None and price is not None:
            worth = Fraction(price * quantity, 10 ** (PRICE_PLACES + QUANTITY_PLACES - MONEY_PLACES))
            total = int(worth + Fraction(1, 2)) + (-commission if base == "sell" else commission)
        if base == "shrsin":
            # Zero says that Quicken does not know what they cost.
            row.trade = Trade("shares_in", key(security), quantity=quantity, amount=total or None, note=group)
            return
        if total is None:
            raise Unreadable(f"{record.get('N')}: the amount is missing")
        kind = "buy" if base == "buy" else "sell" if base == "sell" else "reinvest"
        amount = total + commission if kind == "sell" else total - commission
        if amount < 0 or commission < 0 or (kind == "reinvest" and amount == 0):
            raise Unreadable(f"{record.get('N')}: the amount and the commission do not fit together")
        note = _joined(_REINVEST.get(base), group)
        row.trade = Trade(kind, key(security), quantity, price, amount, commission, note=note)


def understand(records: Sequence[Record], order: DateOrder | None) -> Content:
    """`order` is what the user has chosen. Without it, the dates themselves say it, if they can."""
    reader = _Reader(records, order)
    reader.read_lists()
    reader.read_registers()
    reader.read_prices()
    return reader.content
