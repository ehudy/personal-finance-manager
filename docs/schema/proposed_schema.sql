-- Personal Finance Manager: the design of the database
--
-- The real database is created only by the Alembic migrations. A test compares
-- both, so a change to one must also be made in the other.
-- Explanations and diagrams: docs/DATABASE_SCHEMA.md
--
-- Conventions
--   *_minor   money as a whole number of minor units (agorot, cents, pence)
--   *_e8      quantity or price multiplied by 10^8
--   *_e10     exchange rate multiplied by 10^10
--   dates     TEXT 'YYYY-MM-DD'; timestamps TEXT, UTC, ISO 8601
--   flags     INTEGER 0 or 1
--   Postings  debit is positive, credit is negative
--   STRICT    SQLite refuses to store a fraction or text in an INTEGER column
--   Every constraint is named, because Alembic drops unnamed CHECK constraints
--   when it rebuilds a SQLite table.
--   A CHECK that evaluates to NULL passes, so every CHECK on a nullable column
--   is written with IS NULL or coalesce().

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- 1. Database identity, settings, reference data
-- ---------------------------------------------------------------------------

CREATE TABLE database_info (
  id                INTEGER PRIMARY KEY NOT NULL,
  database_uuid     TEXT NOT NULL,
  environment       TEXT NOT NULL,
  last_app_version  TEXT NOT NULL,
  created_at        TEXT NOT NULL,
  CONSTRAINT ck_database_info_single_row CHECK (id = 1),
  CONSTRAINT ck_database_info_environment
    CHECK (environment IN ('development', 'test', 'demo', 'production'))
) STRICT;

CREATE TRIGGER trg_database_info_identity_is_fixed
BEFORE UPDATE OF id, database_uuid, environment, created_at ON database_info
BEGIN
  SELECT RAISE(ABORT, 'the identity of a database cannot be changed');
END;

CREATE TRIGGER trg_database_info_is_permanent
BEFORE DELETE ON database_info
BEGIN
  SELECT RAISE(ABORT, 'the identity of a database cannot be deleted');
END;

CREATE TABLE app_settings (
  key         TEXT PRIMARY KEY NOT NULL,
  value_json  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  CONSTRAINT ck_app_settings_json CHECK (json_valid(value_json))
) STRICT;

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
) STRICT;

-- One row per day. The pair always has the same order, so there is never a second rate the other way around.
CREATE TABLE exchange_rates (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  from_currency  TEXT NOT NULL,
  to_currency    TEXT NOT NULL,
  rate_date      TEXT NOT NULL,
  rate_e10       INTEGER NOT NULL,           -- to_currency per 1 from_currency
  source         TEXT NOT NULL,              -- 'manual' or a provider, such as 'bank_of_israel'
  retrieved_at   TEXT NOT NULL,
  CONSTRAINT fk_exchange_rates_from FOREIGN KEY (from_currency) REFERENCES currencies (code),
  CONSTRAINT fk_exchange_rates_to   FOREIGN KEY (to_currency)   REFERENCES currencies (code),
  CONSTRAINT ck_exchange_rates_pair CHECK (from_currency <> to_currency),
  CONSTRAINT ck_exchange_rates_rate CHECK (rate_e10 > 0),
  CONSTRAINT ck_exchange_rates_date CHECK (rate_date IS strftime('%Y-%m-%d', rate_date)),
  CONSTRAINT uq_exchange_rates_pair_date UNIQUE (from_currency, to_currency, rate_date)
) STRICT;

-- ---------------------------------------------------------------------------
-- 2. Ledger accounts, accounts, categories, payees
-- ---------------------------------------------------------------------------

-- Everything that can receive a posting. Accounts, categories and the few
-- internal system accounts each own one (investment accounts own two).
CREATE TABLE ledger_accounts (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  ledger_class   TEXT NOT NULL,
  role           TEXT NOT NULL,
  currency_code  TEXT,                        -- NULL = may hold several currencies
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
) STRICT;

