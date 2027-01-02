"""Persist Eden chat conversations for travel-planning context."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20270102_0003"
down_revision = "20261231_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chatconversation",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("messages", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("chatconversation")
