"""An entry that balances the difference of a statement, if the user wants one

What the column is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

from pfm.db.rebuild import rebuild_table

revision = "0012"
down_revision = "0011"

RECONCILIATIONS = """
    CREATE TABLE {table} (
      id                     INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      account_id             INTEGER NOT NULL,
      statement_start        TEXT NOT NULL,
      statement_end          TEXT NOT NULL,
      opening_balance_minor  INTEGER NOT NULL,
      closing_balance_minor  INTEGER NOT NULL,
      status                 TEXT NOT NULL,
      difference_minor       INTEGER,
      difference_note        TEXT,
      completed_at           TEXT,
      created_at             TEXT NOT NULL,
      updated_at             TEXT NOT NULL,
      adjustment_id          INTEGER,
      CONSTRAINT fk_reconciliations_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT fk_reconciliations_adjustment
        FOREIGN KEY (adjustment_id) REFERENCES transactions (id) ON DELETE SET NULL,
      CONSTRAINT ck_reconciliations_dates CHECK (
        statement_start IS strftime('%Y-%m-%d', statement_start)
        AND statement_end IS strftime('%Y-%m-%d', statement_end)
        AND statement_start <= statement_end),
      CONSTRAINT ck_reconciliations_status CHECK (status IN ('in_progress', 'completed', 'needs_review')),
      CONSTRAINT ck_reconciliations_completed CHECK (
        status = 'in_progress' OR (completed_at IS NOT NULL AND difference_minor IS NOT NULL)),
      CONSTRAINT ck_reconciliations_difference CHECK (
        status = 'in_progress' OR difference_minor = 0 OR length(trim(coalesce(difference_note, ''))) > 0)
    ) STRICT
"""
STRUCTURE = (
    """
    CREATE UNIQUE INDEX uq_reconciliations_adjustment
      ON reconciliations (adjustment_id) WHERE adjustment_id IS NOT NULL
    """,
    # The internal account of docs/ACCOUNTING_RULES.md, section 3. An adjustment is neither income nor expense.
    """
    INSERT INTO ledger_accounts (ledger_class, role, system_code, created_at)
    VALUES ('equity', 'system', 'reconciliation_adjustments', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    """,
)


def upgrade() -> None:
    rebuild_table(op.get_bind(), "reconciliations", RECONCILIATIONS)
    for statement in STRUCTURE:
        op.execute(statement)