CREATE TABLE account_types (
  id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  name            TEXT NOT NULL COLLATE NOCASE,
  ledger_class    TEXT NOT NULL,              -- asset or liability
  behavior        TEXT NOT NULL,              -- standard, investment or valued
  counts_as_cash  INTEGER NOT NULL DEFAULT 0, -- shown under "Cash balances"
  is_system       INTEGER NOT NULL DEFAULT 0,
  is_active       INTEGER NOT NULL DEFAULT 1,
  sort_order      INTEGER NOT NULL DEFAULT 0,
  version         INTEGER NOT NULL DEFAULT 1, -- detects edits made in another tab
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  CONSTRAINT ck_account_types_class CHECK (ledger_class IN ('asset', 'liability')),
  CONSTRAINT ck_account_types_behavior CHECK (behavior IN ('standard', 'investment', 'valued')),
  CONSTRAINT ck_account_types_investment CHECK (behavior <> 'investment' OR ledger_class = 'asset'),
  CONSTRAINT ck_account_types_flags
    CHECK (counts_as_cash IN (0, 1) AND is_system IN (0, 1) AND is_active IN (0, 1)),
  CONSTRAINT uq_account_types_name UNIQUE (name)
) STRICT;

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
) STRICT;

-- The opening date and balance are not columns here. They belong to an
-- 'opening_balance' transaction, and every account has exactly one.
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
  holdings_ledger_id      INTEGER,            -- investment accounts only
  cash_mode               TEXT,               -- investment accounts only
  linked_account_id       INTEGER,            -- cash_mode 'linked' only
  cost_method             TEXT,               -- NULL = use the application default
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
) STRICT;

-- Two levels exactly: the composite foreign key only accepts a level 1 parent
-- that has the same kind (income or expense).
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
) STRICT;
CREATE UNIQUE INDEX uq_categories_name ON categories (coalesce(parent_id, 0), kind, name);

CREATE TABLE payees (
  id               INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  name             TEXT NOT NULL,
  normalized_name  TEXT NOT NULL,             -- equal for names that differ only in spaces or capitals
  is_active        INTEGER NOT NULL DEFAULT 1,
  version          INTEGER NOT NULL DEFAULT 1,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  CONSTRAINT ck_payees_is_active CHECK (is_active IN (0, 1)),
  CONSTRAINT uq_payees_normalized UNIQUE (normalized_name)
) STRICT;

-- Names of merged payees and statement descriptions that map to a payee.
CREATE TABLE payee_aliases (
  id                INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  payee_id          INTEGER NOT NULL,
  alias             TEXT NOT NULL,
  normalized_alias  TEXT NOT NULL,
  created_at        TEXT NOT NULL,
  CONSTRAINT fk_payee_aliases_payee FOREIGN KEY (payee_id) REFERENCES payees (id) ON DELETE CASCADE,
  CONSTRAINT uq_payee_aliases_alias UNIQUE (normalized_alias)
) STRICT;

CREATE TABLE register_preferences (
  account_id   INTEGER PRIMARY KEY NOT NULL,
  layout_json  TEXT NOT NULL,                 -- order, widths and visibility of the columns
  updated_at   TEXT NOT NULL,
  CONSTRAINT fk_register_preferences_account
    FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
  CONSTRAINT ck_register_preferences_json CHECK (json_valid(layout_json))
) STRICT;

-- ---------------------------------------------------------------------------
-- 3. Transactions and postings (the ledger)
-- ---------------------------------------------------------------------------

-- 'ordinary' covers income, expense, transfer, currency exchange and any split
-- that mixes them. The label shown on screen is derived from the postings.
CREATE TABLE transactions (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  kind                   TEXT NOT NULL,
  txn_date               TEXT NOT NULL,
  day_seq                INTEGER NOT NULL DEFAULT 0,  -- place within the day; 0 only for opening balances
  reference              TEXT,
  payee_id               INTEGER,
  memo                   TEXT,
  original_currency      TEXT,                        -- e.g. a EUR purchase on an ILS card
  original_amount_minor  INTEGER,
  is_posted              INTEGER NOT NULL DEFAULT 0,  -- 1 only after the balance check passes
  request_id             TEXT NOT NULL,               -- a repeated save cannot create a duplicate
  version                INTEGER NOT NULL DEFAULT 1,  -- detects edits made in another tab
  deleted_at             TEXT,                        -- soft deletion (recycle bin)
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
) STRICT;
CREATE INDEX ix_transactions_order   ON transactions (txn_date, day_seq, id);
CREATE INDEX ix_transactions_payee   ON transactions (payee_id, txn_date);
CREATE INDEX ix_transactions_deleted ON transactions (deleted_at) WHERE deleted_at IS NOT NULL;

-- What was typed into a register but not saved yet. It is stored while the user types, and offered again
-- after the page was closed. Saving the transaction removes it in the same step.
CREATE TABLE drafts (
  id              TEXT PRIMARY KEY NOT NULL,  -- becomes the request_id of a new transaction
  account_id      INTEGER NOT NULL,           -- the register it was typed into
  transaction_id  INTEGER,                    -- the transaction being changed; NULL for a new one
  content_json    TEXT NOT NULL,              -- the text of every field, exactly as it was typed
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  CONSTRAINT fk_drafts_account FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
  CONSTRAINT fk_drafts_transaction FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT ck_drafts_json CHECK (json_valid(content_json))
) STRICT;

