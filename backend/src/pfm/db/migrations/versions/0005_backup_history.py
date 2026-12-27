"""The backups that were made. The reminder counts the entries after the last one

What each column is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE backup_history (
          id                   INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
          kind                 TEXT NOT NULL,
          file_name            TEXT NOT NULL,
          size_bytes           INTEGER NOT NULL,
          sha256               TEXT NOT NULL,
          app_version          TEXT NOT NULL,
          schema_version       TEXT NOT NULL,
          last_transaction_id  INTEGER NOT NULL,
          created_at           TEXT NOT NULL,
          CONSTRAINT ck_backup_history_kind CHECK (kind IN ('full', 'portable')),
          CONSTRAINT ck_backup_history_sha256 CHECK (length(sha256) = 64)
        ) STRICT
    """)
