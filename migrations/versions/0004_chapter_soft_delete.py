"""Chapter soft deletion, preserving the book source and generated assets."""

import sqlalchemy as sa
from alembic import op

revision = "0004_chapter_soft_delete"
down_revision = "0003_soft_delete"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chapters", sa.Column("deleted_at", sa.Float(), nullable=True))
    op.create_index("ix_chapters_deleted_at", "chapters", ["deleted_at"])


def downgrade():
    op.drop_index("ix_chapters_deleted_at", table_name="chapters")
    op.drop_column("chapters", "deleted_at")