-- The stored or typed rates that one transaction used. Never changed automatically. The rate of an exchange is
-- not here, because it follows from the two amounts.
CREATE TABLE transaction_rates (
  transaction_id  INTEGER NOT NULL,
  from_currency   TEXT NOT NULL,
  to_currency     TEXT NOT NULL,
  rate_e10        INTEGER NOT NULL,
  rate_date       TEXT NOT NULL,              -- may be earlier than the transaction date
  source          TEXT NOT NULL,              -- 'typed' for this transaction, or the source of the stored rate
  CONSTRAINT pk_transaction_rates PRIMARY KEY (transaction_id, from_currency, to_currency),
  CONSTRAINT fk_transaction_rates_transaction
    FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT fk_transaction_rates_from FOREIGN KEY (from_currency) REFERENCES currencies (code),
  CONSTRAINT fk_transaction_rates_to   FOREIGN KEY (to_currency)   REFERENCES currencies (code),
  CONSTRAINT ck_transaction_rates_rate CHECK (rate_e10 > 0),
  CONSTRAINT ck_transaction_rates_date CHECK (rate_date IS strftime('%Y-%m-%d', rate_date))
) STRICT;

-- One row per affected ledger account. Split lines are postings too, so there is
-- no separate split table. A register row is one posting on that account.
CREATE TABLE postings (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  transaction_id     INTEGER NOT NULL,
  line_no            INTEGER NOT NULL,
  ledger_account_id  INTEGER NOT NULL,
  currency_code      TEXT NOT NULL,
  amount_minor       INTEGER NOT NULL,        -- debit positive, credit negative
  base_amount_minor  INTEGER,                 -- value in the base currency; NULL = rate missing
  memo               TEXT,
  clear_status       TEXT NOT NULL DEFAULT 'none',
  CONSTRAINT fk_postings_transaction
    FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT fk_postings_ledger FOREIGN KEY (ledger_account_id) REFERENCES ledger_accounts (id),
  CONSTRAINT fk_postings_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
  CONSTRAINT ck_postings_clear_status CHECK (clear_status IN ('none', 'cleared', 'reconciled')),
  CONSTRAINT uq_postings_line UNIQUE (transaction_id, line_no)
) STRICT;
-- Carries the amounts, so SQLite does not have to look up each posting to add a balance.
-- Balances were about twice as fast in testing, and four times with the 64 MB cache as well.
CREATE INDEX ix_postings_ledger
  ON postings (ledger_account_id, transaction_id, line_no, amount_minor, base_amount_minor);

-- The only source for balances and reports: deleted and unposted rows are excluded.
CREATE VIEW active_postings AS
  SELECT p.id, p.transaction_id, p.line_no, p.ledger_account_id, p.currency_code,
         p.amount_minor, p.base_amount_minor, p.memo, p.clear_status,
         t.txn_date, t.day_seq, t.kind, t.payee_id, t.reference, t.memo AS transaction_memo
  FROM postings p
  JOIN transactions t ON t.id = p.transaction_id
  WHERE t.is_posted = 1 AND t.deleted_at IS NULL;

-- Safety net below the application code ------------------------------------

CREATE TRIGGER trg_transactions_start_unposted
BEFORE INSERT ON transactions WHEN NEW.is_posted = 1
BEGIN
  SELECT RAISE(ABORT, 'insert the transaction unposted, add postings, then post it');
END;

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
END;

CREATE TRIGGER trg_transactions_locked_delete
BEFORE DELETE ON transactions WHEN OLD.is_posted = 1
BEGIN
  SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
END;

CREATE TRIGGER trg_transactions_opening_is_fixed
BEFORE UPDATE OF kind ON transactions WHEN (OLD.kind = 'opening_balance') <> (NEW.kind = 'opening_balance')
BEGIN
  SELECT RAISE(ABORT, 'an opening balance cannot become another entry, nor the opposite');
END;

CREATE TRIGGER trg_transactions_opening_stays
BEFORE UPDATE OF deleted_at ON transactions WHEN NEW.deleted_at IS NOT NULL AND OLD.kind = 'opening_balance'
BEGIN
  SELECT RAISE(ABORT, 'an opening balance exists as long as its account');
END;

