"""Exchange rates, the rates that transactions used, and the internal account for currency exchanges

What each table is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0004"
down_revision = "0003"

STRUCTURE = (
    """
    CREATE TABLE exchange_rates (
      id             INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
      from_currency  TEXT NOT NULL,
      to_currency    TEXT NOT NULL,
      rate_date      TEXT NOT NULL,
      rate_e10       INTEGER NOT NULL,
      source         TEXT NOT NULL,
      retrieved_at   TEXT NOT NULL,
      CONSTRAINT fk_exchange_rates_from FOREIGN KEY (from_currency) REFERENCES currencies (code),
      CONSTRAINT fk_exchange_rates_to   FOREIGN KEY (to_currency)   REFERENCES currencies (code),
      CONSTRAINT ck_exchange_rates_pair CHECK (from_currency <> to_currency),
      CONSTRAINT ck_exchange_rates_rate CHECK (rate_e10 > 0),
      CONSTRAINT ck_exchange_rates_date CHECK (rate_date IS strftime('%Y-%m-%d', rate_date)),
      CONSTRAINT uq_exchange_rates_pair_date UNIQUE (from_currency, to_currency, rate_date)
    ) STRICT
    """,
    """
    CREATE TABLE transaction_rates (
      transaction_id  INTEGER NOT NULL,
      from_currency   TEXT NOT NULL,
      to_currency     TEXT NOT NULL,
      rate_e10        INTEGER NOT NULL,
      rate_date       TEXT NOT NULL,
      source          TEXT NOT NULL,
      CONSTRAINT pk_transaction_rates PRIMARY KEY (transaction_id, from_currency, to_currency),
      CONSTRAINT fk_transaction_rates_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
      CONSTRAINT fk_transaction_rates_from FOREIGN KEY (from_currency) REFERENCES currencies (code),
      CONSTRAINT fk_transaction_rates_to   FOREIGN KEY (to_currency)   REFERENCES currencies (code),
      CONSTRAINT ck_transaction_rates_rate CHECK (rate_e10 > 0),
      CONSTRAINT ck_transaction_rates_date CHECK (rate_date IS strftime('%Y-%m-%d', rate_date))
    ) STRICT
    """,
)
CURRENCY_EXCHANGE = """
    INSERT INTO ledger_accounts (ledger_class, role, system_code, created_at)
    VALUES ('equity', 'system', 'currency_exchange', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
"""


def upgrade() -> None:
    for statement in (*STRUCTURE, CURRENCY_EXCHANGE):
        op.execute(statement)
