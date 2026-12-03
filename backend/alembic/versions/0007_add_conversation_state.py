"""Add persisted sidebar state for conversations."""

from alembic import op
import sqlalchemy as sa


revision = "0007_conversation_state"
down_revision = "0006_message_workspace_ids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("conversations")}
    if "archived" not in columns:
        op.add_column(
            "conversations",
            sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "pinned" not in columns:
        op.add_column(
            "conversations",
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("conversations")}
    if "pinned" in columns:
        op.drop_column("conversations", "pinned")
    if "archived" in columns:
        op.drop_column("conversations", "archived")