CREATE TRIGGER trg_postings_locked_insert
BEFORE INSERT ON postings
WHEN (SELECT is_posted FROM transactions WHERE id = NEW.transaction_id) = 1
BEGIN
  SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
END;

CREATE TRIGGER trg_postings_locked_update
BEFORE UPDATE OF transaction_id, ledger_account_id, currency_code, amount_minor, base_amount_minor
ON postings
WHEN 1 IN (SELECT is_posted FROM transactions WHERE id IN (OLD.transaction_id, NEW.transaction_id))
BEGIN
  SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
END;

CREATE TRIGGER trg_postings_locked_delete
BEFORE DELETE ON postings
WHEN (SELECT is_posted FROM transactions WHERE id = OLD.transaction_id) = 1
BEGIN
  SELECT RAISE(ABORT, 'transaction is posted: unpost it inside the same database transaction');
END;

CREATE TRIGGER trg_postings_currency_insert
BEFORE INSERT ON postings
WHEN (SELECT currency_code FROM ledger_accounts WHERE id = NEW.ledger_account_id) <> NEW.currency_code
BEGIN
  SELECT RAISE(ABORT, 'posting currency differs from the account currency');
END;

CREATE TRIGGER trg_postings_currency_update
BEFORE UPDATE OF ledger_account_id, currency_code ON postings
WHEN (SELECT currency_code FROM ledger_accounts WHERE id = NEW.ledger_account_id) <> NEW.currency_code
BEGIN
  SELECT RAISE(ABORT, 'posting currency differs from the account currency');
END;

-- ---------------------------------------------------------------------------
-- 4. Investments
-- ---------------------------------------------------------------------------

CREATE TABLE securities (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  name           TEXT NOT NULL COLLATE NOCASE,
  symbol         TEXT COLLATE NOCASE,
  exchange       TEXT COLLATE NOCASE,
  currency_code  TEXT NOT NULL,
  security_type  TEXT NOT NULL,
  quote_divisor  INTEGER NOT NULL DEFAULT 1,  -- 100 when prices are quoted in agorot or per 100 par
  notes          TEXT,
  is_active      INTEGER NOT NULL DEFAULT 1,
  version        INTEGER NOT NULL DEFAULT 1,  -- refuses a change based on an older state
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  whole_shares_only  INTEGER NOT NULL DEFAULT 0,  -- fractions cannot be bought
  CONSTRAINT fk_securities_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
  CONSTRAINT ck_securities_type
    CHECK (security_type IN ('stock', 'bond', 'etf', 'mutual_fund', 'other')),
  CONSTRAINT ck_securities_quote_divisor CHECK (quote_divisor IN (1, 100)),
  CONSTRAINT ck_securities_is_active CHECK (is_active IN (0, 1)),
  CONSTRAINT ck_securities_whole_shares_only CHECK (whole_shares_only IN (0, 1)),
  CONSTRAINT uq_securities_name UNIQUE (name)
) STRICT;
CREATE UNIQUE INDEX uq_securities_symbol
  ON securities (symbol, coalesce(exchange, '')) WHERE symbol IS NOT NULL;

-- Extra facts for investment transactions, one row per transaction. Amounts are
-- in the currency of the security.
CREATE TABLE security_transactions (
  transaction_id      INTEGER PRIMARY KEY NOT NULL,
  account_id          INTEGER,                -- NULL for a split: it applies to every holder
  security_id         INTEGER,                -- NULL for account-level interest and fees
  to_account_id       INTEGER,                -- share transfers only
  quantity_e8         INTEGER,
  price_e8            INTEGER,                -- as quoted, before quote_divisor
  gross_minor         INTEGER,                -- before commission and tax
  commission_minor    INTEGER NOT NULL DEFAULT 0,
  tax_withheld_minor  INTEGER NOT NULL DEFAULT 0,
  cost_method         TEXT,                   -- the method actually used by this sale
  acquired_on         TEXT,                   -- original date of shares added without cash
  split_new           INTEGER,                -- 2-for-1: new 2, old 1. 1-for-10: new 1, old 10
  split_old           INTEGER,
  fee_account_id      INTEGER,                -- pays the commission, if not the account that pays for the shares
  fee_minor           INTEGER,                -- what it pays, in its own currency. commission_minor is the equivalent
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
) STRICT;
CREATE INDEX ix_security_transactions_holding ON security_transactions (account_id, security_id);
CREATE INDEX ix_security_transactions_security ON security_transactions (security_id);

