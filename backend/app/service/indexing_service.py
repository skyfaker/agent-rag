from __future__ import annotations

import asyncio
from typing import Sequence

from ..models import Chunk
from ..observability import ensure_trace_id, logger
from ..rag.indexers import IndexSink
from ..rag.profile import IndexProfileRegistry


class IndexingService:
    """Application-facing orchestration of the configured RAG index sinks."""

    def __init__(self, profiles: IndexProfileRegistry, sinks: list[IndexSink]) -> None:
        self.profiles = profiles
        self.sinks = sinks

    async def delete_file(self, file_id: int, profile_id: str | None = None) -> None:
        ensure_trace_id()
        selected = self.profiles.get(profile_id)
        logger.info(
            "[index cleanup] [started] file_id={} profile_id={} sink_count={}",
            file_id,
            selected.id,
            len(self.sinks),
        )
        try:
            await asyncio.gather(*(sink.delete_file(file_id, selected) for sink in self.sinks))
        except Exception:
            logger.exception("[index cleanup] [failed] file_id={} profile_id={}", file_id, selected.id)
            raise
        logger.info("[index cleanup] [completed] file_id={} profile_id={}", file_id, selected.id)

    async def index(self, chunks: Sequence[Chunk], profile_id: str | None = None) -> None:
        if not chunks:
            return
        ensure_trace_id()
        selected = self.profiles.get(profile_id)
        logger.info(
            "[index write] [started] chunk_count={} profile_id={} sink_count={}",
            len(chunks),
            selected.id,
            len(self.sinks),
        )
        try:
            for sink in self.sinks:
                validate = getattr(sink, "validate_profile", None)
                if validate:
                    validate(selected)
            async def index_sink(sink: IndexSink) -> None:
                sink_name = getattr(sink, "name", sink.__class__.__name__)
                logger.info(
                    "[index sink] [started] sink={} chunk_count={} profile_id={}",
                    sink_name,
                    len(chunks),
                    selected.id,
                )
                try:
                    await sink.index(chunks, selected)
                except Exception:
                    logger.exception(
                        "[index sink] [failed] sink={} profile_id={}",
                        sink_name,
                        selected.id,
                    )
                    raise
                logger.info(
                    "[index sink] [completed] sink={} chunk_count={} profile_id={}",
                    sink_name,
                    len(chunks),
                    selected.id,
                )

            await asyncio.gather(*(index_sink(sink) for sink in self.sinks))
        except Exception:
            logger.exception("[index write] [failed] profile_id={}", selected.id)
            raise
        logger.info("[index write] [completed] chunk_count={} profile_id={}", len(chunks), selected.id)

__all__ = ["IndexingService"]
