"""Accounts, categories, payees, and the core of the ledger

What each table is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0002"
down_revision = "0001"

STRUCTURE = (
    """
    CREATE TABLE currencies (
      code          TEXT PRIMARY KEY NOT NULL,
      name          TEXT NOT NULL,
      symbol        TEXT NOT NULL,
      minor_digits  INTEGER NOT NULL,
      is_active     INTEGER NOT NULL DEFAULT 1,
      sort_order    INTEGER NOT NULL DEFAULT 0,
      CONSTRAINT ck_currencies_code CHECK (length(code) = 3 AND code = upper(code)),
      CONSTRAINT ck_currencies_minor_digits CHECK (minor_digits BETWEEN 0 AND 4),
      CONSTRAINT ck_currencies_is_active CHECK (is_active IN (0, 1))
    ) STRICT
    """,
    """
    CREATE TABLE ledger_accounts (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      ledger_class   TEXT NOT NULL,
      role           TEXT NOT NULL,
      currency_code  TEXT,
      system_code    TEXT,
      created_at     TEXT NOT NULL,
      CONSTRAINT fk_ledger_accounts_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT ck_ledger_accounts_class
        CHECK (ledger_class IN ('asset', 'liability', 'equity', 'income', 'expense')),
      CONSTRAINT ck_ledger_accounts_role
        CHECK (role IN ('account', 'holdings', 'category', 'system')),
      CONSTRAINT ck_ledger_accounts_currency
        CHECK ((role = 'account') = (currency_code IS NOT NULL)),
      CONSTRAINT ck_ledger_accounts_system
        CHECK ((role = 'system') = (system_code IS NOT NULL)),
      CONSTRAINT uq_ledger_accounts_system_code UNIQUE (system_code),
      CONSTRAINT uq_ledger_accounts_id_currency UNIQUE (id, currency_code)
    ) STRICT
    """,
    """
    CREATE TABLE account_types (
      id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name            TEXT NOT NULL COLLATE NOCASE,
      ledger_class    TEXT NOT NULL,
      behavior        TEXT NOT NULL,
      counts_as_cash  INTEGER NOT NULL DEFAULT 0,
      is_system       INTEGER NOT NULL DEFAULT 0,
      is_active       INTEGER NOT NULL DEFAULT 1,
      sort_order      INTEGER NOT NULL DEFAULT 0,
      version         INTEGER NOT NULL DEFAULT 1,
      created_at      TEXT NOT NULL,
      updated_at      TEXT NOT NULL,
      CONSTRAINT ck_account_types_class CHECK (ledger_class IN ('asset', 'liability')),
      CONSTRAINT ck_account_types_behavior CHECK (behavior IN ('standard', 'investment', 'valued')),
      CONSTRAINT ck_account_types_investment CHECK (behavior <> 'investment' OR ledger_class = 'asset'),
      CONSTRAINT ck_account_types_flags
        CHECK (counts_as_cash IN (0, 1) AND is_system IN (0, 1) AND is_active IN (0, 1)),
      CONSTRAINT uq_account_types_name UNIQUE (name)
    ) STRICT
    """,
    """
    CREATE TABLE account_subtypes (
      id               INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      account_type_id  INTEGER NOT NULL,
      name             TEXT NOT NULL COLLATE NOCASE,
      is_active        INTEGER NOT NULL DEFAULT 1,
      version          INTEGER NOT NULL DEFAULT 1,
      created_at       TEXT NOT NULL,
      updated_at       TEXT NOT NULL,
      CONSTRAINT fk_account_subtypes_type FOREIGN KEY (account_type_id) REFERENCES account_types (id),
      CONSTRAINT ck_account_subtypes_is_active CHECK (is_active IN (0, 1)),
      CONSTRAINT uq_account_subtypes_name UNIQUE (account_type_id, name),
      CONSTRAINT uq_account_subtypes_id_type UNIQUE (id, account_type_id)
    ) STRICT
    """,
    """
    CREATE TABLE transactions (
      id                     INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      kind                   TEXT NOT NULL,
      txn_date               TEXT NOT NULL,
      day_seq                INTEGER NOT NULL DEFAULT 0,
      reference              TEXT,
      payee_id               INTEGER,
      memo                   TEXT,
      original_currency      TEXT,
      original_amount_minor  INTEGER,
      is_posted              INTEGER NOT NULL DEFAULT 0,
      request_id             TEXT NOT NULL,
      version                INTEGER NOT NULL DEFAULT 1,
      deleted_at             TEXT,
      created_at             TEXT NOT NULL,
      updated_at             TEXT NOT NULL,
      CONSTRAINT fk_transactions_payee FOREIGN KEY (payee_id) REFERENCES payees (id),
      CONSTRAINT fk_transactions_original FOREIGN KEY (original_currency) REFERENCES currencies (code),
      CONSTRAINT ck_transactions_kind CHECK (kind IN (
        'ordinary', 'opening_balance', 'valuation',
        'buy', 'sell', 'dividend', 'interest', 'fee', 'reinvest',
        'shares_in', 'shares_out', 'share_transfer', 'split')),
      CONSTRAINT ck_transactions_date CHECK (txn_date IS strftime('%Y-%m-%d', txn_date)),
      CONSTRAINT ck_transactions_original
        CHECK ((original_currency IS NULL) = (original_amount_minor IS NULL)),
      CONSTRAINT ck_transactions_is_posted CHECK (is_posted IN (0, 1)),
      CONSTRAINT uq_transactions_request UNIQUE (request_id)
    ) STRICT
    """,
    """
    CREATE TABLE postings (
      id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      transaction_id     INTEGER NOT NULL,
      line_no            INTEGER NOT NULL,
      ledger_account_id  INTEGER NOT NULL,
      currency_code      TEXT NOT NULL,
      amount_minor       INTEGER NOT NULL,
      base_amount_minor  INTEGER,
      memo               TEXT,
      clear_status       TEXT NOT NULL DEFAULT 'none',
      CONSTRAINT fk_postings_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_postings_ledger FOREIGN KEY (ledger_account_id) REFERENCES ledger_accounts (id),
      CONSTRAINT fk_postings_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT ck_postings_clear_status CHECK (clear_status IN ('none', 'cleared', 'reconciled')),
      CONSTRAINT uq_postings_line UNIQUE (transaction_id, line_no)
    ) STRICT
    """,
    """
    CREATE TABLE accounts (
      id                      INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name                    TEXT NOT NULL COLLATE NOCASE,
      account_type_id         INTEGER NOT NULL,
      account_subtype_id      INTEGER,
      currency_code           TEXT NOT NULL,
      institution             TEXT,
      reference               TEXT,
      comments                TEXT,
      is_archived             INTEGER NOT NULL DEFAULT 0,
      is_favorite             INTEGER NOT NULL DEFAULT 0,
      ledger_account_id       INTEGER NOT NULL,
      opening_transaction_id  INTEGER NOT NULL,
      holdings_ledger_id      INTEGER,
      cash_mode               TEXT,
      linked_account_id       INTEGER,
      cost_method             TEXT,
      version                 INTEGER NOT NULL DEFAULT 1,
      created_at              TEXT NOT NULL,
      updated_at              TEXT NOT NULL,
      CONSTRAINT fk_accounts_type FOREIGN KEY (account_type_id) REFERENCES account_types (id),
      CONSTRAINT fk_accounts_subtype FOREIGN KEY (account_subtype_id, account_type_id)
        REFERENCES account_subtypes (id, account_type_id),
      CONSTRAINT fk_accounts_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
      CONSTRAINT fk_accounts_ledger FOREIGN KEY (ledger_account_id, currency_code)
        REFERENCES ledger_accounts (id, currency_code),
      CONSTRAINT fk_accounts_opening FOREIGN KEY (opening_transaction_id) REFERENCES transactions (id),
      CONSTRAINT fk_accounts_holdings FOREIGN KEY (holdings_ledger_id) REFERENCES ledger_accounts (id),
      CONSTRAINT fk_accounts_linked FOREIGN KEY (linked_account_id) REFERENCES accounts (id),
      CONSTRAINT ck_accounts_flags CHECK (is_archived IN (0, 1) AND is_favorite IN (0, 1)),
      CONSTRAINT ck_accounts_cash_mode CHECK (cash_mode IN ('internal', 'linked')),
      CONSTRAINT ck_accounts_investment CHECK ((holdings_ledger_id IS NULL) = (cash_mode IS NULL)),
      CONSTRAINT ck_accounts_linked CHECK ((cash_mode IS 'linked') = (linked_account_id IS NOT NULL)),
      CONSTRAINT ck_accounts_not_self_linked CHECK (linked_account_id IS NULL OR linked_account_id <> id),
      CONSTRAINT ck_accounts_cost_method CHECK (cost_method IN ('fifo', 'lifo', 'average', 'specific')),
      CONSTRAINT uq_accounts_name UNIQUE (name),
      CONSTRAINT uq_accounts_ledger UNIQUE (ledger_account_id),
      CONSTRAINT uq_accounts_opening UNIQUE (opening_transaction_id),
      CONSTRAINT uq_accounts_holdings UNIQUE (holdings_ledger_id)
    ) STRICT
    """,
    """
    CREATE TABLE categories (
      id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      level              INTEGER NOT NULL,
      parent_id          INTEGER,
      parent_level       INTEGER GENERATED ALWAYS AS (level - 1) STORED,
      kind               TEXT NOT NULL,
      name               TEXT NOT NULL COLLATE NOCASE,
      is_active          INTEGER NOT NULL DEFAULT 1,
      ledger_account_id  INTEGER NOT NULL,
      version            INTEGER NOT NULL DEFAULT 1,
      created_at         TEXT NOT NULL,
      updated_at         TEXT NOT NULL,
      CONSTRAINT ck_categories_level CHECK (level IN (1, 2)),
      CONSTRAINT ck_categories_parent CHECK ((level = 1) = (parent_id IS NULL)),
      CONSTRAINT ck_categories_kind CHECK (kind IN ('income', 'expense')),
      CONSTRAINT ck_categories_is_active CHECK (is_active IN (0, 1)),
      CONSTRAINT fk_categories_parent FOREIGN KEY (parent_id, parent_level, kind)
        REFERENCES categories (id, level, kind),
      CONSTRAINT fk_categories_ledger FOREIGN KEY (ledger_account_id) REFERENCES ledger_accounts (id),
      CONSTRAINT uq_categories_ledger UNIQUE (ledger_account_id),
      CONSTRAINT uq_categories_id_level_kind UNIQUE (id, level, kind)
    ) STRICT
    """,
    """
    CREATE TABLE payees (
      id               INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      name             TEXT NOT NULL,
      normalized_name  TEXT NOT NULL,
      is_active        INTEGER NOT NULL DEFAULT 1,
      version          INTEGER NOT NULL DEFAULT 1,
      created_at       TEXT NOT NULL,
      updated_at       TEXT NOT NULL,
      CONSTRAINT ck_payees_is_active CHECK (is_active IN (0, 1)),
      CONSTRAINT uq_payees_normalized UNIQUE (normalized_name)
    ) STRICT
    """,
    """
    CREATE TABLE payee_aliases (
      id                INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      payee_id          INTEGER NOT NULL,
      alias             TEXT NOT NULL,
      normalized_alias  TEXT NOT NULL,
      created_at        TEXT NOT NULL,
      CONSTRAINT fk_payee_aliases_payee FOREIGN KEY (payee_id) REFERENCES payees (id) ON DELETE CASCADE,
      CONSTRAINT uq_payee_aliases_alias UNIQUE (normalized_alias)
    ) STRICT
    """,
    """
    CREATE UNIQUE INDEX uq_categories_name ON categories (coalesce(parent_id, 0), kind, name)
    """,
    """
    CREATE INDEX ix_transactions_order   ON transactions (txn_date, day_seq, id)
    """,
    """
    CREATE INDEX ix_transactions_payee   ON transactions (payee_id, txn_date)
    """,
    """
    CREATE INDEX ix_transactions_deleted ON transactions (deleted_at) WHERE deleted_at IS NOT NULL
    """,
    """
    CREATE INDEX ix_postings_ledger
      ON postings (ledger_account_id, transaction_id, line_no, amount_minor, base_amount_minor)
    """,
    """
    CREATE VIEW active_postings AS
      SELECT p.id, p.transaction_id, p.line_no, p.ledger_account_id, p.currency_code,
             p.amount_minor, p.base_amount_minor, p.memo, p.clear_status,
             t.txn_date, t.day_seq, t.kind, t.payee_id
      FROM postings p
      JOIN transactions t ON t.id = p.transaction_id
      WHERE t.is_posted = 1 AND t.deleted_at IS NULL
    """,
    """
    CREATE TRIGGER trg_transactions_start_unposted
    BEFORE INSERT ON transactions WHEN NEW.is_posted = 1
    BEGIN
      SELECT RAISE(ABORT, 'insert the transaction unposted, add postings, then post it');
    END
    """,
    """
    CREATE TRIGGER trg_transactions_must_balance
    BEFORE UPDATE OF is_posted ON transactions WHEN NEW.is_posted = 1 AND OLD.is_posted = 0
    BEGIN
      SELECT RAISE(ABORT, 'transaction does not balance')
      WHERE EXISTS (SELECT 1 FROM postings WHERE transaction_id = NEW.id
                    GROUP BY currency_code HAVING SUM(amount_minor) <> 0);
      SELECT RAISE(ABORT, 'transaction base values do not balance')
      WHERE EXISTS (SELECT 1 FROM postings WHERE transaction_id = NEW.id
                    GROUP BY currency_code
                    HAVING COUNT(*) = COUNT(base_amount_minor) AND SUM(base_amount_minor) <> 0);
      SELECT RAISE(ABORT, 'transaction needs at least two postings')
      WHERE NEW.kind <> 'split'
        AND (SELECT COUNT(*) FROM postings WHERE transaction_id = NEW.id) < 2;
    END
    """,
    """
    CREATE TRIGGER trg_transactions_locked_delete
    BEFORE DELETE ON transactions WHEN OLD.is_posted = 1
    BEGIN
      SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
    END
    """,
    """
    CREATE TRIGGER trg_transactions_opening_is_fixed
    BEFORE UPDATE OF kind ON transactions WHEN (OLD.kind = 'opening_balance') <> (NEW.kind = 'opening_balance')
    BEGIN
      SELECT RAISE(ABORT, 'an opening balance cannot become another entry, nor the opposite');
    END
    """,
    """
    CREATE TRIGGER trg_transactions_opening_stays
    BEFORE UPDATE OF deleted_at ON transactions WHEN NEW.deleted_at IS NOT NULL AND OLD.kind = 'opening_balance'
    BEGIN
      SELECT RAISE(ABORT, 'an opening balance exists as long as its account');
    END
    """,
    """
    CREATE TRIGGER trg_postings_locked_insert
    BEFORE INSERT ON postings
    WHEN (SELECT is_posted FROM transactions WHERE id = NEW.transaction_id) = 1
    BEGIN
      SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
    END
    """,
    """
    CREATE TRIGGER trg_postings_locked_update
    BEFORE UPDATE OF transaction_id, ledger_account_id, currency_code, amount_minor, base_amount_minor
    ON postings
    WHEN 1 IN (SELECT is_posted FROM transactions WHERE id IN (OLD.transaction_id, NEW.transaction_id))
    BEGIN
      SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
    END
    """,
    """
    CREATE TRIGGER trg_postings_locked_delete
    BEFORE DELETE ON postings
    WHEN (SELECT is_posted FROM transactions WHERE id = OLD.transaction_id) = 1
    BEGIN
      SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
    END
    """,
    """
    CREATE TRIGGER trg_postings_currency_insert
    BEFORE INSERT ON postings
    WHEN (SELECT currency_code FROM ledger_accounts WHERE id = NEW.ledger_account_id) <> NEW.currency_code
    BEGIN
      SELECT RAISE(ABORT, 'posting currency differs from the account currency');
    END
    """,
    """
    CREATE TRIGGER trg_postings_currency_update
    BEFORE UPDATE OF ledger_account_id, currency_code ON postings
    WHEN (SELECT currency_code FROM ledger_accounts WHERE id = NEW.ledger_account_id) <> NEW.currency_code
    BEGIN
      SELECT RAISE(ABORT, 'posting currency differs from the account currency');
    END
    """,
)
CURRENCIES = """
    INSERT INTO currencies (code, name, symbol, minor_digits, sort_order) VALUES
      ('ILS', 'Israeli new shekel', '₪', 2, 1),
      ('USD', 'US dollar', '$', 2, 2),
      ('EUR', 'Euro', '€', 2, 3),
      ('GBP', 'Pound sterling', '£', 2, 4)
