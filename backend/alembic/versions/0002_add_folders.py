"""Add single-level knowledge-base folders and file ownership."""

from alembic import op
import sqlalchemy as sa


revision = "0002_add_folders"
down_revision = "0001_integer_public_ids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0001 rebuilds the development schema from the live model metadata. On a
    # fresh database that metadata already contains these objects; on a
    # database upgraded from the previous model they do not. Keep this
    # revision safe in both situations.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "folders" not in tables:
        op.create_table(
            "folders",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("workspace_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("workspace_id", "name", name="uq_folders_workspace_name"),
        )

    if "ix_folders_workspace_id" not in {item["name"] for item in inspector.get_indexes("folders")}:
        op.create_index("ix_folders_workspace_id", "folders", ["workspace_id"], unique=False)

    file_columns = {item["name"] for item in inspector.get_columns("files")}
    if "folder_id" not in file_columns:
        op.add_column("files", sa.Column("folder_id", sa.Integer(), nullable=True))

    if "ix_files_folder_id" not in {item["name"] for item in inspector.get_indexes("files")}:
        op.create_index("ix_files_folder_id", "files", ["folder_id"], unique=False)

    foreign_keys = inspector.get_foreign_keys("files")
    has_folder_fk = any(
        item.get("name") == "fk_files_folder_id_folders"
        or (item.get("referred_table") == "folders" and item.get("constrained_columns") == ["folder_id"])
        for item in foreign_keys
    )
    if not has_folder_fk:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("files", recreate="always") as batch:
                batch.create_foreign_key("fk_files_folder_id_folders", "folders", ["folder_id"], ["id"])
        else:
            op.create_foreign_key("fk_files_folder_id_folders", "files", "folders", ["folder_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_files_folder_id_folders", "files", type_="foreignkey")
    op.drop_index("ix_files_folder_id", table_name="files")
    op.drop_column("files", "folder_id")
    op.drop_index("ix_folders_workspace_id", table_name="folders")
    op.drop_table("folders")
