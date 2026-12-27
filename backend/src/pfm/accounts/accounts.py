"""The accounts of the user.

Each account owns a ledger account, and an investment account owns a second one for its holdings. The
opening balance is an ordinary entry in the ledger. It exists as long as the account does, even if it is zero.
"""

import uuid
from datetime import date
from typing import Literal, cast

from pydantic import BaseModel
from sqlalchemy import ColumnElement, delete, exists, func, select
from sqlalchemy.orm import Session, aliased, selectinload

from pfm.accounts.valuations import ValueState
from pfm.currencies import RateBook, RateDetails
from pfm.db.models import (
    Account,
    AccountSubtype,
    AccountType,
    Currency,
    ImportBatch,
    Posting,
    Reconciliation,
    Transaction,
)
from pfm.editing import find, in_use, mark_changed, require_free_name
from pfm.errors import Problem
from pfm.fields import (
    CalendarDate,
    Fields,
    LongText,
    MoneyText,
    Name,
    RateText,
    RecordId,
    ShortText,
    to_minor,
    to_rate,
    to_text,
)
from pfm.investments.portfolio import securities_worth
from pfm.ledger import (
    Entry,
    Line,
    Side,
    account_balances,
    belongs_to,
    change,
    close_ledger_account,
    describe_transactions,
    erase,
    last_valued,
    open_ledger_account,
    opening_balances_account,
    post,
    recorded_rates,
    state_of,
    valued,
)
from pfm.money import AmountError, convert
from pfm.names import quoted
from pfm.preferences import read_preferences
from pfm.recurring.occurrences import describe_schedules

UsualMethod = Literal["fifo", "lifo", "average"]


class AccountFields(Fields):
    """A debt has a negative balance, here as everywhere."""

    name: Name
    account_type_id: RecordId
    account_subtype_id: RecordId | None
    currency_code: str
    opening_date: CalendarDate
    opening_balance: MoneyText
    opening_rate: RateText | None  # for a balance in a foreign currency, typed for this account
    institution: ShortText
    reference: ShortText
    comments: LongText
    is_favorite: bool
    is_archived: bool
    # Both only count for an investment account.
    linked_account_id: RecordId | None  # which pays for securities. None if the account has cash of its own
    cost_method: UsualMethod | None  # of its sales. None for the one in the settings


class AccountChange(AccountFields):
    version: int


class AccountDetails(BaseModel):
    id: int
    version: int
    name: str
    account_type_id: int
    account_subtype_id: int | None
    currency_code: str
    opening_date: date
    opening_balance: str
    opening_rate: RateDetails | None  # None also if it is missing or not needed
    balance: str  # today. Entries with a later date are not in it.
    projected_balance: str | None  # with these later entries, or None if there are none
    projected_date: date | None  # of the last one
    base_balance: str | None  # the value in the base currency today, or None without an exchange rate
    base_rate: RateDetails | None  # the rate for it, unless the account is in the base currency
    institution: str | None
    reference: str | None
    comments: str | None
    is_favorite: bool
    is_archived: bool
    has_entries: bool  # besides its opening balance
    linked_account_id: int | None
    cost_method: UsualMethod | None
    # Of an investment account today. The balance is its cash, and the value in the base currency contains both.
    securities_value: str | None  # in the currency of the account. None for another account, or without a rate
    value: str | None  # cash and securities, in the currency of the account. None without a rate
    is_at_cost: bool  # a price is missing, so the cost of these securities is used instead
    has_old_price: bool
    # Of an account that is valued by hand.
    valued_on: date | None  # when its value was last stated. None also if that never happened
    value_state: ValueState | None  # whether it can be relied on today. None for another account


