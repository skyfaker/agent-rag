"""Persist runtime model and prompt configurations."""

from alembic import op
import sqlalchemy as sa


revision = "0005_model_prompt_configs"
down_revision = "0004_conv_workspace_ids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "model_configs" not in tables:
        op.create_table(
            "model_configs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("kind", sa.String(length=30), nullable=False),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column("base_url", sa.String(length=1000), nullable=False),
            sa.Column("api_key", sa.String(length=1000), nullable=False),
            sa.Column("model", sa.String(length=300), nullable=False),
            sa.Column("dimension", sa.Integer(), nullable=True),
            sa.Column("config", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("is_default", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("kind", "name", name="uq_model_configs_kind_name"),
        )
    if "prompt_configs" not in tables:
        op.create_table(
            "prompt_configs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column("prompt_type", sa.String(length=30), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("variables", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("is_default", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name"),
        )

    model_indexes = {item["name"] for item in inspector.get_indexes("model_configs")}
    for name, column in (
        ("ix_model_configs_kind", "kind"),
        ("ix_model_configs_enabled", "enabled"),
        ("ix_model_configs_is_default", "is_default"),
    ):
        if name not in model_indexes:
            op.create_index(name, "model_configs", [column], unique=False)

    prompt_indexes = {item["name"] for item in inspector.get_indexes("prompt_configs")}
    for name, column in (
        ("ix_prompt_configs_prompt_type", "prompt_type"),
        ("ix_prompt_configs_enabled", "enabled"),
        ("ix_prompt_configs_is_default", "is_default"),
    ):
        if name not in prompt_indexes:
            op.create_index(name, "prompt_configs", [column], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table, indexes in (
        (
            "prompt_configs",
            ("ix_prompt_configs_is_default", "ix_prompt_configs_enabled", "ix_prompt_configs_prompt_type"),
        ),
        ("model_configs", ("ix_model_configs_is_default", "ix_model_configs_enabled", "ix_model_configs_kind")),
    ):
        if table not in inspector.get_table_names():
            continue
        existing = {item["name"] for item in inspector.get_indexes(table)}
        for name in indexes:
            if name in existing:
                op.drop_index(name, table_name=table)
        op.drop_table(table)