CREATE TABLE security_lots (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  account_id     INTEGER NOT NULL,
  security_id    INTEGER NOT NULL,
  acquired_on    TEXT NOT NULL,               -- original date, kept through share transfers
  opened_by_id   INTEGER NOT NULL,
  source_lot_id  INTEGER,                     -- the lot this one was transferred from
  CONSTRAINT fk_security_lots_account FOREIGN KEY (account_id) REFERENCES accounts (id),
  CONSTRAINT fk_security_lots_security FOREIGN KEY (security_id) REFERENCES securities (id),
  CONSTRAINT fk_security_lots_opened_by
    FOREIGN KEY (opened_by_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT fk_security_lots_source
    FOREIGN KEY (source_lot_id) REFERENCES security_lots (id) ON DELETE CASCADE,
  CONSTRAINT ck_security_lots_acquired CHECK (acquired_on IS strftime('%Y-%m-%d', acquired_on))
) STRICT;
CREATE INDEX ix_security_lots_holding ON security_lots (account_id, security_id, acquired_on);
CREATE INDEX ix_security_lots_security ON security_lots (security_id);
CREATE UNIQUE INDEX uq_security_lots_origin ON security_lots (opened_by_id, coalesce(source_lot_id, 0));
CREATE INDEX ix_security_lots_source ON security_lots (source_lot_id);

-- A quantity-and-cost ledger. A lot's remaining shares and cost are the sums of
-- its movements. The 'sell' rows are the stored lot allocations of each sale.
CREATE TABLE lot_movements (
  id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  lot_id          INTEGER NOT NULL,
  transaction_id  INTEGER NOT NULL,
  kind            TEXT NOT NULL,
  quantity_e8     INTEGER NOT NULL,
  cost_minor      INTEGER NOT NULL,           -- in the security currency
  proceeds_minor  INTEGER,                    -- sell rows: this lot's share of net proceeds
  CONSTRAINT fk_lot_movements_lot FOREIGN KEY (lot_id) REFERENCES security_lots (id) ON DELETE CASCADE,
  CONSTRAINT fk_lot_movements_transaction
    FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT ck_lot_movements_kind CHECK (
    (kind IN ('open', 'transfer_in')            AND quantity_e8 > 0 AND cost_minor >= 0) OR
    (kind IN ('sell', 'remove', 'transfer_out') AND quantity_e8 < 0 AND cost_minor <= 0) OR
    (kind = 'split'                             AND cost_minor = 0) OR
    (kind = 'relevel'                           AND quantity_e8 = 0)),
  CONSTRAINT ck_lot_movements_proceeds CHECK ((kind = 'sell') = (proceeds_minor IS NOT NULL))
) STRICT;
CREATE INDEX ix_lot_movements_lot ON lot_movements (lot_id);
CREATE INDEX ix_lot_movements_transaction ON lot_movements (transaction_id);

CREATE TABLE security_prices (
  id           INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  security_id  INTEGER NOT NULL,
  price_date   TEXT NOT NULL,
  price_e8     INTEGER NOT NULL,              -- as quoted, before quote_divisor
  source       TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  CONSTRAINT fk_security_prices_security
    FOREIGN KEY (security_id) REFERENCES securities (id) ON DELETE CASCADE,
  CONSTRAINT ck_security_prices_price CHECK (price_e8 >= 0),
  CONSTRAINT ck_security_prices_source CHECK (source IN ('manual', 'trade', 'import')),
  CONSTRAINT ck_security_prices_date CHECK (price_date IS strftime('%Y-%m-%d', price_date)),
  CONSTRAINT uq_security_prices_day UNIQUE (security_id, price_date)
) STRICT;

-- "This account was worth X at the end of this day." The matching transaction
-- holds the calculated adjustment.
CREATE TABLE asset_valuations (
  transaction_id  INTEGER PRIMARY KEY NOT NULL,
  account_id      INTEGER NOT NULL,
  value_minor     INTEGER NOT NULL,
  CONSTRAINT fk_asset_valuations_transaction
    FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT fk_asset_valuations_account FOREIGN KEY (account_id) REFERENCES accounts (id)
) STRICT;
CREATE INDEX ix_asset_valuations_account ON asset_valuations (account_id);

-- ---------------------------------------------------------------------------
-- 5. Reconciliation and imports
-- ---------------------------------------------------------------------------

CREATE TABLE reconciliations (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  account_id             INTEGER NOT NULL,
  statement_start        TEXT NOT NULL,
  statement_end          TEXT NOT NULL,
  opening_balance_minor  INTEGER NOT NULL,
  closing_balance_minor  INTEGER NOT NULL,
  status                 TEXT NOT NULL,
  difference_minor       INTEGER,             -- recorded at completion
  difference_note        TEXT,                -- required when the difference is not zero
  completed_at           TEXT,
  created_at             TEXT NOT NULL,
  updated_at             TEXT NOT NULL,
  adjustment_id          INTEGER,             -- the entry that balances the difference, if the user wanted one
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
) STRICT;
CREATE UNIQUE INDEX uq_reconciliations_one_open
  ON reconciliations (account_id) WHERE status = 'in_progress';
CREATE INDEX ix_reconciliations_account ON reconciliations (account_id, statement_end);
-- An adjustment belongs to one statement only.
CREATE UNIQUE INDEX uq_reconciliations_adjustment
  ON reconciliations (adjustment_id) WHERE adjustment_id IS NOT NULL;

-- The copied amount, date and description show later what changed, and keep the
-- history readable even after a transaction is permanently deleted.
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
) STRICT;
CREATE INDEX ix_reconciliation_items_reconciliation ON reconciliation_items (reconciliation_id);

