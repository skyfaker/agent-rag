from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from ..config import settings

DEFAULT_INDEX_PROFILE_ID = "default-pdf-qwen3-embedding"


@dataclass(frozen=True)
class IndexProfile:
    """Immutable contract shared by indexing and retrieval.

    A vector is only meaningful inside the embedding space that produced it.
    Keeping the model, dimensions, preprocessing and collection together
    prevents indexing with one model and querying with another one.
    """

    id: str
    embedding_model: str
    embedding_dimension: int
    embedding_normalization: str = "none"
    embedding_instruction: str | None = None
    chunker_name: str = "sentence"
    chunker_version: str = "1"
    chunk_size: int = 1200
    chunk_overlap: int = 160
    vector_backend: str = "milvus"
    vector_collection: str = "knowledge_chunks"
    vector_metric: str = "COSINE"
    keyword_backend: str = "elasticsearch"
    keyword_index: str = "knowledge-chunks"
    schema_version: int = 1

    @property
    def embedding_space_id(self) -> str:
        payload = {
            "embedding_model": self.embedding_model,
            "embedding_dimension": self.embedding_dimension,
            "embedding_normalization": self.embedding_normalization,
            "embedding_instruction": self.embedding_instruction,
        }
        value = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]

    @property
    def fingerprint(self) -> str:
        value = json.dumps(self.__dict__, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]

    def validate_vector(self, vector: list[float]) -> None:
        if len(vector) != self.embedding_dimension:
            raise ValueError(
                f"向量维度不匹配：profile={self.embedding_dimension}, actual={len(vector)}"
            )


def default_index_profile() -> IndexProfile:
    from ..service.runtime_settings import get_runtime_settings

    embedding = get_runtime_settings()["embedding"]
    return IndexProfile(
        id=DEFAULT_INDEX_PROFILE_ID,
        embedding_model=str(embedding.get("model") or settings.embedding_model),
        embedding_dimension=int(embedding.get("dimension") or settings.embedding_dim),
        vector_collection=settings.milvus_collection,
        keyword_index=settings.elasticsearch_index,
    )


class IndexProfileRegistry:
    def __init__(self, profiles: list[IndexProfile] | None = None) -> None:
        self._profiles = {profile.id: profile for profile in profiles or [default_index_profile()]}

    def register(self, profile: IndexProfile) -> None:
        self._profiles[profile.id] = profile

    def get(self, profile_id: str | None = None) -> IndexProfile:
        if DEFAULT_INDEX_PROFILE_ID in self._profiles:
            # The default profile follows the editable runtime embedding
            # settings so indexing and retrieval keep the same vector contract.
            self._profiles[DEFAULT_INDEX_PROFILE_ID] = default_index_profile()
        if profile_id:
            try:
                return self._profiles[profile_id]
            except KeyError as exc:
                raise ValueError(f"未知的索引配置：{profile_id}") from exc
        return next(iter(self._profiles.values()))

    def list(self) -> list[IndexProfile]:
        return list(self._profiles.values())
