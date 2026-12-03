import pytest

from app.service.model_client import EmbeddingModel
from app.rag.indexers import VectorIndexSink
from app.rag.profile import IndexProfile
from app.rag.retrieval_models import Evidence
from app.rag.retrievers import ResultFusion
from app.rag.search import Searcher
from app.service.vector_store import VectorRecord, VectorStore


class FakeEmbeddingModel(EmbeddingModel):
    def __init__(self, value: list[float]) -> None:
        self.value = value
        self.calls: list[str] = []

    async def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        return self.value


class FakeVectorStore(VectorStore):
    def __init__(self) -> None:
        self.records: list[VectorRecord] = []

    def delete_file(self, file_id: str, profile: IndexProfile) -> None:
        self.records = [record for record in self.records if record.file_id != file_id]

    def upsert(self, records: list[VectorRecord], profile: IndexProfile) -> None:
        self.records.extend(records)

    def search(self, vector: list[float], workspace_id: str | None, limit: int, profile: IndexProfile) -> list[dict]:
        return []


@pytest.mark.asyncio
async def test_searcher_accepts_call_time_embedding_model() -> None:
    bound = FakeEmbeddingModel([1.0])
    override = FakeEmbeddingModel([2.0])
    searcher = Searcher(embedding_model=bound)

    result = await searcher.embed("question", embedding_model=override)

    assert result == [2.0]
    assert override.calls == ["question"]
    assert bound.calls == []


@pytest.mark.asyncio
async def test_searcher_binds_vectorization_and_storage_independently() -> None:
    embedding = FakeEmbeddingModel([0.1, 0.2])
    store = FakeVectorStore()
    sink = VectorIndexSink(embedding, store)
    profile = IndexProfile(id="test", embedding_model="", embedding_dimension=2)

    class Chunk:
        id = "chunk-1"
        file_id = "file-1"
        file_version_id = "version-1"
        workspace_id = "workspace-1"
        text = "content"

    await sink.index([Chunk()], profile)

    assert len(store.records) == 1
    assert store.records[0].chunk_id == "chunk-1"
    assert store.records[0].vector == [0.1, 0.2]


def test_result_fusion_deduplicates_and_prefers_cross_source_hits() -> None:
    fusion = ResultFusion(k=1)
    shared = Evidence("shared", "file", "workspace", "same", 10, "elasticsearch")
    shared_vector = Evidence("shared", "file", "workspace", "same", 10, "milvus")
    keyword_only = Evidence("keyword", "file", "workspace", "keyword", 9, "elasticsearch")
    vector_only = Evidence("vector", "file", "workspace", "vector", 8, "milvus")

    results = fusion.fuse(
        [[shared, keyword_only], [shared_vector, vector_only]],
        limit=3,
    )

    assert [item.chunk_id for item in results] == ["shared", "keyword", "vector"]
    assert results[0].source == "elasticsearch+milvus"