"""
OPENING_BALANCES = """
    INSERT INTO ledger_accounts (ledger_class, role, system_code, created_at)
    VALUES ('equity', 'system', 'opening_balances', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
"""
# The predefined types. The user can add others.
ACCOUNT_TYPES = """
    INSERT INTO account_types
      (name, ledger_class, behavior, counts_as_cash, is_system, sort_order, created_at, updated_at)
    SELECT column1, column2, column3, column4, 1, column5,
           strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    FROM (VALUES
      ('Bank accounts', 'asset', 'standard', 1, 1),
      ('Cash', 'asset', 'standard', 1, 2),
      ('Savings', 'asset', 'standard', 1, 3),
      ('Deposits', 'asset', 'standard', 0, 4),
      ('Credit cards', 'liability', 'standard', 0, 5),
      ('Investment accounts', 'asset', 'investment', 0, 6),
      ('Pension funds', 'asset', 'valued', 0, 7),
      ('Provident funds', 'asset', 'valued', 0, 8),
      ('Keren Hishtalmut', 'asset', 'valued', 0, 9),
      ('Other assets', 'asset', 'valued', 0, 10))
"""


def upgrade() -> None:
    for statement in (*STRUCTURE, CURRENCIES, OPENING_BALANCES, ACCOUNT_TYPES):
        op.execute(statement)
