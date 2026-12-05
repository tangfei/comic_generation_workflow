"""Soft deletion of business documents, tasks and archived child records."""

import sqlalchemy as sa
from alembic import op

revision = "0003_soft_delete"
down_revision = "0002_chapters"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("documents", "tasks"):
        op.add_column(table, sa.Column("deleted_at", sa.Float(), nullable=True))
        op.create_index("ix_" + table + "_deleted_at", table, ["deleted_at"])
    op.create_table(
        "deleted_records",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("source_id", sa.String(160), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("deleted_at", sa.Float(), nullable=False),
    )
    for field in ("kind", "source_id", "deleted_at"):
        op.create_index("ix_deleted_records_" + field, "deleted_records", [field])


def downgrade():
    op.drop_table("deleted_records")
    for table in ("tasks", "documents"):
        op.drop_index("ix_" + table + "_deleted_at", table_name=table)
        op.drop_column(table, "deleted_at")
