from __future__ import annotations

import asyncio
from typing import Any, Protocol

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Chunk, Workspace
from ..service.model_client import EmbeddingModel
from ..service.vector_store import VectorStore
from .profile import IndexProfile
from .retrieval_models import Evidence, RetrievalQuery


class Retriever(Protocol):
    name: str

    async def search(self, db: AsyncSession, query: RetrievalQuery) -> list[Evidence]:
        ...


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class ElasticsearchRetriever:
    name = "elasticsearch"

    async def search(self, db: AsyncSession, query: RetrievalQuery) -> list[Evidence]:
        del db
        if self.name not in query.sources:
            return []
        profile = self._profile(query)
        try:
            from elasticsearch import AsyncElasticsearch

            from ..config import settings

            if not settings.elasticsearch_url:
                return []
            client = AsyncElasticsearch(settings.elasticsearch_url)
            profile_filter = {
                "bool": {
                    "should": [
                        {"term": {"index_profile_id": profile.id}},
                        {"term": {"index_profile_id.keyword": profile.id}},
                    ],
                    "minimum_should_match": 1,
                }
            }
            body: dict[str, Any] = {
                "size": query.limit,
                "query": {
                    "bool": {
                        "must": [{"match": {"text": query.text}}],
                        "filter": [profile_filter],
                    }
                },
            }
            if query.workspace_ids is not None:
                if not query.workspace_ids:
                    return []
                body["query"]["bool"]["filter"].append(
                    {
                        "bool": {
                            "should": [
                                {"terms": {"workspace_id": list(query.workspace_ids)}},
                                {"terms": {"workspace_id.keyword": [str(item) for item in query.workspace_ids]}},
                            ],
                            "minimum_should_match": 1,
                        }
                    }
                )
            elif query.workspace_id is not None:
                body["query"]["bool"]["filter"].append(
                    {
                        "bool": {
                            "should": [
                                {"term": {"workspace_id": query.workspace_id}},
                                {"term": {"workspace_id": str(query.workspace_id)}},
                                {"term": {"workspace_id.keyword": str(query.workspace_id)}},
                            ],
                            "minimum_should_match": 1,
                        }
                    }
                )
            try:
                response = await client.search(index=profile.keyword_index, body=body)
            finally:
                await client.close()
            return [self._evidence(hit["_source"], hit.get("_score", 0)) for hit in response["hits"]["hits"]]
        except Exception as exc:
            from ..observability import logger

            logger.warning("[keyword search] [failed] index={} error={}", profile.keyword_index, str(exc))
            return []

    @staticmethod
    def _profile(query: RetrievalQuery) -> IndexProfile:
        if not query.profile:
            raise ValueError("检索必须绑定 IndexProfile")
        return query.profile

    @staticmethod
    def _evidence(source: dict[str, Any], score: float) -> Evidence:
        return Evidence(
            chunk_id=source["chunk_id"],
            file_id=_int_or_none(source.get("file_id")),
            workspace_id=_int_or_none(source.get("workspace_id")),
            text=source.get("text", ""),
            score=score,
            source="elasticsearch",
            file_name=source.get("file_name", ""),
            page_number=source.get("page_number"),
            section_title=source.get("section_title"),
            metadata={"index_profile_id": source.get("index_profile_id")},
        )


class MilvusRetriever:
    name = "milvus"

    def __init__(self, embedding_model: EmbeddingModel, vector_store: VectorStore, use_runtime_settings: bool = False) -> None:
        self.embedding_model = embedding_model
        self.vector_store = vector_store
        self.use_runtime_settings = use_runtime_settings

    async def search(self, db: AsyncSession, query: RetrievalQuery) -> list[Evidence]:
        if self.name not in query.sources:
            return []
        if self.use_runtime_settings:
            from ..service.model_client import default_embedding_model

            self.embedding_model = default_embedding_model()
        profile = self._profile(query)
        try:
            self._validate_binding(profile)
            vector = await self.embedding_model.embed_query(query.text)
            if not vector:
                return []
            profile.validate_vector(vector)
            matches = await asyncio.to_thread(
                self.vector_store.search,
                vector,
                query.workspace_id,
                query.limit,
                profile,
                query.workspace_ids,
            )
            chunk_ids = [item["chunk_id"] for item in matches if item.get("chunk_id")]
            if not chunk_ids:
                return []
            rows = (await db.execute(select(Chunk).where(Chunk.chunk_key.in_(chunk_ids)))).scalars().all()
            by_id = {row.chunk_key: row for row in rows}
            return [
                self._evidence(by_id[item["chunk_id"]], item.get("score", 0), profile)
                for item in matches
                if item.get("chunk_id") in by_id
            ]
        except Exception as exc:
            from ..observability import logger

            logger.warning("[vector search] [failed] profile_id={} error={}", profile.id, str(exc))
            return []

    def _validate_binding(self, profile: IndexProfile) -> None:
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
    def _profile(query: RetrievalQuery) -> IndexProfile:
        if not query.profile:
            raise ValueError("检索必须绑定 IndexProfile")
        return query.profile

    @staticmethod
    def _evidence(row: Chunk, score: float, profile: IndexProfile) -> Evidence:
        return Evidence(
            chunk_id=row.chunk_key,
            file_id=row.file_id,
            workspace_id=row.workspace_id,
            text=row.text,
            score=score,
            source="milvus",
            file_name=row.metadata_json.get("file_name", ""),
            page_number=row.page_number,
            section_title=row.section_title,
            metadata={
                "index_profile_id": profile.id,
                "embedding_space_id": profile.embedding_space_id,
            },
        )


