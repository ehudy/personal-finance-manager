# Database schema

The complete design is in [schema/proposed_schema.sql](schema/proposed_schema.sql): 34 tables with all rules and the reason for each. The real database is created by the migrations in `backend/src/pfm/db/migrations`. A test compares the two.

The database is one ordinary SQLite file. The format is the same on every operating system, so a file made on Windows opens on a Mac and the reverse. It contains no folder names or other settings of one computer.

## 1. The main idea

Everything that can hold money is a **ledger account**: your bank accounts, your categories, and a few internal accounts. A **transaction** has two or more **postings**, one for each ledger account it affects. Balances are always sums of postings. No balance is stored anywhere.

## 2. Diagrams

Only the important columns are shown.

### Ledger

```mermaid
erDiagram
  account_types ||--o{ account_subtypes : has
  account_types ||--o{ accounts : classifies
  account_subtypes |o--o{ accounts : refines
  currencies ||--o{ accounts : "denominated in"
  ledger_accounts ||--o| accounts : "cash side of"
  ledger_accounts ||--o| categories : "ledger side of"
  categories |o--o{ categories : "parent of"
  payees ||--o{ payee_aliases : "also known as"
  payees |o--o{ transactions : names
  transactions ||--o{ postings : contains
  transactions |o--o| accounts : "opening balance of"
  ledger_accounts ||--o{ postings : receives
  transactions ||--o{ transaction_rates : "used rate"
  currencies ||--o{ exchange_rates : quoted

  ledger_accounts {
    int id PK
    text ledger_class "asset, liability, equity, income, expense"
    text role "account, holdings, category, system"
    text currency_code FK "empty means several currencies"
  }
  accounts {
    int id PK
    text name UK
    text currency_code FK
    int opening_transaction_id FK "date and amount are there"
    int ledger_account_id FK
    int holdings_ledger_id FK "investment accounts"
    text cash_mode "internal or linked"
  }
  categories {
    int id PK
    int level "1 or 2"
    int parent_id FK
    text kind "income or expense"
    int ledger_account_id FK
  }
  transactions {
    int id PK
    text kind
    text txn_date
    int day_seq "order within a day"
    int payee_id FK
    int is_posted "1 after the balance check"
    text request_id UK "prevents double saves"
    text deleted_at "recycle bin"
  }
  postings {
    int id PK
    int transaction_id FK
    int ledger_account_id FK
    text currency_code FK
    int amount_minor "debit plus, credit minus"
    int base_amount_minor "empty means rate missing"
    text clear_status "none, cleared, reconciled"
  }
  transaction_rates {
    int transaction_id PK
    text from_currency PK
    text to_currency PK
    int rate_e10
    text source
  }
```

### Investments and valuations

```mermaid
erDiagram
  transactions ||--o| security_transactions : "investment details"
  transactions ||--o| asset_valuations : "stated value"
  accounts |o--o{ security_transactions : "held in"
  accounts ||--o{ asset_valuations : "valued by"
  securities |o--o{ security_transactions : concerns
  securities ||--o{ security_prices : "priced at"
  accounts ||--o{ security_lots : holds
  securities ||--o{ security_lots : "bought as"
  security_lots |o--o{ security_lots : "transferred from"
  security_lots ||--o{ lot_movements : "changed by"
  transactions ||--o{ lot_movements : causes

  securities {
    int id PK
    text name UK
    text symbol
    text currency_code FK
    int quote_divisor "100 for agorot"
    int whole_shares_only
  }
  security_transactions {
    int transaction_id PK
    int account_id FK
    int security_id FK
    int quantity_e8
    int price_e8
    int commission_minor "in the currency of the security"
    int fee_account_id FK "pays the commission, if another account"
    int fee_minor "in the currency of that account"
    int tax_withheld_minor
    text cost_method "method used by this sale"
  }
  security_lots {
    int id PK
    int account_id FK
    int security_id FK
    text acquired_on "original date"
    int source_lot_id FK
  }
  lot_movements {
    int id PK
    int lot_id FK
    int transaction_id FK
    text kind "open, sell, split, transfer and so on"
    int quantity_e8
    int cost_minor
    int proceeds_minor "sales only"
  }
  asset_valuations {
    int transaction_id PK
    int account_id FK
    int value_minor
  }
```

### Reconciliation and imports

