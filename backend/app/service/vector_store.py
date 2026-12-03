from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Sequence
from typing import TYPE_CHECKING

from ..config import settings
from ..observability import ensure_trace_id, logger

if TYPE_CHECKING:
    from ..rag.profile import IndexProfile


@dataclass(frozen=True)
class VectorRecord:
    id: int
    vector: list[float]
    chunk_id: str
    workspace_id: str
    file_id: str
    file_version_id: str | None = None
    index_profile_id: str = ""
    embedding_space_id: str = ""


class VectorStore(ABC):
    """Vector persistence contract; model and collection come from a profile."""

    def validate_profile(self, profile: "IndexProfile") -> None:
        if profile.vector_backend != "milvus":
            raise ValueError(f"VectorStore 不支持后端：{profile.vector_backend}")

    @abstractmethod
    def delete_file(self, file_id: int, profile: "IndexProfile") -> None:
        raise NotImplementedError

    @abstractmethod
    def upsert(self, records: Sequence[VectorRecord], profile: "IndexProfile") -> None:
        raise NotImplementedError

    @abstractmethod
    def search(
        self,
        vector: list[float],
        workspace_id: int | None,
        limit: int,
        profile: "IndexProfile",
        workspace_ids: Sequence[int] | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError


class MilvusVectorStore(VectorStore):
    def __init__(self, uri: str | None = None, collection: str | None = None) -> None:
        self.uri = uri if uri is not None else settings.milvus_uri
        self.collection = collection
        self._client = None

    def _get_client(self):
        if not self.uri:
            return None
        if self._client is None:
            from pymilvus import MilvusClient

            self._client = MilvusClient(uri=self.uri)
        return self._client

    def delete_file(self, file_id: int, profile: "IndexProfile") -> None:
        client = self._get_client()
        collection = self._collection(profile)
        if client is not None and client.has_collection(collection):
            client.delete(collection_name=collection, filter=f'file_id == "{file_id}"')

    def upsert(self, records: Sequence[VectorRecord], profile: "IndexProfile") -> None:
        ensure_trace_id()
        client = self._get_client()
        if not records:
            logger.warning(
                "[milvus storage] [skipped] reason=no_records collection={}",
                self._collection(profile),
            )
            return
        if client is None:
            logger.warning(
                "[milvus storage] [skipped] reason=client_unavailable collection={}",
                self._collection(profile),
            )
            return
        profile.validate_vector(records[0].vector)
        self.validate_profile(profile)
        collection = self._collection(profile)
        rows = [
            {
                "id": record.id,
                "vector": record.vector,
                "chunk_id": record.chunk_id,
                "workspace_id": record.workspace_id,
                "file_id": record.file_id,
                "file_version_id": record.file_version_id,
                "index_profile_id": record.index_profile_id or profile.id,
                "embedding_space_id": record.embedding_space_id or profile.embedding_space_id,
            }
            for record in records
        ]
        if not client.has_collection(collection):
            logger.info(
                "[milvus storage] [collection_create_started] collection={} dimension={}",
                collection,
                profile.embedding_dimension,
            )
            client.create_collection(
                collection_name=collection,
                dimension=profile.embedding_dimension,
                metric_type=profile.vector_metric,
                consistency_level="Strong",
            )
            logger.info(
                "[milvus storage] [collection_create_completed] collection={}",
                collection,
            )
        logger.info(
            "[milvus storage] [insert_started] collection={} record_count={}",
            collection,
            len(rows),
        )
        client.insert(collection_name=collection, data=rows)
        logger.info(
            "[milvus storage] [insert_completed] collection={} record_count={}",
            collection,
            len(rows),
        )

    def search(
        self,
        vector: list[float],
        workspace_id: int | None,
        limit: int,
        profile: "IndexProfile",
        workspace_ids: Sequence[int] | None = None,
    ) -> list[dict[str, Any]]:
        client = self._get_client()
        self.validate_profile(profile)
        profile.validate_vector(vector)
        collection = self._collection(profile)
        if client is None or not client.has_collection(collection):
            return []
        filters = [f'index_profile_id == "{profile.id}"']
        if workspace_ids is not None:
            if not workspace_ids:
                return []
            workspace_filter = " or ".join(f'workspace_id == "{item}"' for item in workspace_ids)
            filters.insert(0, f"({workspace_filter})")
        elif workspace_id:
            filters.insert(0, f'workspace_id == "{workspace_id}"')
        hits = client.search(
            collection_name=collection,
            data=[vector],
            limit=limit,
            filter=" and ".join(filters),
            output_fields=["chunk_id", "workspace_id", "file_id", "file_version_id", "index_profile_id", "embedding_space_id"],
        )[0]
        return [
            {
                "chunk_id": (hit.get("entity") or {}).get("chunk_id", str(hit.get("id"))),
                "workspace_id": (hit.get("entity") or {}).get("workspace_id", workspace_id),
                "file_id": (hit.get("entity") or {}).get("file_id"),
                "file_version_id": (hit.get("entity") or {}).get("file_version_id"),
                "index_profile_id": (hit.get("entity") or {}).get("index_profile_id", profile.id),
                "embedding_space_id": (hit.get("entity") or {}).get("embedding_space_id", profile.embedding_space_id),
                "score": hit.get("distance", 0),
            }
            for hit in hits
        ]

    def _collection(self, profile: "IndexProfile") -> str:
        return self.collection or profile.vector_collection