CREATE TABLE import_mappings (
  id           INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  name         TEXT NOT NULL COLLATE NOCASE,
  config_json  TEXT NOT NULL,                 -- columns, date and number format, encoding, name maps
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  CONSTRAINT ck_import_mappings_json CHECK (json_valid(config_json)),
  CONSTRAINT uq_import_mappings_name UNIQUE (name)
) STRICT;

CREATE TABLE import_batches (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  purpose            TEXT NOT NULL,
  file_format        TEXT NOT NULL,
  file_name          TEXT NOT NULL,
  file_sha256        TEXT NOT NULL,
  account_id         INTEGER,                 -- statement imports: the account
  reconciliation_id  INTEGER,
  mapping_id         INTEGER,
  status             TEXT NOT NULL,
  created_at         TEXT NOT NULL,
  committed_at       TEXT,
  report_json        TEXT                     -- of a migration: how the result compares with the files
    CONSTRAINT ck_import_batches_report CHECK (report_json IS NULL OR json_valid(report_json)),
  CONSTRAINT fk_import_batches_account FOREIGN KEY (account_id) REFERENCES accounts (id),
  CONSTRAINT fk_import_batches_reconciliation
    FOREIGN KEY (reconciliation_id) REFERENCES reconciliations (id) ON DELETE SET NULL,
  CONSTRAINT fk_import_batches_mapping
    FOREIGN KEY (mapping_id) REFERENCES import_mappings (id) ON DELETE SET NULL,
  CONSTRAINT ck_import_batches_purpose CHECK (purpose IN ('statement', 'migration')),
  CONSTRAINT ck_import_batches_format CHECK (file_format IN ('csv', 'xlsx', 'xls', 'qif')),
  CONSTRAINT ck_import_batches_status CHECK (status IN ('preview', 'committed', 'undone'))
) STRICT;
CREATE INDEX ix_import_batches_file ON import_batches (file_sha256);

-- Suggestions and duplicates are not stored. They are found whenever the rows are shown, because the register
-- and other files can change in the meantime.
CREATE TABLE import_rows (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  batch_id       INTEGER NOT NULL,
  row_no         INTEGER NOT NULL,
  raw_json       TEXT NOT NULL,               -- the original row, never altered
  txn_date       TEXT,
  amount_minor   INTEGER,
  currency_code  TEXT,
  reference      TEXT,
  description    TEXT,
  fingerprint    TEXT,                        -- account, date, amount, reference, text, repeat count
  status         TEXT NOT NULL,
  error_text     TEXT,
  posting_id     INTEGER,                     -- the matched or created register row
  CONSTRAINT fk_import_rows_batch FOREIGN KEY (batch_id) REFERENCES import_batches (id) ON DELETE CASCADE,
  CONSTRAINT fk_import_rows_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
  CONSTRAINT fk_import_rows_posting FOREIGN KEY (posting_id) REFERENCES postings (id) ON DELETE SET NULL,
  CONSTRAINT ck_import_rows_json CHECK (json_valid(raw_json)),
  CONSTRAINT ck_import_rows_status
    CHECK (status IN ('new', 'matched', 'created', 'ignored', 'error')),
  CONSTRAINT uq_import_rows_row UNIQUE (batch_id, row_no)
) STRICT;
CREATE INDEX ix_import_rows_fingerprint ON import_rows (fingerprint);
CREATE INDEX ix_import_rows_posting ON import_rows (posting_id);

-- ---------------------------------------------------------------------------
-- 6. Recurring transactions
-- ---------------------------------------------------------------------------

