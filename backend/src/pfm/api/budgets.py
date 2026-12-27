"""The addresses for budgets, and for the entries behind a sum."""

from datetime import date

from fastapi import APIRouter

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.budgets import budgets
from pfm.fields import Fields, RecordId

router = APIRouter()


class Copying(Fields):
    source_year: budgets.Year


class Copied(Fields):
    count: int


@router.get("/budgets")
def list_budgets(context: InContext) -> list[budgets.BudgetYear]:
    with context.database.read() as session:
        return budgets.list_budgets(session)


@router.get("/budgets/{year}")
def read_budget(year: budgets.Year, context: InContext) -> budgets.BudgetState:
    """What was planned and spent in a year. The spending is also there without a budget."""
    with context.database.read() as session:
        return budgets.read_budget(session, year, date.today())  # noqa: DTZ011 - the day of this computer


@router.put("/budgets/{year}", status_code=204)
def change_budget(year: budgets.Year, fields: budgets.BudgetChange, context: InContext) -> None:
    with context.database.write() as session:
        budgets.change_budget(session, year, fields)


@router.delete("/budgets/{year}", status_code=204)
def delete_budget(year: budgets.Year, version: int, context: InContext) -> None:
    with context.database.write() as session:
        budgets.delete_budget(session, year, version)


@router.post("/budgets/{year}/copy", status_code=201)
def copy_budget(year: budgets.Year, fields: Copying, context: InContext) -> Copied:
    with context.database.write() as session:
        return Copied(count=budgets.copy_budget(session, year, fields.source_year))


@router.post("/budgets/{year}/lines", status_code=201)
def create_budget_line(year: budgets.Year, fields: budgets.BudgetLineFields, context: InContext) -> Saved:
    with context.database.write() as session:
        return Saved(id=budgets.create_line(session, year, fields))


@router.put("/budget-lines/{line_id}", status_code=204)
def change_budget_line(line_id: RecordId, fields: budgets.BudgetLineChange, context: InContext) -> None:
    with context.database.write() as session:
        budgets.change_line(session, line_id, fields)


@router.delete("/budget-lines/{line_id}", status_code=204)
def delete_budget_line(line_id: RecordId, version: int, context: InContext) -> None:
    with context.database.write() as session:
        budgets.delete_line(session, line_id, version)
