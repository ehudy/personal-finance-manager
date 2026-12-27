"""The register: entries that were typed but not saved, and the columns of each account

What each table is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0003"
down_revision = "0002"

STRUCTURE = (
    """
    CREATE TABLE register_preferences (
      account_id   INTEGER PRIMARY KEY NOT NULL,
      layout_json  TEXT NOT NULL,
      updated_at   TEXT NOT NULL,
      CONSTRAINT fk_register_preferences_account
        FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
      CONSTRAINT ck_register_preferences_json CHECK (json_valid(layout_json))
    ) STRICT
    """,
    """
    CREATE TABLE drafts (
      id              TEXT PRIMARY KEY NOT NULL,
      account_id      INTEGER NOT NULL,
      transaction_id  INTEGER,
      content_json    TEXT NOT NULL,
      created_at      TEXT NOT NULL,
      updated_at      TEXT NOT NULL,
      CONSTRAINT fk_drafts_account FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
      CONSTRAINT fk_drafts_transaction FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT ck_drafts_json CHECK (json_valid(content_json))
    ) STRICT
    """,
    # With the reference and the comment of the transaction, so that a register reads each transaction only once.
    "DROP VIEW active_postings",
    """
    CREATE VIEW active_postings AS
      SELECT p.id, p.transaction_id, p.line_no, p.ledger_account_id, p.currency_code,
             p.amount_minor, p.base_amount_minor, p.memo, p.clear_status,
             t.txn_date, t.day_seq, t.kind, t.payee_id, t.reference, t.memo AS transaction_memo
      FROM postings p
      JOIN transactions t ON t.id = p.transaction_id
      WHERE t.is_posted = 1 AND t.deleted_at IS NULL
    """,
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
