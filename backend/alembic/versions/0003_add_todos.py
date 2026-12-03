"""Add Agent-manageable TODO items."""

from alembic import op
import sqlalchemy as sa


revision = "0003_add_todos"
down_revision = "0002_add_folders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "todos" not in inspector.get_table_names():
        op.create_table(
            "todos",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("conversation_id", sa.Integer(), nullable=True),
            sa.Column("title", sa.String(length=500), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    indexes = {item["name"] for item in inspector.get_indexes("todos")}
    if "ix_todos_workspace_id" not in indexes:
        op.create_index("ix_todos_workspace_id", "todos", ["workspace_id"], unique=False)
    if "ix_todos_conversation_id" not in indexes:
        op.create_index("ix_todos_conversation_id", "todos", ["conversation_id"], unique=False)
    if "ix_todos_status" not in indexes:
        op.create_index("ix_todos_status", "todos", ["status"], unique=False)
    if "ix_todos_priority" not in indexes:
        op.create_index("ix_todos_priority", "todos", ["priority"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "todos" not in inspector.get_table_names():
        return
    for name in (
        "ix_todos_priority",
        "ix_todos_status",
        "ix_todos_conversation_id",
        "ix_todos_workspace_id",
    ):
        if name in {item["name"] for item in inspector.get_indexes("todos")}: 
            op.drop_index(name, table_name="todos")
    op.drop_table("todos")
