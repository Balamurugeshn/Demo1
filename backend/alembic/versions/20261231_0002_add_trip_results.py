"""Add persisted trip results."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261231_0002"
down_revision = "20261231_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tripresult",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("weather_data", sa.JSON(), nullable=False),
        sa.Column("budget_data", sa.JSON(), nullable=False),
        sa.Column("final_plan", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["trip_id"], ["trip.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tripresult_trip_id", "tripresult", ["trip_id"])


def downgrade() -> None:
    op.drop_index("ix_tripresult_trip_id", table_name="tripresult")
    op.drop_table("tripresult")
