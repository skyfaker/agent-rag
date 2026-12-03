"""Compatibility facade for callers of the former Searcher API.

New application code should use ``retrieval_service`` and
``indexing_service`` directly.  This class intentionally contains no search
or indexing implementation.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from ..service.container import indexing_service, retrieval_service
from ..service.model_client import EmbeddingModel
from ..service.vector_store import VectorStore


class Searcher:
    def __init__(
        self,
        embedding_model: EmbeddingModel | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self.embedding_model = embedding_model
        self.vector_store = vector_store

    def bind_embedding_model(self, model: EmbeddingModel | None) -> "Searcher":
        self.embedding_model = model
        return self

    def bind_vector_store(self, store: VectorStore | None) -> "Searcher":
        self.vector_store = store
        return self

    async def embed(self, text: str, embedding_model: EmbeddingModel | None = None) -> list[float] | None:
        from ..service.container import embedding_model as default_model

        return await (embedding_model or self.embedding_model or default_model).embed(text)

    async def search(
        self,
        db: AsyncSession,
        query: str,
        workspace_id: int | None = None,
        limit: int = 8,
    ) -> list[dict]:
        return await retrieval_service.search(db, query, workspace_id, limit)

    async def index(
        self,
        chunks: list,
        *,
        embedding_model: EmbeddingModel | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        if embedding_model or vector_store or self.embedding_model or self.vector_store:
            from .indexers import ElasticsearchIndexSink, IndexingService, VectorIndexSink
            from .profile import IndexProfileRegistry

            from ..service.container import embedding_model as default_model
            from ..service.container import vector_store as default_store

            compatibility_service = IndexingService(
                IndexProfileRegistry(),
                [
                    ElasticsearchIndexSink(),
                    VectorIndexSink(embedding_model or self.embedding_model or default_model, vector_store or self.vector_store or default_store),
                ],
            )
            await compatibility_service.index(chunks)
            return
        await indexing_service.index(chunks)

    async def delete_file(self, file_id: int) -> None:
        await indexing_service.delete_file(file_id)


searcher = Searcher()
search_service = searcher

__all__ = ["Searcher", "searcher", "search_service"]
