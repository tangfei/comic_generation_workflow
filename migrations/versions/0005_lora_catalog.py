"""Persist LoRA registrations separately from model weight files."""

import sqlalchemy as sa
from alembic import op

revision = "0005_lora_catalog"
down_revision = "0004_chapter_soft_delete"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "loras",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("filename", sa.String(400), nullable=False, unique=True),
        sa.Column("family", sa.String(40), nullable=False),
        sa.Column("purpose", sa.String(30), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("deleted_at", sa.Float(), nullable=True),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
    )
    op.create_index("ix_loras_deleted_at", "loras", ["deleted_at"])


def downgrade():
    op.drop_index("ix_loras_deleted_at", table_name="loras")
    op.drop_table("loras")
