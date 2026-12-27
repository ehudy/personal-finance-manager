"""Which budgets need a category, before it is deleted."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm.db.models import Budget, BudgetLine


def describe_budgets(session: Session, category_id: int) -> list[str]:
    years = select(Budget.budget_year).join(BudgetLine).where(BudgetLine.category_id == category_id)
    return [f"The budget for {year}" for year in session.scalars(years.order_by(Budget.budget_year))]
