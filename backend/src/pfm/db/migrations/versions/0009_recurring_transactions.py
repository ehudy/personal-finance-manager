"""Recurring transactions

What the tables are for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0009"
down_revision = "0008"

STRUCTURE = (
    """
    CREATE TABLE schedules (
      id                  INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      account_id          INTEGER NOT NULL,
      payee_id            INTEGER,
      reference           TEXT,
      memo                TEXT,
      amount_minor        INTEGER NOT NULL,
      is_variable         INTEGER NOT NULL,
      is_automatic        INTEGER NOT NULL,
      frequency_unit      TEXT NOT NULL,
      frequency_interval  INTEGER NOT NULL,
      start_date          TEXT NOT NULL,
      end_date            TEXT,
      max_occurrences     INTEGER,
      remind_days         INTEGER NOT NULL DEFAULT 3,
      status              TEXT NOT NULL DEFAULT 'active',
      processed_until     TEXT NOT NULL,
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
    ) STRICT
    """,
    """
    CREATE TABLE schedule_lines (
      id                  INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      schedule_id         INTEGER NOT NULL,
      line_no             INTEGER NOT NULL,
      category_id         INTEGER,
      account_id          INTEGER,
      amount_minor        INTEGER NOT NULL,
      other_amount_minor  INTEGER,
      memo                TEXT,
      CONSTRAINT fk_schedule_lines_schedule
        FOREIGN KEY (schedule_id) REFERENCES schedules (id) ON DELETE CASCADE,
      CONSTRAINT fk_schedule_lines_category FOREIGN KEY (category_id) REFERENCES categories (id),
      CONSTRAINT fk_schedule_lines_account FOREIGN KEY (account_id) REFERENCES accounts (id),
      CONSTRAINT ck_schedule_lines_side CHECK ((category_id IS NULL) <> (account_id IS NULL)),
      CONSTRAINT ck_schedule_lines_other CHECK (other_amount_minor IS NULL OR account_id IS NOT NULL),
      CONSTRAINT uq_schedule_lines_line UNIQUE (schedule_id, line_no)
    ) STRICT
    """,
    """
    CREATE TABLE schedule_occurrences (
      id              INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      schedule_id     INTEGER NOT NULL,
      due_date        TEXT NOT NULL,
      status          TEXT NOT NULL DEFAULT 'pending',
      moved_to        TEXT,
      amount_minor    INTEGER,
      memo            TEXT,
      transaction_id  INTEGER,
      problem         TEXT,
      is_unseen       INTEGER NOT NULL DEFAULT 0,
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
    ) STRICT
    """,
    "CREATE INDEX ix_schedule_occurrences_pending ON schedule_occurrences (due_date) WHERE status = 'pending'",
)


def upgrade() -> None:
    for statement in STRUCTURE:
        op.execute(statement)
