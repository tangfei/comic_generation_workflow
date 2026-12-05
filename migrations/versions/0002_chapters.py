"""Independent book chapter production records."""

import sqlalchemy as sa
from alembic import op

revision = "0002_chapters"
down_revision = "0001_platform"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chapters",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("book_id", sa.String(80), nullable=False),
        sa.Column("project_id", sa.String(80), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
    )
    op.create_index("ix_chapters_book_id", "chapters", ["book_id"])
    op.create_index("ix_chapters_project_id", "chapters", ["project_id"])


def downgrade():
    op.drop_table("chapters")
