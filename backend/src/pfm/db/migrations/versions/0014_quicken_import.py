"""The report of an import from Quicken

What the column is for is explained in docs/schema/proposed_schema.sql.
"""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE import_batches ADD COLUMN report_json TEXT
          CONSTRAINT ck_import_batches_report CHECK (report_json IS NULL OR json_valid(report_json))
    """)