-- An entry that comes again, described in the same way as it would be typed into the register of its account.
-- Daily, weekly, monthly, quarterly, annual and custom are all "every N units".
CREATE TABLE schedules (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  account_id          INTEGER NOT NULL,
  payee_id            INTEGER,
  reference           TEXT,
  memo                TEXT,
  amount_minor        INTEGER NOT NULL,       -- seen from the account: what goes out is negative
  is_variable         INTEGER NOT NULL,       -- 1: the amount is only an estimate
  is_automatic        INTEGER NOT NULL,       -- 1: entered by the application on its day
  frequency_unit      TEXT NOT NULL,
  frequency_interval  INTEGER NOT NULL,
  start_date          TEXT NOT NULL,          -- every date is calculated from this one
  end_date            TEXT,
  max_occurrences     INTEGER,
  remind_days         INTEGER NOT NULL DEFAULT 3,
  status              TEXT NOT NULL DEFAULT 'active',
  processed_until     TEXT NOT NULL,          -- up to this day, every date has a record below or never needs one
  version             INTEGER NOT NULL DEFAULT 1,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  CONSTRAINT fk_schedules_account FOREIGN KEY (account_id) REFERENCES accounts (id),
  CONSTRAINT fk_schedules_payee FOREIGN KEY (payee_id) REFERENCES payees (id),
  CONSTRAINT ck_schedules_is_variable CHECK (is_variable IN (0, 1)),
  CONSTRAINT ck_schedules_is_automatic CHECK (is_automatic IN (0, 1)),
  CONSTRAINT ck_schedules_unit CHECK (frequency_unit IN ('day', 'week', 'month', 'year')),
  CONSTRAINT ck_schedules_interval CHECK (frequency_interval BETWEEN 1 AND 1000),
  CONSTRAINT ck_schedules_start CHECK (start_date IS strftime('%Y-%m-%d', start_date)),
  CONSTRAINT ck_schedules_end CHECK (
    end_date IS NULL OR (end_date IS strftime('%Y-%m-%d', end_date) AND end_date >= start_date)),
  CONSTRAINT ck_schedules_max CHECK (
    max_occurrences IS NULL OR (max_occurrences >= 1 AND end_date IS NULL)),
  CONSTRAINT ck_schedules_remind CHECK (remind_days BETWEEN 0 AND 60),
  CONSTRAINT ck_schedules_status CHECK (status IN ('active', 'paused', 'cancelled')),
  CONSTRAINT ck_schedules_processed CHECK (processed_until IS strftime('%Y-%m-%d', processed_until))
) STRICT;

-- One line for each category or other account, so a schedule can hold a split or a transfer.
CREATE TABLE schedule_lines (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  schedule_id         INTEGER NOT NULL,
  line_no             INTEGER NOT NULL,
  category_id         INTEGER,
  account_id          INTEGER,
  amount_minor        INTEGER NOT NULL,       -- also seen from the account of the schedule
  other_amount_minor  INTEGER,                -- of a transfer to an account in another currency
  memo                TEXT,
  CONSTRAINT fk_schedule_lines_schedule
    FOREIGN KEY (schedule_id) REFERENCES schedules (id) ON DELETE CASCADE,
  CONSTRAINT fk_schedule_lines_category FOREIGN KEY (category_id) REFERENCES categories (id),
  CONSTRAINT fk_schedule_lines_account FOREIGN KEY (account_id) REFERENCES accounts (id),
  CONSTRAINT ck_schedule_lines_side CHECK ((category_id IS NULL) <> (account_id IS NULL)),
  CONSTRAINT ck_schedule_lines_other CHECK (other_amount_minor IS NULL OR account_id IS NOT NULL),
  CONSTRAINT uq_schedule_lines_line UNIQUE (schedule_id, line_no)
) STRICT;

