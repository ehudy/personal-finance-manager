"""A commission that another account pays, perhaps in another currency, and securities without fractions

What the columns are for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

from pfm.db.rebuild import rebuild_table

revision = "0013"
down_revision = "0012"

SECURITIES = """
    CREATE TABLE {table} (
      id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name               TEXT NOT NULL COLLATE NOCASE,
      symbol             TEXT COLLATE NOCASE,
      exchange           TEXT COLLATE NOCASE,
      currency_code      TEXT NOT NULL,
      security_type      TEXT NOT NULL,
      quote_divisor      INTEGER NOT NULL DEFAULT 1,
      notes              TEXT,
      is_active          INTEGER NOT NULL DEFAULT 1,
      version            INTEGER NOT NULL DEFAULT 1,
      created_at         TEXT NOT NULL,
      updated_at         TEXT NOT NULL,
      whole_shares_only  INTEGER NOT NULL DEFAULT 0,
      CONSTRAINT fk_securities_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT ck_securities_type
        CHECK (security_type IN ('stock', 'bond', 'etf', 'mutual_fund', 'other')),
      CONSTRAINT ck_securities_quote_divisor CHECK (quote_divisor IN (1, 100)),
      CONSTRAINT ck_securities_is_active CHECK (is_active IN (0, 1)),
      CONSTRAINT ck_securities_whole_shares_only CHECK (whole_shares_only IN (0, 1)),
      CONSTRAINT uq_securities_name UNIQUE (name)
    ) STRICT
"""
SECURITY_TRANSACTIONS = """
    CREATE TABLE {table} (
      transaction_id      INTEGER PRIMARY KEY NOT NULL,
      account_id          INTEGER,
      security_id         INTEGER,
      to_account_id       INTEGER,
      quantity_e8         INTEGER,
      price_e8            INTEGER,
      gross_minor         INTEGER,
      commission_minor    INTEGER NOT NULL DEFAULT 0,
      tax_withheld_minor  INTEGER NOT NULL DEFAULT 0,
      cost_method         TEXT,
      acquired_on         TEXT,
      split_new           INTEGER,
      split_old           INTEGER,
      fee_account_id      INTEGER,
      fee_minor           INTEGER,
      CONSTRAINT fk_security_transactions_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_security_transactions_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT fk_security_transactions_to FOREIGN KEY (to_account_id) REFERENCES accounts (id),
      CONSTRAINT fk_security_transactions_security FOREIGN KEY (security_id) REFERENCES securities (id),
      CONSTRAINT fk_security_transactions_fee FOREIGN KEY (fee_account_id) REFERENCES accounts (id),
      CONSTRAINT ck_security_transactions_positive CHECK (
        coalesce(quantity_e8, 1) > 0 AND coalesce(price_e8, 0) >= 0 AND coalesce(gross_minor, 0) >= 0
        AND commission_minor >= 0 AND tax_withheld_minor >= 0),
      CONSTRAINT ck_security_transactions_method
        CHECK (cost_method IN ('fifo', 'lifo', 'average', 'specific')),
      CONSTRAINT ck_security_transactions_acquired
        CHECK (acquired_on IS NULL OR acquired_on IS strftime('%Y-%m-%d', acquired_on)),
      CONSTRAINT ck_security_transactions_split CHECK (
        (split_new IS NULL) = (split_old IS NULL)
        AND coalesce(split_new, 1) > 0 AND coalesce(split_old, 1) > 0),
      CONSTRAINT ck_security_transactions_to
        CHECK (to_account_id IS NULL OR (account_id IS NOT NULL AND to_account_id <> account_id)),
      CONSTRAINT ck_security_transactions_fee
        CHECK ((fee_account_id IS NULL) = (fee_minor IS NULL) AND coalesce(fee_minor, 1) > 0)
    ) STRICT
"""


def upgrade() -> None:
    rebuild_table(op.get_bind(), "securities", SECURITIES)
    rebuild_table(op.get_bind(), "security_transactions", SECURITY_TRANSACTIONS)
