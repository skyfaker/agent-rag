from __future__ import annotations

import asyncio
import hashlib
from typing import Protocol, Sequence

from ..models import Chunk
from ..service.model_client import EmbeddingModel
from ..service.vector_store import VectorRecord, VectorStore
from .profile import IndexProfile


class IndexSink(Protocol):
    name: str

    async def delete_file(self, file_id: int, profile: IndexProfile) -> None:
        ...

    async def index(self, chunks: Sequence[Chunk], profile: IndexProfile) -> None:
        ...


class ElasticsearchIndexSink:
    name = "elasticsearch"

    @staticmethod
    def _mappings() -> dict:
        """Keep identifiers numeric in ES so filters match the SQL contract."""
        return {
            "properties": {
                "chunk_id": {"type": "keyword"},
                "workspace_id": {"type": "integer"},
                "file_id": {"type": "integer"},
                "file_version_id": {"type": "integer"},
                "text": {"type": "text"},
                "page_number": {"type": "integer"},
                "section_title": {"type": "text"},
                "file_name": {"type": "keyword"},
                "index_profile_id": {"type": "keyword"},
                "embedding_space_id": {"type": "keyword"},
            }
        }

    async def delete_file(self, file_id: int, profile: IndexProfile) -> None:
        from elasticsearch import AsyncElasticsearch

        from ..config import settings

        if not settings.elasticsearch_url:
            return
        client = AsyncElasticsearch(settings.elasticsearch_url)
        try:
            if not await client.indices.exists(index=profile.keyword_index):
                return
            await client.delete_by_query(
                index=profile.keyword_index,
                query={
                    "bool": {
                        "should": [
                            {"term": {"file_id": file_id}},
                            {"term": {"file_id": str(file_id)}},
                            {"term": {"file_id.keyword": str(file_id)}},
                        ],
                        "minimum_should_match": 1,
                    }
                },
                conflicts="proceed",
                refresh=True,
            )
        finally:
            await client.close()

    async def index(self, chunks: Sequence[Chunk], profile: IndexProfile) -> None:
        from elasticsearch import AsyncElasticsearch

        from ..config import settings
        from ..observability import ensure_trace_id, logger

        if not settings.elasticsearch_url or not chunks:
            ensure_trace_id()
            logger.warning(
                "[keyword index] [skipped] configured={} chunk_count={}",
                bool(settings.elasticsearch_url),
                len(chunks),
            )
            return
        ensure_trace_id()
        logger.info(
            "[keyword index] [started] chunk_count={} index={}",
            len(chunks),
            profile.keyword_index,
        )
        client = AsyncElasticsearch(settings.elasticsearch_url)
        try:
            if not await client.indices.exists(index=profile.keyword_index):
                logger.info(
                    "[keyword index] [create_started] index={}",
                    profile.keyword_index,
                )
                await client.indices.create(index=profile.keyword_index, mappings=self._mappings())
                logger.info(
                    "[keyword index] [create_completed] index={}",
                    profile.keyword_index,
                )
            for chunk in chunks:
                chunk_key = getattr(chunk, "chunk_key", None) or str(chunk.id)
                await client.index(
                    index=profile.keyword_index,
                    id=chunk_key,
                    document={
                        "chunk_id": chunk_key,
                        "workspace_id": chunk.workspace_id,
                        "file_id": chunk.file_id,
                        "file_version_id": chunk.file_version_id,
                        "text": chunk.text,
                        "page_number": chunk.page_number,
                        "section_title": chunk.section_title,
                        "file_name": chunk.metadata_json.get("file_name", ""),
                        "index_profile_id": profile.id,
                        "embedding_space_id": profile.embedding_space_id,
                    },
                )
            logger.info(
                "[keyword index] [completed] chunk_count={} index={}",
                len(chunks),
                profile.keyword_index,
            )
        finally:
            await client.close()


