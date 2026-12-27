"""Reconciliation with statements, and statements that are read from a file

What the tables are for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0008"
down_revision = "0007"

STRUCTURE = (
    """
    CREATE TABLE reconciliations (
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
      CONSTRAINT fk_reconciliations_account FOREIGN KEY (account_id) REFERENCES accounts (id),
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
    """,
    """
    CREATE UNIQUE INDEX uq_reconciliations_one_open
      ON reconciliations (account_id) WHERE status = 'in_progress'
    """,
    "CREATE INDEX ix_reconciliations_account ON reconciliations (account_id, statement_end)",
    """
    CREATE TABLE reconciliation_items (
      id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      reconciliation_id  INTEGER NOT NULL,
      posting_id         INTEGER,
      amount_minor       INTEGER NOT NULL,
      txn_date           TEXT NOT NULL,
      description        TEXT NOT NULL,
      CONSTRAINT fk_reconciliation_items_reconciliation
        FOREIGN KEY (reconciliation_id) REFERENCES reconciliations (id) ON DELETE CASCADE,
      CONSTRAINT fk_reconciliation_items_posting
        FOREIGN KEY (posting_id) REFERENCES postings (id) ON DELETE SET NULL,
      CONSTRAINT uq_reconciliation_items_posting UNIQUE (posting_id)
    ) STRICT
    """,
    "CREATE INDEX ix_reconciliation_items_reconciliation ON reconciliation_items (reconciliation_id)",
    """
    CREATE TABLE import_mappings (
      id           INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name         TEXT NOT NULL COLLATE NOCASE,
      config_json  TEXT NOT NULL,
      created_at   TEXT NOT NULL,
      updated_at   TEXT NOT NULL,
      CONSTRAINT ck_import_mappings_json CHECK (json_valid(config_json)),
      CONSTRAINT uq_import_mappings_name UNIQUE (name)
    ) STRICT
    """,
    """
    CREATE TABLE import_batches (
      id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      purpose            TEXT NOT NULL,
      file_format        TEXT NOT NULL,
      file_name          TEXT NOT NULL,
      file_sha256        TEXT NOT NULL,
      account_id         INTEGER,
      reconciliation_id  INTEGER,
      mapping_id         INTEGER,
      status             TEXT NOT NULL,
      created_at         TEXT NOT NULL,
      committed_at       TEXT,
      CONSTRAINT fk_import_batches_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT fk_import_batches_reconciliation
        FOREIGN KEY (reconciliation_id) REFERENCES reconciliations (id) ON DELETE SET NULL,
      CONSTRAINT fk_import_batches_mapping
        FOREIGN KEY (mapping_id) REFERENCES import_mappings (id) ON DELETE SET NULL,
      CONSTRAINT ck_import_batches_purpose CHECK (purpose IN ('statement', 'migration')),
      CONSTRAINT ck_import_batches_format CHECK (file_format IN ('csv', 'xlsx', 'xls', 'qif')),
      CONSTRAINT ck_import_batches_status CHECK (status IN ('preview', 'committed', 'undone'))
    ) STRICT
    """,
    "CREATE INDEX ix_import_batches_file ON import_batches (file_sha256)",
    """
    CREATE TABLE import_rows (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      batch_id       INTEGER NOT NULL,
      row_no         INTEGER NOT NULL,
      raw_json       TEXT NOT NULL,
      txn_date       TEXT,
      amount_minor   INTEGER,
      currency_code  TEXT,
      reference      TEXT,
      description    TEXT,
      fingerprint    TEXT,
      status         TEXT NOT NULL,
      error_text     TEXT,
      posting_id     INTEGER,
      CONSTRAINT fk_import_rows_batch FOREIGN KEY (batch_id) REFERENCES import_batches (id) ON DELETE CASCADE,
      CONSTRAINT fk_import_rows_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT fk_import_rows_posting FOREIGN KEY (posting_id) REFERENCES postings (id) ON DELETE SET NULL,
      CONSTRAINT ck_import_rows_json CHECK (json_valid(raw_json)),
      CONSTRAINT ck_import_rows_status
        CHECK (status IN ('new', 'matched', 'created', 'ignored', 'error')),
      CONSTRAINT uq_import_rows_row UNIQUE (batch_id, row_no)
    ) STRICT
    """,
    "CREATE INDEX ix_import_rows_fingerprint ON import_rows (fingerprint)",
    "CREATE INDEX ix_import_rows_posting ON import_rows (posting_id)",
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
