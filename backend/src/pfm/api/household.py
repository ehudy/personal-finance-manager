"""The addresses for accounts, account types, categories and payees.

Everything is saved before the answer is sent, so an answer without a problem means that it is on the disk.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from pfm import accounts, categories, payees
from pfm.api.context import InContext
from pfm.db.models import Currency
from pfm.fields import CalendarDate, RecordId

router = APIRouter()


class Saved(BaseModel):
    id: int


class Merged(BaseModel):
    moved_transactions: int


class CurrencyDetails(BaseModel):
    code: str
    name: str
    symbol: str


@router.get("/currencies")
def list_currencies(context: InContext) -> list[CurrencyDetails]:
    with context.database.read() as session:
        query = select(Currency).where(Currency.is_active).order_by(Currency.sort_order)
        return [CurrencyDetails(code=c.code, name=c.name, symbol=c.symbol) for c in session.scalars(query)]


@router.get("/accounts")
def list_accounts(context: InContext) -> list[accounts.AccountDetails]:
    """All accounts with their balances, including the archived ones."""
    with context.database.read() as session:
        return accounts.list_accounts(session)


@router.post("/accounts", status_code=201)
def create_account(fields: accounts.AccountFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=accounts.create_account(session, fields))


@router.put("/accounts/{account_id}", status_code=204)
def change_account(account_id: RecordId, change: accounts.AccountChange, context: InContext) -> None:
    with context.database.write() as session:
        accounts.change_account(session, account_id, change)


@router.get("/accounts/{account_id}/valuations")
def list_valuations(account_id: RecordId, context: InContext) -> accounts.Valuations:
    """The stated values of an account that is valued by hand, and the periods without a reliable one."""
    with context.database.read() as session:
        return accounts.list_valuations(session, account_id)


@router.get("/accounts/{account_id}/valuations/expected")
def expected_value(
    account_id: RecordId, day: CalendarDate, context: InContext, without: RecordId | None = None
) -> accounts.Expected:  # fmt: skip
    """What the account would have on a day, without the valuation that is being changed."""
    with context.database.read() as session:
        return accounts.expected(session, account_id, day, without)


@router.post("/accounts/{account_id}/valuations", status_code=201)
def create_valuation(account_id: RecordId, fields: accounts.NewValuation, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=accounts.create_valuation(session, account_id, fields))


@router.put("/valuations/{transaction_id}", status_code=204)
def change_valuation(transaction_id: RecordId, change: accounts.ValuationChange, context: InContext) -> None:
    with context.database.write() as session:
        accounts.change_valuation(session, transaction_id, change)


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        accounts.delete_account(session, account_id, version)


@router.get("/account-types")
def list_account_types(context: InContext) -> list[accounts.AccountTypeDetails]:
    with context.database.read() as session:
        return accounts.list_account_types(session)


@router.post("/account-types", status_code=201)
def create_account_type(fields: accounts.TypeFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=accounts.create_account_type(session, fields))


@router.put("/account-types/{type_id}", status_code=204)
def change_account_type(type_id: RecordId, change: accounts.TypeChange, context: InContext) -> None:
    with context.database.write() as session:
        accounts.change_account_type(session, type_id, change)


@router.delete("/account-types/{type_id}", status_code=204)
def delete_account_type(type_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        accounts.delete_account_type(session, type_id, version)


@router.post("/account-types/{type_id}/subtypes", status_code=201)
def create_subtype(type_id: RecordId, fields: accounts.SubtypeFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=accounts.create_subtype(session, type_id, fields))


@router.put("/account-subtypes/{subtype_id}", status_code=204)
def change_subtype(subtype_id: RecordId, change: accounts.SubtypeChange, context: InContext) -> None:
    with context.database.write() as session:
        accounts.change_subtype(session, subtype_id, change)


@router.delete("/account-subtypes/{subtype_id}", status_code=204)
def delete_subtype(subtype_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        accounts.delete_subtype(session, subtype_id, version)


@router.get("/categories")
def list_categories(context: InContext) -> list[categories.CategoryDetails]:
    with context.database.read() as session:
        return categories.list_categories(session)


@router.post("/categories", status_code=201)
def create_category(fields: categories.CategoryFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=categories.create_category(session, fields))


@router.put("/categories/{category_id}", status_code=204)
def change_category(category_id: RecordId, change: categories.CategoryChange, context: InContext) -> None:
    with context.database.write() as session:
        categories.change_category(session, category_id, change)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        categories.delete_category(session, category_id, version)


@router.get("/payees")
def list_payees(context: InContext) -> list[payees.PayeeDetails]:
    with context.database.read() as session:
        return payees.list_payees(session)


@router.post("/payees", status_code=201)
def create_payee(fields: payees.PayeeFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=payees.create_payee(session, fields))


@router.put("/payees/{payee_id}", status_code=204)
def change_payee(payee_id: RecordId, change: payees.PayeeChange, context: InContext) -> None:
    with context.database.write() as session:
        payees.change_payee(session, payee_id, change)


@router.delete("/payees/{payee_id}", status_code=204)
def delete_payee(payee_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        payees.delete_payee(session, payee_id, version)


@router.post("/payees/{payee_id}/merge")
def merge_payees(payee_id: RecordId, merge: payees.MergeFields, context: InContext) -> Merged:
    with context.database.write() as session:
        return Merged(moved_transactions=payees.merge_payees(session, payee_id, merge))


@router.delete("/payee-aliases/{alias_id}", status_code=204)
def delete_alias(alias_id: RecordId, context: InContext) -> None:
    with context.database.write() as session:
        payees.delete_alias(session, alias_id)
