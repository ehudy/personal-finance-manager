"""The demo mode has a database of its own kind

So its data and its backups can never take the place of real ones, nor the other way round.
"""

from alembic import op

from pfm.db.rebuild import rebuild_table

revision = "0011"
down_revision = "0010"

DATABASE_INFO = """
    CREATE TABLE {table} (
      id                INTEGER PRIMARY KEY NOT NULL,
      database_uuid     TEXT NOT NULL,
      environment       TEXT NOT NULL,
      last_app_version  TEXT NOT NULL,
      created_at        TEXT NOT NULL,
      CONSTRAINT ck_database_info_single_row CHECK (id = 1),
      CONSTRAINT ck_database_info_environment
        CHECK (environment IN ('development', 'test', 'demo', 'production'))
    ) STRICT
"""


def upgrade() -> None:
    rebuild_table(op.get_bind(), "database_info", DATABASE_INFO)