```mermaid
erDiagram
  accounts ||--o{ reconciliations : "checked by"
  transactions |o--o| reconciliations : "adjusts"
  reconciliations ||--o{ reconciliation_items : includes
  postings |o--o| reconciliation_items : "confirmed in"
  import_mappings |o--o{ import_batches : "template for"
  accounts |o--o{ import_batches : "statement of"
  reconciliations |o--o{ import_batches : "assisted by"
  import_batches ||--o{ import_rows : contains
  postings |o--o{ import_rows : "matched to"

  reconciliations {
    int id PK
    int account_id FK
    text statement_start
    text statement_end
    int opening_balance_minor
    int closing_balance_minor
    text status "in progress, completed, needs review"
    int difference_minor
    int adjustment_id FK "the entry that balances it"
  }
  reconciliation_items {
    int id PK
    int reconciliation_id FK
    int posting_id FK
    int amount_minor "copy at that time"
    text txn_date "copy at that time"
  }
  import_batches {
    int id PK
    text purpose "statement or migration"
    text file_sha256
    text status "preview, committed, undone"
    text report_json "of a migration: compared with the files"
  }
  import_rows {
    int id PK
    int batch_id FK
    text raw_json "original row"
    text fingerprint "finds duplicates"
    text status
    int posting_id FK
  }
```

### Recurring transactions and budgets

```mermaid
erDiagram
  schedules ||--|{ schedule_lines : template
  schedules ||--o{ schedule_occurrences : generates
  ledger_accounts ||--o{ schedule_lines : "will affect"
  transactions |o--o| schedule_occurrences : "posted as"
  budgets ||--o{ budget_lines : contains
  categories |o--o{ budget_lines : limits
  budget_lines ||--o{ budget_amounts : "per period"

  schedules {
    int id PK
    text status "active, paused, cancelled"
    int is_automatic
    int is_variable
    text frequency_unit "day, week, month, year"
    int frequency_interval
    text start_date
    text end_date
    int max_occurrences
    text processed_until
  }
  schedule_occurrences {
    int id PK
    int schedule_id FK
    text due_date "unique per schedule"
    text status "pending, entered, skipped"
    text moved_to "another day for this date only"
    int amount_minor "another amount for this date only"
    int transaction_id FK
  }
  budgets {
    int id PK
    int budget_year UK
    text currency_code FK
    int alert_percent
  }
  budget_lines {
    int id PK
    int budget_id FK
    int category_id FK "empty means overall"
    text period_unit "month, quarter, year"
    int carry_forward
  }
  budget_amounts {
    int budget_line_id PK
    int period_no PK
    int amount_minor
  }
```

Five more tables stand alone: `database_info`, `app_settings`, `register_preferences`, `drafts` and `backup_history`.

## 3. Where everything lives

| What | Table |
|---|---|
| Accounts, account types, account subtypes, ledger accounts | Same names |
| Transactions, ledger postings | `transactions`, `postings` |
| Transaction splits | `postings`: each split line is a posting |
| Categories, payees, currencies, exchange rates | Same names, plus `payee_aliases` and `transaction_rates` |
| Securities, security transactions, security prices | Same names |
| Security purchase lots | `security_lots` |
| Security lot allocations | `lot_movements`, rows of kind `sell` |
| Reconciliations, reconciliation items | Same names |
| Statement imports, import batches, imported statement rows | `import_batches`, `import_rows`, `import_mappings` |
| Recurring schedules and occurrences | `schedules`, `schedule_lines`, `schedule_occurrences` |
| Budgets, budget periods, budget allocations | `budgets`, `budget_lines`, `budget_amounts` |
| Asset valuation adjustments | `asset_valuations`, plus its transaction |
| Application settings, register preferences, backup metadata | `app_settings`, `register_preferences`, `backup_history` |

## 4. Exact numbers in SQLite

SQLite has no exact decimal type, so every value is stored as a whole number with a fixed scale. The column name states the scale.

| Value | Stored as | Column ending | Example |
|---|---|---|---|
| Money | Agorot, cents or pence | `_minor` | 1,234.50 is stored as `123450` |
| Security quantity | 8 decimal places | `_e8` | 2.5 shares is `250000000` |
| Security price | 8 decimal places | `_e8` | 15.00 is `1500000000` |
| Exchange rate | 10 decimal places | `_e10` | 3.65 is `36500000000` |
| Cost basis | Agorot or cents, total per lot | `_minor` | Cost per share is calculated, never stored |

Rules:

1. **Tables are strict.** SQLite refuses a fraction in a whole-number column.
2. **SQL may only add, subtract and compare these values.** It must never multiply or divide them. In testing, multiplying a quantity by a price inside SQLite silently produced a floating-point number, and dividing dropped the remainder. A total that is too large raises an error, which is safe.
3. **All multiplication, division and rounding happens in Python Decimal**, with 50 digits of working precision and a setting that raises an error if a floating-point number is mixed in.
4. **The API and the interface use text and whole numbers**, never JavaScript numbers.
5. **Excel is the one exception.** Excel itself stores numbers in floating point with 15 digits. That is exact for any realistic household amount. Imported Excel amounts are converted once, rounded to the currency's precision, and flagged if rounding changed them.

