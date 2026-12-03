from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..observability import compact_for_log, ensure_trace_id, logger
from ..rag.profile import IndexProfileRegistry
from ..rag.retrieval_models import RetrievalQuery
from ..rag.retrievers import HybridRetriever


class RetrievalService:
    """Application-facing retrieval facade; infrastructure stays in rag/."""

    def __init__(self, retriever: HybridRetriever, profiles: IndexProfileRegistry) -> None:
        self.retriever = retriever
        self.profiles = profiles

    async def search(
        self,
        db: AsyncSession,
        query: str,
        workspace_id: int | None = None,
        limit: int = 8,
        profile_id: str | None = None,
        sources: list[str] | None = None,
        workspace_ids: list[int] | None = None,
    ) -> list[dict]:
        ensure_trace_id()
        profile = self.profiles.get(profile_id)
        normalized_sources = tuple(sources or ("elasticsearch", "milvus"))
        normalized_workspace_ids = None if workspace_ids is None else tuple(dict.fromkeys(workspace_ids))
        unknown_sources = set(normalized_sources) - {"elasticsearch", "milvus"}
        if unknown_sources:
            raise ValueError(f"未知的检索来源：{', '.join(sorted(unknown_sources))}")
        safe_limit = min(max(limit, 1), 20)
        logger.info(
            "[knowledge retrieval] [started] workspace_id={} workspace_ids={} query_chars={} limit={} profile_id={} sources={}",
            workspace_id,
            normalized_workspace_ids,
            len(query),
            safe_limit,
            profile.id,
            normalized_sources,
        )
        logger.debug(
            "[knowledge retrieval] [input] query={} workspace_id={} workspace_ids={} limit={} profile_id={} sources={}",
            compact_for_log(query),
            workspace_id,
            normalized_workspace_ids,
            safe_limit,
            profile.id,
            normalized_sources,
        )
        try:
            result = await self.retriever.search(
                db,
                RetrievalQuery(
                    text=query.strip(),
                    workspace_id=workspace_id,
                    workspace_ids=normalized_workspace_ids,
                    limit=safe_limit,
                    profile=profile,
                    sources=normalized_sources,
                ),
            )
        except Exception:
            logger.exception("[knowledge retrieval] [failed] workspace_id={}", workspace_id)
            raise
        evidence = [item.as_dict() for item in result]
        logger.debug(
            "[knowledge retrieval] [results] evidence_count={} evidence={}",
            len(evidence),
            compact_for_log(evidence),
        )
        logger.info("[knowledge retrieval] [completed] evidence_count={}", len(evidence))
        return evidence
