"""Investments: securities, their transactions, purchase lots and prices

What each table is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0006"
down_revision = "0005"

STRUCTURE = (
    """
    CREATE TABLE securities (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name           TEXT NOT NULL COLLATE NOCASE,
      symbol         TEXT COLLATE NOCASE,
      exchange       TEXT COLLATE NOCASE,
      currency_code  TEXT NOT NULL,
      security_type  TEXT NOT NULL,
      quote_divisor  INTEGER NOT NULL DEFAULT 1,
      notes          TEXT,
      is_active      INTEGER NOT NULL DEFAULT 1,
      version        INTEGER NOT NULL DEFAULT 1,
      created_at     TEXT NOT NULL,
      updated_at     TEXT NOT NULL,
      CONSTRAINT fk_securities_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT ck_securities_type
        CHECK (security_type IN ('stock', 'bond', 'etf', 'mutual_fund', 'other')),
      CONSTRAINT ck_securities_quote_divisor CHECK (quote_divisor IN (1, 100)),
      CONSTRAINT ck_securities_is_active CHECK (is_active IN (0, 1)),
      CONSTRAINT uq_securities_name UNIQUE (name)
    ) STRICT
    """,
    """
    CREATE UNIQUE INDEX uq_securities_symbol
      ON securities (symbol, coalesce(exchange, '')) WHERE symbol IS NOT NULL
    """,
    """
    CREATE TABLE security_transactions (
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
      CONSTRAINT fk_security_transactions_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_security_transactions_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT fk_security_transactions_to FOREIGN KEY (to_account_id) REFERENCES accounts (id),
      CONSTRAINT fk_security_transactions_security FOREIGN KEY (security_id) REFERENCES securities (id),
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
        CHECK (to_account_id IS NULL OR (account_id IS NOT NULL AND to_account_id <> account_id))
    ) STRICT
    """,
    "CREATE INDEX ix_security_transactions_holding ON security_transactions (account_id, security_id)",
    "CREATE INDEX ix_security_transactions_security ON security_transactions (security_id)",
    """
    CREATE TABLE security_lots (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      account_id     INTEGER NOT NULL,
      security_id    INTEGER NOT NULL,
      acquired_on    TEXT NOT NULL,
      opened_by_id   INTEGER NOT NULL,
      source_lot_id  INTEGER,
      CONSTRAINT fk_security_lots_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT fk_security_lots_security FOREIGN KEY (security_id) REFERENCES securities (id),
      CONSTRAINT fk_security_lots_opened_by
        FOREIGN KEY (opened_by_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_security_lots_source
        FOREIGN KEY (source_lot_id) REFERENCES security_lots (id) ON DELETE CASCADE,
      CONSTRAINT ck_security_lots_acquired CHECK (acquired_on IS strftime('%Y-%m-%d', acquired_on))
    ) STRICT
    """,
    "CREATE INDEX ix_security_lots_holding ON security_lots (account_id, security_id, acquired_on)",
    "CREATE INDEX ix_security_lots_security ON security_lots (security_id)",
    "CREATE UNIQUE INDEX uq_security_lots_origin ON security_lots (opened_by_id, coalesce(source_lot_id, 0))",
    "CREATE INDEX ix_security_lots_source ON security_lots (source_lot_id)",
    """
    CREATE TABLE lot_movements (
      id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      lot_id          INTEGER NOT NULL,
      transaction_id  INTEGER NOT NULL,
      kind            TEXT NOT NULL,
      quantity_e8     INTEGER NOT NULL,
      cost_minor      INTEGER NOT NULL,
      proceeds_minor  INTEGER,
      CONSTRAINT fk_lot_movements_lot FOREIGN KEY (lot_id) REFERENCES security_lots (id) ON DELETE CASCADE,
      CONSTRAINT fk_lot_movements_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT ck_lot_movements_kind CHECK (
        (kind IN ('open', 'transfer_in')            AND quantity_e8 > 0 AND cost_minor >= 0) OR
        (kind IN ('sell', 'remove', 'transfer_out') AND quantity_e8 < 0 AND cost_minor <= 0) OR
        (kind = 'split'                             AND cost_minor = 0) OR
        (kind = 'relevel'                           AND quantity_e8 = 0)),
      CONSTRAINT ck_lot_movements_proceeds CHECK ((kind = 'sell') = (proceeds_minor IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX ix_lot_movements_lot ON lot_movements (lot_id)",
    "CREATE INDEX ix_lot_movements_transaction ON lot_movements (transaction_id)",
    """
    CREATE TABLE security_prices (
      id           INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      security_id  INTEGER NOT NULL,
      price_date   TEXT NOT NULL,
      price_e8     INTEGER NOT NULL,
      source       TEXT NOT NULL,
      updated_at   TEXT NOT NULL,
      CONSTRAINT fk_security_prices_security
        FOREIGN KEY (security_id) REFERENCES securities (id) ON DELETE CASCADE,
      CONSTRAINT ck_security_prices_price CHECK (price_e8 >= 0),
      CONSTRAINT ck_security_prices_source CHECK (source IN ('manual', 'trade', 'import')),
      CONSTRAINT ck_security_prices_date CHECK (price_date IS strftime('%Y-%m-%d', price_date)),
      CONSTRAINT uq_security_prices_day UNIQUE (security_id, price_date)
    ) STRICT
    """,
    # The internal accounts of docs/ACCOUNTING_RULES.md, section 3.
    """
    INSERT INTO ledger_accounts (ledger_class, role, system_code, created_at)
    SELECT column1, 'system', column2, strftime('%Y-%m-%dT%H:%M:%SZ', 'now') FROM (VALUES
      ('income', 'realized_gains'), ('income', 'dividends'), ('expense', 'tax_withheld'), ('equity', 'share_movements'))
    """,
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
