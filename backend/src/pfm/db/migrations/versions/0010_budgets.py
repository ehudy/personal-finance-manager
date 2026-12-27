"""Budgets

What the tables are for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0010"
down_revision = "0009"

STRUCTURE = (
    """
    CREATE TABLE budgets (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      budget_year    INTEGER NOT NULL,
      currency_code  TEXT NOT NULL,
      alert_percent  INTEGER NOT NULL DEFAULT 90,
      version        INTEGER NOT NULL DEFAULT 1,
      created_at     TEXT NOT NULL,
      updated_at     TEXT NOT NULL,
      CONSTRAINT fk_budgets_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT ck_budgets_year CHECK (budget_year BETWEEN 1900 AND 2199),
      CONSTRAINT ck_budgets_alert CHECK (alert_percent BETWEEN 1 AND 100),
      CONSTRAINT uq_budgets_year UNIQUE (budget_year)
    ) STRICT
    """,
    """
    CREATE TABLE budget_lines (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      budget_id      INTEGER NOT NULL,
      category_id    INTEGER,
      period_unit    TEXT NOT NULL,
      carry_forward  INTEGER NOT NULL DEFAULT 0,
      version        INTEGER NOT NULL DEFAULT 1,
      created_at     TEXT NOT NULL,
      updated_at     TEXT NOT NULL,
      CONSTRAINT fk_budget_lines_budget FOREIGN KEY (budget_id) REFERENCES budgets (id) ON DELETE CASCADE,
      CONSTRAINT fk_budget_lines_category FOREIGN KEY (category_id) REFERENCES categories (id),
      CONSTRAINT ck_budget_lines_period CHECK (period_unit IN ('month', 'quarter', 'year')),
      CONSTRAINT ck_budget_lines_carry CHECK (carry_forward IN (0, 1))
    ) STRICT
    """,
    "CREATE UNIQUE INDEX uq_budget_lines_category ON budget_lines (budget_id, coalesce(category_id, 0))",
    """
    CREATE TABLE budget_amounts (
      budget_line_id  INTEGER NOT NULL,
      period_no       INTEGER NOT NULL,
      amount_minor    INTEGER NOT NULL,
      CONSTRAINT pk_budget_amounts PRIMARY KEY (budget_line_id, period_no),
      CONSTRAINT fk_budget_amounts_line
        FOREIGN KEY (budget_line_id) REFERENCES budget_lines (id) ON DELETE CASCADE,
      CONSTRAINT ck_budget_amounts_period CHECK (period_no BETWEEN 1 AND 12),
      CONSTRAINT ck_budget_amounts_amount CHECK (amount_minor >= 0)
    ) STRICT
    """,
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
