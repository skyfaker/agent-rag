from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .profile import IndexProfile


@dataclass(frozen=True)
class RetrievalQuery:
    text: str
    workspace_id: int | None = None
    workspace_ids: tuple[int, ...] | None = None
    limit: int = 8
    profile: IndexProfile | None = None
    sources: tuple[str, ...] = ("elasticsearch", "milvus")


@dataclass
class Evidence:
    chunk_id: str
    file_id: int | None
    workspace_id: int | None
    text: str
    score: float
    source: str
    file_name: str = ""
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "file_id": self.file_id,
            "workspace_id": self.workspace_id,
            "text": self.text,
            "score": self.score,
            "source": self.source,
            "file_name": self.file_name,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "metadata": self.metadata,
        }
