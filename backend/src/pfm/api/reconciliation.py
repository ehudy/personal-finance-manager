"""The addresses for statements of the bank and what the user ticks on them."""

from fastapi import APIRouter

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.fields import RecordId
from pfm.reconciliation import statements

router = APIRouter()


@router.get("/reconciliations")
def list_states(context: InContext) -> list[statements.AccountState]:
    """Every account that can be reconciled, and how far the user is."""
    with context.database.read() as session:
        return statements.list_states(session)


@router.get("/accounts/{account_id}/reconciliations")
def list_statements(account_id: RecordId, context: InContext) -> statements.AccountStatements:
    with context.database.read() as session:
        return statements.list_statements(session, account_id)


@router.post("/accounts/{account_id}/reconciliations", status_code=201)
def begin_statement(account_id: RecordId, fields: statements.StatementFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=statements.begin_statement(session, account_id, fields))


@router.get("/reconciliations/{number}")
def read_statement(number: RecordId, context: InContext) -> statements.Statement:
    with context.database.read() as session:
        return statements.read_statement(session, number)


@router.put("/reconciliations/{number}", status_code=204)
def change_statement(number: RecordId, fields: statements.StatementFields, context: InContext) -> None:
    with context.database.write() as session:
        statements.change_statement(session, number, fields)


@router.delete("/reconciliations/{number}", status_code=204)
def delete_statement(number: RecordId, context: InContext) -> None:
    """Only one that is not completed. The entries stay ticked."""
    with context.database.write() as session:
        statements.delete_statement(session, number)


@router.put("/reconciliations/{number}/ticks", status_code=204)
def tick_entries(number: RecordId, ticks: statements.Ticks, context: InContext) -> None:
    with context.database.write() as session:
        statements.tick_entries(session, number, ticks)


@router.post("/reconciliations/{number}/complete", status_code=204)
def complete_statement(number: RecordId, seen: statements.Completion, context: InContext) -> None:
    with context.database.write() as session:
        statements.complete_statement(session, number, seen)


@router.post("/reconciliations/{number}/confirm", status_code=204)
def confirm_review(number: RecordId, seen: statements.Completion, context: InContext) -> None:
    """The user has looked at the entries that have changed since it was completed."""
    with context.database.write() as session:
        statements.confirm_review(session, number, seen)


@router.post("/reconciliations/{number}/reopen", status_code=204)
def reopen_statement(number: RecordId, context: InContext) -> None:
    with context.database.write() as session:
        statements.reopen_statement(session, number)
