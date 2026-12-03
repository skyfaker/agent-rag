"""Persist multiple knowledge-base selections on conversations."""

from alembic import op
import sqlalchemy as sa


revision = "0004_conv_workspace_ids"
down_revision = "0003_add_todos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("conversations")}
    if "workspace_ids" not in columns:
        op.add_column(
            "conversations",
            sa.Column("workspace_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("conversations")}
    if "workspace_ids" in columns:
        op.drop_column("conversations", "workspace_ids")
