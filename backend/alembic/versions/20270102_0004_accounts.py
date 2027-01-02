from alembic import op
import sqlalchemy as sa

revision = "20270102_0004"
down_revision = "20270102_0003"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("account", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("google_sub", sa.String(), unique=True),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("preferences", sa.JSON(), nullable=False))
    for table in ("trip", "chatconversation"):
        op.add_column(table, sa.Column("user_id", sa.Uuid(), nullable=True))
        op.create_foreign_key("fk_" + table + "_account", table, "account", ["user_id"], ["id"])
        op.create_index("ix_" + table + "_user_id", table, ["user_id"])

def downgrade():
    for table in ("trip", "chatconversation"):
        op.drop_index("ix_" + table + "_user_id", table_name=table)
        op.drop_constraint("fk_" + table + "_account", table, type_="foreignkey")
        op.drop_column(table, "user_id")
    op.drop_table("account")
