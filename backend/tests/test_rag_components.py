import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models import Chunk, FileAsset, FileVersion, Workspace
from app.rag.indexers import VectorIndexSink
from app.rag.parser import PdfParser, ParserRegistry, _liteparse_extract, looks_like_html, split_text
from app.rag.profile import IndexProfile
from app.rag.retrieval_models import RetrievalQuery
from app.rag.retrievers import HybridRetriever
from app.service.model_client import EmbeddingModel
from app.service.retrieval_service import RetrievalService
from app.service.vector_store import VectorRecord, VectorStore


class Embedding(EmbeddingModel):
    def __init__(self, value=None):
        self.value = value or [0.1, 0.2]

    async def embed(self, text: str):
        return self.value


class Store(VectorStore):
    def __init__(self):
        self.records: list[VectorRecord] = []
        self.deleted: list[str] = []

    def delete_file(self, file_id, profile):
        self.deleted.append(file_id)
        self.records = [item for item in self.records if item.file_id != file_id]

    def upsert(self, records, profile):
        self.records.extend(records)

    def search(self, vector, workspace_id, limit, profile):
        return []


def test_parser_registry_and_pdf_parser_reject_invalid_bytes() -> None:
    parser = PdfParser()
    assert parser.supports("report.pdf", "application/pdf")
    assert not parser.supports("report.txt", "text/plain")
    with pytest.raises(Exception):
        parser.parse(b"not a pdf")
    assert looks_like_html(b"\\<!DOCTYPE html><html>login</html>")
    with pytest.raises(ValueError, match="HTML"):
        parser.parse(b"<!DOCTYPE html><html>login</html>")
    with pytest.raises(ValueError):
        ParserRegistry().resolve("report.txt")


def test_split_text_handles_empty_and_short_text() -> None:
    assert split_text("", 100, 10) == []
    assert split_text("short", 100, 10) == ["short"]


def test_liteparse_extract_reads_page_markdown(monkeypatch) -> None:
    page = SimpleNamespace(
        markdown="## 标题\n\n| 列 | 值 |\n| --- | --- |\n| A | B |",
        page_num=3,
        text_items=[SimpleNamespace(text="不应使用的纯文本")],
    )

    class FakeLiteParse:
        def __init__(self, **kwargs):
            assert kwargs["output_format"] == "markdown"

        def parse(self, data):
            assert data == b"document"
            return SimpleNamespace(pages=[page], text="不应使用 result.text")

    monkeypatch.setitem(sys.modules, "liteparse", SimpleNamespace(LiteParse=FakeLiteParse))

    assert _liteparse_extract(b"document") == [{"text": page.markdown, "page": 3}]


@pytest.mark.asyncio
async def test_vector_index_sink_skips_missing_vectors_and_validates_dimensions() -> None:
    embedding = Embedding(value=[0.1, 0.2])
    store = Store()
    sink = VectorIndexSink(embedding, store)
    profile = IndexProfile(id="p", embedding_model="", embedding_dimension=2)

    class Item:
        id = "chunk"
        file_id = "file"
        file_version_id = "version"
        workspace_id = "workspace"
        text = "content"

    await sink.index([Item()], profile)
    assert store.records[0].chunk_id == "chunk"

    sink.embedding_model = Embedding(value=[0.1])
    with pytest.raises(ValueError, match="维度"):
        await sink.index([Item()], profile)


@pytest.mark.asyncio
async def test_hybrid_retriever_database_fallback(db_session) -> None:
    workspace = Workspace(name="rag")
    other_workspace = Workspace(name="rag-other")
    asset = FileAsset(workspace=workspace, name="a.pdf", object_key="a")
    other_asset = FileAsset(workspace=other_workspace, name="b.pdf", object_key="b")
    version = FileVersion(file=asset, version=1, object_key="a", content_hash="hash")
    other_version = FileVersion(file=other_asset, version=1, object_key="b", content_hash="hash-2")
    chunk = Chunk(chunk_key="chunk-rag", file=asset, file_version=version, workspace=workspace, text="半导体供应链分析")
    other_chunk = Chunk(chunk_key="chunk-rag-other", file=other_asset, file_version=other_version, workspace=other_workspace, text="半导体供应链分析")
    db_session.add_all([workspace, other_workspace, asset, other_asset, version, other_version, chunk, other_chunk])
    await db_session.commit()

    class EmptyRetriever:
        async def search(self, db, query):
            return []

    retriever = HybridRetriever(EmptyRetriever(), EmptyRetriever())
    result = await retriever.search(
        db_session,
        RetrievalQuery(text="半导体", workspace_id=workspace.id, limit=5),
    )
    assert [item.chunk_id for item in result] == ["chunk-rag"]

    multi_result = await retriever.search(
        db_session,
        RetrievalQuery(text="半导体", workspace_ids=(workspace.id, other_workspace.id), limit=5),
    )
    assert {item.chunk_id for item in multi_result} == {"chunk-rag", "chunk-rag-other"}

    assert await retriever.search(db_session, RetrievalQuery(text="半导体", workspace_ids=(), limit=5)) == []


@pytest.mark.asyncio
async def test_retrieval_service_binds_profile(db_session) -> None:
    class Empty:
        async def search(self, db, query):
            return []

    from app.rag.profile import IndexProfileRegistry

    service = RetrievalService(HybridRetriever(Empty(), Empty()), IndexProfileRegistry())
    # An empty in-memory database exercises profile binding without requiring
    # Elasticsearch or Milvus.
    assert await service.search(db_session, "") == []
