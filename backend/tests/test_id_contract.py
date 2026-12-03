from sqlalchemy import Integer

from app.models import (
    Agent,
    AgentRun,
    AuditLog,
    Chunk,
    Conversation,
    FileAsset,
    FileVersion,
    Folder,
    IdempotencyRecord,
    Memory,
    Message,
    Task,
    TodoItem,
    Workspace,
)
from app.utils import file_object_key, require_int_id


def test_business_models_use_integer_primary_keys_without_public_ids() -> None:
    models = [
        Workspace,
        FileAsset,
        Folder,
        FileVersion,
        Chunk,
        Agent,
        Conversation,
        Message,
        Task,
        Memory,
        AgentRun,
        AuditLog,
        IdempotencyRecord,
        TodoItem,
    ]

    for model in models:
        assert isinstance(model.__table__.c.id.type, Integer)
        assert "public_id" not in model.__table__.c


def test_chunk_key_is_separate_stable_index_identifier() -> None:
    chunk = Chunk.__table__
    assert isinstance(chunk.c.id.type, Integer)
    assert chunk.c.chunk_key.unique is True
    assert chunk.c.chunk_key.index is True


def test_polymorphic_resource_references_are_integers() -> None:
    assert isinstance(AuditLog.__table__.c.resource_id.type, Integer)
    assert isinstance(IdempotencyRecord.__table__.c.resource_id.type, Integer)


def test_external_numeric_ids_are_normalized_before_database_use() -> None:
    assert require_int_id("42", "file_id") == 42
    assert file_object_key(3, 42, "notes.md", 2) == "workspaces/3/files/42/versions/2/notes.md"


def test_legacy_non_numeric_ids_fail_before_database_use() -> None:
    import pytest

    with pytest.raises(ValueError, match="file_id"):
        require_int_id("legacy-uuid", "file_id")
