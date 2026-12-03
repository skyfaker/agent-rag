"""Rebuild the development schema with integer internals and public IDs.

This project is still using a development database. The old MVP schema used
string values as foreign keys in several tables, so an in-place alteration
would be more error-prone than recreating the small schema. Production data
must be migrated with an explicit backfill plan before this revision is used
there.
"""

from alembic import op

from app import models  # noqa: F401
from app.db import Base


revision = "0001_integer_public_ids"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