class ResultFusion:
    """Fuse heterogeneous result scores using Reciprocal Rank Fusion."""

    def __init__(self, k: int = 60) -> None:
        self.k = k

    def fuse(self, result_sets: list[list[Evidence]], limit: int) -> list[Evidence]:
        merged: dict[str, Evidence] = {}
        scores: dict[str, float] = {}
        sources: dict[str, set[str]] = {}
        for result_set in result_sets:
            for rank, evidence in enumerate(result_set, start=1):
                scores[evidence.chunk_id] = scores.get(evidence.chunk_id, 0.0) + 1 / (self.k + rank)
                sources.setdefault(evidence.chunk_id, set()).add(evidence.source)
                merged.setdefault(evidence.chunk_id, evidence)
        for chunk_id, evidence in merged.items():
            evidence.score = scores[chunk_id]
            evidence.source = "+".join(sorted(sources[chunk_id]))
            evidence.metadata["fusion_score"] = evidence.score
        return sorted(merged.values(), key=lambda item: item.score, reverse=True)[:limit]


class HybridRetriever:
    def __init__(
        self,
        keyword_retriever: Retriever,
        vector_retriever: Retriever,
        fusion: ResultFusion | None = None,
    ) -> None:
        self.keyword_retriever = keyword_retriever
        self.vector_retriever = vector_retriever
        self.fusion = fusion or ResultFusion()

    async def search(self, db: AsyncSession, query: RetrievalQuery) -> list[Evidence]:
        keyword_results, vector_results = await asyncio.gather(
            self.keyword_retriever.search(db, query),
            self.vector_retriever.search(db, query),
            return_exceptions=True,
        )
        from ..observability import logger

        normalized_results: list[list[Evidence]] = []
        for retriever, result in zip(
            (self.keyword_retriever, self.vector_retriever),
            (keyword_results, vector_results),
        ):
            if isinstance(result, Exception):
                logger.warning("[hybrid retrieval] [source_failed] source={} error={}", retriever.name, str(result))
                normalized_results.append([])
            else:
                normalized_results.append(result)
        results = self.fusion.fuse(normalized_results, query.limit)
        if results:
            return results
        return await self._database_fallback(db, query)

    async def _database_fallback(self, db: AsyncSession, query: RetrievalQuery) -> list[Evidence]:
        if not query.text.strip():
            return []
        terms = [term for term in query.text.split() if len(term) > 1][:6]
        conditions = [Chunk.text.ilike(f"%{term}%") for term in terms] or [Chunk.text.ilike(f"%{query.text}%")]
        statement = select(Chunk).where(or_(*conditions)).limit(query.limit)
        if query.workspace_ids is not None:
            if not query.workspace_ids:
                return []
            statement = statement.where(Chunk.workspace_id.in_(query.workspace_ids))
        elif query.workspace_id is not None:
            workspace = await db.get(Workspace, query.workspace_id)
            if not workspace:
                return []
            statement = statement.where(Chunk.workspace_id == workspace.id)
        rows = (await db.execute(statement)).scalars().all()
        return [
            Evidence(
                chunk_id=row.chunk_key,
                file_id=row.file_id,
                workspace_id=row.workspace_id,
                text=row.text,
                score=1.0,
                source="postgresql-fallback",
                file_name=row.metadata_json.get("file_name", ""),
                page_number=row.page_number,
                section_title=row.section_title,
            )
            for row in rows
        ]
