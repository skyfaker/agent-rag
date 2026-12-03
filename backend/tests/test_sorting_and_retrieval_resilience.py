from datetime import datetime, timedelta, timezone

import pytest

from app.models import FileAsset, Workspace
from app.rag.retrieval_models import Evidence, RetrievalQuery
from app.rag.retrievers import HybridRetriever
from app.service.file_service import FileService


class NoopStorage:
    pass


@pytest.mark.asyncio
async def test_file_list_supports_name_time_and_category_sorting(db_session) -> None:
    workspace = Workspace(name="sort-workspace")
    db_session.add(workspace)
    await db_session.commit()
    now = datetime.now(timezone.utc)
    db_session.add_all([
        FileAsset(
            workspace=workspace,
            name="z-report.pdf",
            object_key="z",
            mime_type="application/pdf",
            size=10,
            created_at=now - timedelta(days=2),
            updated_at=now - timedelta(days=1),
        ),
        FileAsset(
            workspace=workspace,
            name="a-notes.txt",
            object_key="a",
            mime_type="text/plain",
            size=20,
            created_at=now - timedelta(days=1),
            updated_at=now,
        ),
    ])
    await db_session.commit()
    service = FileService(NoopStorage())
    assert [item.name for item in await service.list(db_session, workspace.id, sort_by="name", sort_order="asc")] == [
        "a-notes.txt",
        "z-report.pdf",
    ]
    assert [item.name for item in await service.list(db_session, workspace.id, sort_by="updated_at", sort_order="desc")] == [
        "a-notes.txt",
        "z-report.pdf",
    ]
    assert [item.name for item in await service.list(db_session, workspace.id, sort_by="mime_type", sort_order="asc")] == [
        "z-report.pdf",
        "a-notes.txt",
    ]


@pytest.mark.asyncio
async def test_hybrid_retrieval_keeps_healthy_source_when_other_fails(db_session) -> None:
    evidence = Evidence(
        chunk_id="healthy",
        file_id=1,
        workspace_id=1,
        text="healthy result",
        score=1.0,
        source="milvus",
    )

    class Failing:
        name = "elasticsearch"

        async def search(self, db, query):
            raise RuntimeError("ES unavailable")

    class Healthy:
        name = "milvus"

        async def search(self, db, query):
            return [evidence]

    result = await HybridRetriever(Failing(), Healthy()).search(
        db_session,
        RetrievalQuery(text="healthy", sources=("elasticsearch", "milvus")),
    )
    assert [item.chunk_id for item in result] == ["healthy"]


def test_elasticsearch_mapping_keeps_integer_ids() -> None:
    from app.rag.indexers import ElasticsearchIndexSink

    mappings = ElasticsearchIndexSink._mappings()["properties"]
    assert mappings["file_id"] == {"type": "integer"}
    assert mappings["workspace_id"] == {"type": "integer"}
    assert mappings["index_profile_id"] == {"type": "keyword"}