def list_accounts(session: Session) -> list[AccountDetails]:
    today = date.today()  # noqa: DTZ011
    balances = account_balances(session, today)
    entry = aliased(Posting)
    has_entries = exists().where(
        entry.ledger_account_id.in_([Account.ledger_account_id, Account.holdings_ledger_id]),
        entry.transaction_id != Account.opening_transaction_id,
    )
    opening_line = (Posting.transaction_id == Account.opening_transaction_id) & (
        Posting.ledger_account_id == Account.ledger_account_id
    )
    query = (
        select(Account, Transaction, Posting.amount_minor, has_entries)
        .join(Transaction, Transaction.id == Account.opening_transaction_id)
        .join(Posting, opening_line)
        .options(selectinload(Transaction.rates))
        .order_by(Account.id)
    )
    preferences, book = read_preferences(session), RateBook(session)
    base, valued_by_hand = preferences.base_currency, last_valued(session, today)
    in_securities = securities_worth(session, today)

    def today_in_base(currency: str, balance: int) -> tuple[str | None, RateDetails | None]:
        if currency == base:
            return to_text(balance), None
        rate = book.newest(currency, base, today)
        if rate is None:
            return (to_text(0) if balance == 0 else None), None
        try:
            return to_text(convert([balance], rate.factor(currency))[0]), RateDetails.of(rate, today)
        except AmountError:  # nothing that is stored may make the list unusable
            return None, RateDetails.of(rate, today)

    def opening_rate(opening: Transaction) -> RateDetails | None:
        rates = [rate for rate in recorded_rates(opening) if base in rate.pair]
        return RateDetails.of(rates[0], opening.txn_date) if rates else None

    def details(account: Account, opening: Transaction, opening_balance: int, used: bool) -> AccountDetails:
        balance = balances[account.ledger_account_id]
        worth, is_at_cost, has_old_price = in_securities.get(account.id, (0, False, False))
        value = None if worth is None else balance.today + worth
        base_balance, base_rate = (None, None) if value is None else today_in_base(account.currency_code, value)
        return AccountDetails(
            id=account.id, version=account.version, name=account.name,
            account_type_id=account.account_type_id, account_subtype_id=account.account_subtype_id,
            currency_code=account.currency_code, opening_date=opening.txn_date,
            opening_balance=to_text(opening_balance), opening_rate=opening_rate(opening),
            institution=account.institution, reference=account.reference, comments=account.comments,
            is_favorite=account.is_favorite, is_archived=account.is_archived,
            balance=to_text(balance.today), base_balance=base_balance, base_rate=base_rate, has_entries=used,
            projected_balance=to_text(balance.projected) if balance.until else None, projected_date=balance.until,
            securities_value=to_text(worth) if worth is not None and account.id in in_securities else None,
            value=None if value is None else to_text(value), is_at_cost=is_at_cost, has_old_price=has_old_price,
            linked_account_id=account.linked_account_id, cost_method=cast("UsualMethod | None", account.cost_method),
            valued_on=valued_by_hand.get(account.id),
            value_state=state_of(valued_by_hand[account.id], today, preferences.old_valuation_months)
            if account.id in valued_by_hand else None,
        )  # fmt: skip

    return [details(*row) for row in session.execute(query)]


def _type_for(session: Session, fields: AccountFields, own: Account | None) -> AccountType:
    """A hidden type, subtype or currency is accepted only if the account already has it."""
    type_ = session.get(AccountType, fields.account_type_id)
    if type_ is None or not (type_.is_active or (own and own.account_type_id == type_.id)):
        raise Problem("type_unavailable", "Choose another account type.", status=409, field="account_type_id")
    if fields.account_subtype_id is not None:
        subtype = session.get(AccountSubtype, fields.account_subtype_id)
        if (
            subtype is None
            or subtype.account_type_id != type_.id
            or not (subtype.is_active or (own and own.account_subtype_id == subtype.id))
        ):
            raise Problem("subtype_unavailable", "Choose another subtype.", status=409, field="account_subtype_id")
    currency = session.get(Currency, fields.currency_code)
    if currency is None or not (currency.is_active or (own and own.currency_code == currency.code)):
        raise Problem("currency_unavailable", "Choose another currency.", status=409, field="currency_code")
    return type_


def _require_free_name(session: Session, name: str, own_id: int = 0) -> None:
    others = select(Account.name, Account.is_archived).where(Account.id != own_id)
    require_free_name(session, name, "an account", others, "It is archived. You can reactivate it.")


def _open_ledgers(session: Session, type_: AccountType, currency: str) -> tuple[int, int | None]:
    own = open_ledger_account(session, type_.ledger_class, "account", currency).id
    if type_.behavior != "investment":
        return own, None
    return own, open_ledger_account(session, "asset", "holdings").id


def _opening_entry(
    session: Session, ledger_account_id: int, fields: AccountFields, earlier: Transaction | None = None
) -> Entry:
    amount, currency = to_minor(fields.opening_balance), fields.currency_code
    lines, rates = valued(
        session, fields.opening_date, Line(ledger_account_id, currency, amount),
        [Side(Line(opening_balances_account(session).id, currency, -amount), -amount)],
        typed_rate=None if fields.opening_rate is None else to_rate(fields.opening_rate), typed_for=currency,
        earlier=earlier,
    )  # fmt: skip
    return Entry(kind="opening_balance", date=fields.opening_date, lines=lines, rates=rates)


def _set_details(account: Account, fields: AccountFields) -> None:
    account.name = fields.name
    account.account_type_id = fields.account_type_id
    account.account_subtype_id = fields.account_subtype_id
    account.institution = fields.institution
    account.reference = fields.reference
    account.comments = fields.comments
    account.is_favorite = fields.is_favorite
    account.is_archived = fields.is_archived


def _set_ledgers(session: Session, account: Account, fields: AccountFields, ledgers: tuple[int, int | None]) -> None:
    account.currency_code = fields.currency_code
    account.ledger_account_id, account.holdings_ledger_id = ledgers
    is_investment = account.holdings_ledger_id is not None
    account.cost_method = fields.cost_method if is_investment else None
    linked = fields.linked_account_id if is_investment else None
    if linked is not None and linked != account.linked_account_id:
        other = session.get(Account, linked)
        if other is None or other.id == account.id or _behavior(session, other) != "standard":
            advice = "It can be a bank account, for example."
            raise Problem(
                "account_unavailable", "Choose another account.", advice, status=409, field="linked_account_id"
            )
    account.linked_account_id = linked
    account.cash_mode = ("internal" if linked is None else "linked") if is_investment else None