class VectorIndexSink:
    """Generate vectors and delegate persistence to a bound VectorStore."""

    name = "milvus"

    def __init__(self, embedding_model: EmbeddingModel, vector_store: VectorStore, use_runtime_settings: bool = False) -> None:
        self.embedding_model = embedding_model
        self.vector_store = vector_store
        self.use_runtime_settings = use_runtime_settings

    async def delete_file(self, file_id: int, profile: IndexProfile) -> None:
        from ..observability import ensure_trace_id, logger

        ensure_trace_id()
        logger.info(
            "[milvus delete] [started] file_id={} collection={}",
            file_id,
            profile.vector_collection,
        )
        self.vector_store.validate_profile(profile)
        await asyncio.to_thread(self.vector_store.delete_file, file_id, profile)
        logger.info(
            "[milvus delete] [completed] file_id={} collection={}",
            file_id,
            profile.vector_collection,
        )

    async def index(self, chunks: Sequence[Chunk], profile: IndexProfile) -> None:
        if not chunks:
            return
        from ..observability import ensure_trace_id, logger

        if self.use_runtime_settings:
            from ..service.model_client import default_embedding_model

            self.embedding_model = default_embedding_model()

        ensure_trace_id()
        self.validate_profile(profile)
        logger.info(
            "[milvus index] [embedding_started] chunk_count={} model={} profile_id={}",
            len(chunks),
            self.embedding_model.model_name,
            profile.id,
        )
        vectors = await self.embedding_model.embed_documents([chunk.text for chunk in chunks])
        vector_count = sum(1 for vector in vectors if vector)
        logger.info(
            "[milvus index] [embedding_completed] chunk_count={} vector_count={} profile_id={}",
            len(chunks),
            vector_count,
            profile.id,
        )
        records = []
        for chunk, vector in zip(chunks, vectors):
            if not vector:
                continue
            profile.validate_vector(vector)
            chunk_key = getattr(chunk, "chunk_key", None) or str(chunk.id)
            records.append(
                VectorRecord(
                    id=self._numeric_id(chunk_key, profile.id),
                    vector=vector,
                    chunk_id=chunk_key,
                    workspace_id=str(chunk.workspace_id),
                    file_id=str(chunk.file_id),
                    file_version_id=str(chunk.file_version_id),
                    index_profile_id=profile.id,
                    embedding_space_id=profile.embedding_space_id,
                )
            )
        if records:
            logger.info(
                "[milvus index] [upsert_started] record_count={} collection={} profile_id={}",
                len(records),
                profile.vector_collection,
                profile.id,
            )
            await asyncio.to_thread(self.vector_store.upsert, records, profile)
            logger.info(
                "[milvus index] [upsert_completed] record_count={} collection={} profile_id={}",
                len(records),
                profile.vector_collection,
                profile.id,
            )
        else:
            logger.warning(
                "[milvus index] [skipped] reason=no_vectors chunk_count={} profile_id={}",
                len(chunks),
                profile.id,
            )

    def validate_profile(self, profile: IndexProfile) -> None:
        if self.use_runtime_settings:
            from ..service.model_client import default_embedding_model

            self.embedding_model = default_embedding_model()
        self.vector_store.validate_profile(profile)
        if self.embedding_model.model_name and self.embedding_model.model_name != profile.embedding_model:
            raise ValueError(
                f"embedding 模型不匹配：profile={profile.embedding_model}, "
                f"model={self.embedding_model.model_name}"
            )
        if self.embedding_model.dimension and self.embedding_model.dimension != profile.embedding_dimension:
            raise ValueError(
                f"embedding 维度不匹配：profile={profile.embedding_dimension}, "
                f"model={self.embedding_model.dimension}"
            )

    @staticmethod
    def _numeric_id(chunk_key: str, profile_id: str) -> int:
        return int(hashlib.sha256(f"{profile_id}:{chunk_key}".encode()).hexdigest()[:15], 16)
