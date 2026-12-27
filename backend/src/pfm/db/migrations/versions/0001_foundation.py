"""Identity of the database, and settings"""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE database_info (
          id                INTEGER PRIMARY KEY NOT NULL,
          database_uuid     TEXT NOT NULL,
          environment       TEXT NOT NULL,
          last_app_version  TEXT NOT NULL,
          created_at        TEXT NOT NULL,
          CONSTRAINT ck_database_info_single_row CHECK (id = 1),
          CONSTRAINT ck_database_info_environment
            CHECK (environment IN ('development', 'test', 'production'))
        ) STRICT
    """)
    op.execute("""
        CREATE TRIGGER trg_database_info_identity_is_fixed
        BEFORE UPDATE OF id, database_uuid, environment, created_at ON database_info
        BEGIN
          SELECT RAISE(ABORT, 'the identity of a database cannot be changed');
        END
    """)
    op.execute("""
        CREATE TRIGGER trg_database_info_is_permanent
        BEFORE DELETE ON database_info
        BEGIN
          SELECT RAISE(ABORT, 'the identity of a database cannot be deleted');
        END
    """)
    op.execute("""
        CREATE TABLE app_settings (
          key         TEXT PRIMARY KEY NOT NULL,
          value_json  TEXT NOT NULL,
          updated_at  TEXT NOT NULL,
          CONSTRAINT ck_app_settings_json CHECK (json_valid(value_json))
        ) STRICT
    """)
