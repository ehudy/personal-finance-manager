"""Assets that are valued by hand, such as a pension fund

What the table is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0007"
down_revision = "0006"

STRUCTURE = (
    """
    CREATE TABLE asset_valuations (
      transaction_id  INTEGER PRIMARY KEY NOT NULL,
      account_id      INTEGER NOT NULL,
      value_minor     INTEGER NOT NULL,
      CONSTRAINT fk_asset_valuations_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_asset_valuations_account FOREIGN KEY (account_id) REFERENCES accounts (id)
    ) STRICT
    """,
    "CREATE INDEX ix_asset_valuations_account ON asset_valuations (account_id)",
    # The internal account of docs/ACCOUNTING_RULES.md, section 3. Growth is no income.
    """
    INSERT INTO ledger_accounts (ledger_class, role, system_code, created_at)
    VALUES ('equity', 'system', 'valuation_changes', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    """,
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