def _behavior(session: Session, account: Account) -> str:
    return session.get_one(AccountType, account.account_type_id).behavior


def _require_no_cash(session: Session, account: Account) -> None:
    """Otherwise the money would be in a place where the user no longer sees it."""
    if account.linked_account_id is None:
        return
    cash = select(func.sum(Posting.amount_minor)).join(Transaction)
    own = Posting.ledger_account_id == account.ledger_account_id, Transaction.deleted_at.is_(None)
    if left := session.scalar(cash.where(*own)):
        title = f"This account still has {to_text(left)} {account.currency_code} of its own cash."
        advice = "Transfer it to the linked account first, so that the cash balance is zero."
        raise Problem("cash_left", title, advice, status=409, field="linked_account_id")


def create_account(session: Session, fields: AccountFields) -> int:
    _require_free_name(session, fields.name)
    type_ = _type_for(session, fields, None)
    ledgers = _open_ledgers(session, type_, fields.currency_code)
    opening = post(session, _opening_entry(session, ledgers[0], fields), f"opening-{uuid.uuid4()}")
    account = Account(opening_transaction_id=opening.id)
    _set_details(account, fields)
    _set_ledgers(session, account, fields, ledgers)
    session.add(account)
    session.flush()
    _require_no_cash(session, account)
    return account.id


def _other_entries(account: Account) -> list[ColumnElement[bool]]:
    """Conditions for every transaction of the account except its opening balance."""
    return [
        belongs_to(account),
        Transaction.id != account.opening_transaction_id,
    ]


def change_account(session: Session, account_id: int, fields: AccountChange) -> None:
    account = find(session, Account, account_id, fields.version)
    _require_free_name(session, fields.name, account.id)
    old_type = session.get_one(AccountType, account.account_type_id)
    new_type = _type_for(session, fields, account)
    new_kind = (new_type.ledger_class, new_type.behavior) != (old_type.ledger_class, old_type.behavior)
    new_currency = fields.currency_code != account.currency_code

    first_entry = session.scalar(select(func.min(Transaction.txn_date)).where(*_other_entries(account)))
    if first_entry is not None:
        fixed = "because the account already has entries."
        if new_currency:
            raise Problem("currency_fixed", f"The currency is fixed, {fixed}", status=409, field="currency_code")
        if new_kind:
            title = f"The type can only be changed to a similar one, {fixed}"
            raise Problem("type_fixed", title, status=409, field="account_type_id")
        if first_entry < fields.opening_date:
            title = f"The first entry of this account is on {first_entry:%d/%m/%Y}."
            advice = "The opening date cannot be later."
            raise Problem("opening_date_too_late", title, advice, status=409, field="opening_date")
    if new_currency and (planned := describe_schedules(session, account_id=account.id)):
        title = "The currency is fixed, because a recurring transaction needs the account."
        raise Problem("currency_fixed", title, status=409, details=planned, field="currency_code")

    old_ledgers = (account.ledger_account_id, account.holdings_ledger_id)
    ledgers = _open_ledgers(session, new_type, fields.currency_code) if new_kind or new_currency else old_ledgers
    opening = session.get_one(Transaction, account.opening_transaction_id)
    change(session, opening, _opening_entry(session, ledgers[0], fields, None if new_currency else opening))
    _set_details(account, fields)
    _set_ledgers(session, account, fields, ledgers)
    mark_changed(account)
    session.flush()
    _require_no_cash(session, account)
    if ledgers != old_ledgers:
        _close_ledgers(session, old_ledgers)


def _close_ledgers(session: Session, ledgers: tuple[int, int | None]) -> None:
    for ledger in ledgers:
        if ledger is not None:
            close_ledger_account(session, ledger)


def delete_account(session: Session, account_id: int, version: int) -> None:
    """Only an account that was never used can be deleted, together with its opening balance."""
    account = find(session, Account, account_id, version)
    uses = describe_transactions(session, *_other_entries(account))
    linked = session.scalars(select(Account.name).where(Account.linked_account_id == account.id))
    uses += [f"The account {quoted(name)}, which keeps its cash here" for name in linked]
    uses += describe_schedules(session, account_id=account.id)
    if uses:
        title = f"{quoted(account.name)} cannot be deleted, because it is in use."
        raise in_use(title, uses, "You can archive it instead. Then it is hidden, and nothing is lost.")
    # Statements and files without any entry have nothing to say without their account.
    session.execute(delete(ImportBatch).where(ImportBatch.account_id == account.id))
    session.execute(delete(Reconciliation).where(Reconciliation.account_id == account.id))
    opening, ledgers = account.opening_transaction_id, (account.ledger_account_id, account.holdings_ledger_id)
    session.delete(account)
    session.flush()
    erase(session, session.get_one(Transaction, opening))
    _close_ledgers(session, ledgers)
