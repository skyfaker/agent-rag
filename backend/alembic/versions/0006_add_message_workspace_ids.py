"""Persist the effective knowledge-base scope for every conversation message."""

from alembic import op
import sqlalchemy as sa


revision = "0006_message_workspace_ids"
down_revision = "0005_model_prompt_configs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("messages")}
    if "workspace_ids" not in columns:
        # Nullable keeps legacy rows distinguishable from a new turn that
        # explicitly selected no knowledge bases (workspace_ids=[]).
        op.add_column("messages", sa.Column("workspace_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("messages")}
    if "workspace_ids" in columns:
        op.drop_column("messages", "workspace_ids")