Rounding rules are in [ACCOUNTING_RULES.md, section 7](ACCOUNTING_RULES.md#7-rounding).

## 5. SQLite settings

| Setting | Value | Reason |
|---|---|---|
| `foreign_keys` | On, for every connection | SQLite leaves it off by default |
| `recursive_triggers` | On, for every connection | Otherwise `INSERT OR REPLACE` could remove a saved transaction without asking the triggers |
| `journal_mode` | WAL | Reading is not blocked while saving |
| `synchronous` | FULL | A saved transaction survives a power failure |
| `fullfsync`, `checkpoint_fullfsync` | On | The same guarantee on macOS, which otherwise leaves data in the drive's own cache. No effect on Windows and Linux. |
| `application_id` | `PFM1` | The application recognizes its own files and never touches another program's database |
| `busy_timeout` | 5 seconds | Waits briefly instead of failing |
| `cache_size` | 64 MB | Balances were about twice as fast in testing |
| Write transactions | `BEGIN IMMEDIATE` | The write lock is taken at the start, not halfway |

SQLite must be version 3.51.3 or later because earlier versions have a rare fault that can damage a database in WAL mode.

## 6. Who enforces what

| Rule | Database | Application | Integrity check |
|---|---|---|---|
| Debits equal credits in every currency | Yes | Yes | Yes |
| A saved transaction cannot be deleted directly, and its lines cannot be added, changed, moved or removed one by one | Yes | Yes | |
| An account receives only its own currency | Yes | Yes | |
| Exactly two category levels, same kind as the parent | Yes | Yes | |
| One occurrence per schedule and date | Yes | Yes | |
| One open reconciliation per account | Yes | Yes | |
| A reconciliation cannot be completed with an unexplained difference | Yes | Yes | |
| A reconciled entry belongs to exactly one completed statement, which adds up | Partly | Yes | Yes |
| No negative holdings on any date | | Yes | Yes |
| Cost of all lots equals the holdings balance | | Yes | Yes |
| Every account has exactly one opening balance | Yes | Yes | Yes |
| An opening balance never becomes another kind of entry, nor the opposite | Yes | Yes | |
| An account agrees with its type: whether it is a debt, and whether it contains securities | | Yes | Yes |
| Every ledger account belongs to an account or a category | | Yes | Yes |
| No transaction before an account's opening balance, also not on the same day | | Yes | Yes |
| The first line of an ordinary transaction belongs to the account in which it was entered | | Yes | Yes |
| An edit does not overwrite a newer one from another tab | | Yes | |
| A name means only one payee | Partly | Yes | |
| Deleted transactions are excluded | One shared view | Yes | |

The integrity check runs before every backup, after every restore and migration, and on request.

## 7. Deleting and migrating

- **Transactions** go to the recycle bin first. They still count as dependencies, because they can be restored.
- **A changed transaction** keeps its lines. A posting never moves to another ledger account, because a reconciliation of that account may refer to it.
- **Drafts** contain what was typed but not saved. Saving the entry removes its draft in the same step. A draft disappears together with its account or transaction.
- **Accounts, categories and payees** can be deleted only when nothing refers to them, including the recycle bin. Otherwise they are archived or deactivated. An account whose only entry is its opening balance may be deleted together with it.
- **Merging payees** moves every transaction, also those in the recycle bin. The name of the merged payee stays in `payee_aliases` and leads to the remaining one.
- **Reconciliation history** keeps a copy of each amount, date and description, so it stays readable even after a transaction is permanently deleted.

Migration rules:

- A safety copy is made and checked before every migration.
- The migration runs on a second copy. That copy is checked: structure, links, row counts, and a comparison with the schema this version expects. Only then does it replace the original, in one step. If anything fails, the original has not been touched.
- A database made by a newer version is refused, with advice to update the application.
- A database that belongs to another program is never touched.
- After a crash, the newest entries are in a side file (`pfm.sqlite3-wal`). SQLite adds such a file to any database next to it, without checking. So the application refuses a side file that belongs to another database, and notices one that was forgotten when the data was moved.
- Every constraint has a name, so that an error says which rule was broken.
- SQLite can change most rules of a table only by rebuilding it, and that removes its triggers and indexes. Migrations use one shared function that recreates them. A test compares the complete schema after a rebuild: strict tables, triggers, indexes and checks.
- Each migration is tested on a database from the previous version that contains data.

## 8. What was tested

These tests used throwaway scripts on fictional data. They check the design. They are not application code.

- The schema loads in SQLite 3.50.4 and 3.53.1.
- 24 checks passed. The database refused an unbalanced transaction, a fraction in a money column, a dollar entry on a shekel account, an impossible date, a third category level, a change to a saved amount, a repeated save, a duplicate recurring occurrence, and others.
- This testing found a real mistake in the first draft. A rule against unexplained differences did not work, because SQLite accepts a check whose result is empty. It was corrected, together with two similar checks.
- A process was killed 12 times while saving. No partial transaction remained.

The tests of the application check the same rules in the real database.