-- One date, since something happened to it. The unique pair of schedule and date makes double posting impossible,
-- together with the request_id of the transaction, which is made of the same two.
CREATE TABLE schedule_occurrences (
  id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  schedule_id     INTEGER NOT NULL,
  due_date        TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'pending',
  moved_to        TEXT,                       -- these three: what the user has changed on this date only
  amount_minor    INTEGER,
  memo            TEXT,
  transaction_id  INTEGER,                    -- NULL also after the transaction was deleted for good
  problem         TEXT,                       -- why it could not be entered automatically
  is_unseen       INTEGER NOT NULL DEFAULT 0, -- 1: entered automatically, and the user was not told yet
  resolved_at     TEXT,
  CONSTRAINT fk_schedule_occurrences_schedule
    FOREIGN KEY (schedule_id) REFERENCES schedules (id) ON DELETE CASCADE,
  CONSTRAINT fk_schedule_occurrences_transaction
    FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE SET NULL,
  CONSTRAINT ck_schedule_occurrences_status CHECK (status IN ('pending', 'entered', 'skipped')),
  CONSTRAINT ck_schedule_occurrences_transaction CHECK (transaction_id IS NULL OR status = 'entered'),
  CONSTRAINT ck_schedule_occurrences_due CHECK (due_date IS strftime('%Y-%m-%d', due_date)),
  CONSTRAINT ck_schedule_occurrences_moved
    CHECK (moved_to IS NULL OR moved_to IS strftime('%Y-%m-%d', moved_to)),
  CONSTRAINT ck_schedule_occurrences_unseen CHECK (is_unseen IN (0, 1)),
  CONSTRAINT uq_schedule_occurrences_due UNIQUE (schedule_id, due_date),
  CONSTRAINT uq_schedule_occurrences_transaction UNIQUE (transaction_id)
) STRICT;
CREATE INDEX ix_schedule_occurrences_pending ON schedule_occurrences (due_date) WHERE status = 'pending';

-- ---------------------------------------------------------------------------
-- 7. Budgets
-- ---------------------------------------------------------------------------

CREATE TABLE budgets (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  budget_year    INTEGER NOT NULL,
  currency_code  TEXT NOT NULL,               -- the base currency when it was made
  alert_percent  INTEGER NOT NULL DEFAULT 90,
  version        INTEGER NOT NULL DEFAULT 1,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  CONSTRAINT fk_budgets_currency FOREIGN KEY (currency_code) REFERENCES currencies (code),
  CONSTRAINT ck_budgets_year CHECK (budget_year BETWEEN 1900 AND 2199),
  CONSTRAINT ck_budgets_alert CHECK (alert_percent BETWEEN 1 AND 100),
  CONSTRAINT uq_budgets_year UNIQUE (budget_year)
) STRICT;

CREATE TABLE budget_lines (
  id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  budget_id      INTEGER NOT NULL,
  category_id    INTEGER,                     -- NULL = the overall spending limit
  period_unit    TEXT NOT NULL,
  carry_forward  INTEGER NOT NULL DEFAULT 0,
  version        INTEGER NOT NULL DEFAULT 1,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  CONSTRAINT fk_budget_lines_budget FOREIGN KEY (budget_id) REFERENCES budgets (id) ON DELETE CASCADE,
  CONSTRAINT fk_budget_lines_category FOREIGN KEY (category_id) REFERENCES categories (id),
  CONSTRAINT ck_budget_lines_period CHECK (period_unit IN ('month', 'quarter', 'year')),
  CONSTRAINT ck_budget_lines_carry CHECK (carry_forward IN (0, 1))
) STRICT;
CREATE UNIQUE INDEX uq_budget_lines_category ON budget_lines (budget_id, coalesce(category_id, 0));

CREATE TABLE budget_amounts (
  budget_line_id  INTEGER NOT NULL,
  period_no       INTEGER NOT NULL,           -- 1..12, 1..4 or 1
  amount_minor    INTEGER NOT NULL,
  CONSTRAINT pk_budget_amounts PRIMARY KEY (budget_line_id, period_no),
  CONSTRAINT fk_budget_amounts_line
    FOREIGN KEY (budget_line_id) REFERENCES budget_lines (id) ON DELETE CASCADE,
  CONSTRAINT ck_budget_amounts_period CHECK (period_no BETWEEN 1 AND 12),
  CONSTRAINT ck_budget_amounts_amount CHECK (amount_minor >= 0)
) STRICT;

-- ---------------------------------------------------------------------------
-- 8. Backups
-- ---------------------------------------------------------------------------

-- Only backups that were checked and are complete. A failed one leaves no trace, so it cannot stop the reminder.
CREATE TABLE backup_history (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
  kind                 TEXT NOT NULL,
  file_name            TEXT NOT NULL,         -- without the folder, which belongs to one computer
  size_bytes           INTEGER NOT NULL,
  sha256               TEXT NOT NULL,         -- of the complete file
  app_version          TEXT NOT NULL,
  schema_version       TEXT NOT NULL,
  last_transaction_id  INTEGER NOT NULL,      -- the reminder counts the transactions after this one
  created_at           TEXT NOT NULL,
  CONSTRAINT ck_backup_history_kind CHECK (kind IN ('full', 'portable')),
  CONSTRAINT ck_backup_history_sha256 CHECK (length(sha256) = 64)
) STRICT;
