import asyncio
import hashlib
from collections.abc import Coroutine
from typing import Any

from sqlalchemy import delete, select, update

from ..db import SessionLocal
from ..models import Chunk, FileAsset, FileVersion, Task
from ..observability import configure_logging, logger, trace_context
from ..rag.parser import extract_text, split_text
from ..service.container import indexing_service
from ..service.runtime_settings import ensure_runtime_settings
from ..storage import storage
from ..utils import require_int_id
from .celery_app import celery_app


configure_logging()


_worker_event_loop: asyncio.AbstractEventLoop | None = None


def _run_in_worker_event_loop(coroutine: Coroutine[Any, Any, None]) -> None:
    """Run Celery's async task on one loop for the lifetime of a worker process.

    ``asyncio.run`` creates and closes a loop for every task. That is unsafe
    with SQLAlchemy's asyncpg pool because a pooled connection can be reused by
    the next task while still bound to the previous (already closed) loop.
    Celery processes tasks sequentially within each worker process, so keeping
    one loop per process preserves the connection/loop ownership.
    """
    global _worker_event_loop
    if _worker_event_loop is None or _worker_event_loop.is_closed():
        _worker_event_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_worker_event_loop)
    _worker_event_loop.run_until_complete(coroutine)


async def ingest_file(file_id: int | str, task_id: int | str | None = None) -> None:
    # Celery serializes task arguments and old queued messages may still carry
    # numeric ids as strings. Normalize them before any SQLAlchemy lookup.
    file_id = require_int_id(file_id, "file_id")
    task_id = require_int_id(task_id, "task_id") if task_id is not None else None
    async with SessionLocal() as db:
        task = await db.get(Task, task_id) if task_id else None
        trace_id = (task.payload or {}).get("trace_id") if task else None
        with trace_context(trace_id):
            await ensure_runtime_settings(db)
            logger.info(
                "[knowledge ingest] [started] file_id={} task_id={} task_status={}",
                file_id,
                task_id,
                task.status if task else None,
            )
            file = await db.get(FileAsset, file_id)
            if not file:
                logger.warning("knowledge ingest skipped because file was not found file_id={}", file_id)
                return
            logger.info(
                "[knowledge ingest] [file_loaded] file_id={} object_key={} status={}",
                file.id,
                file.object_key,
                file.status,
            )
            profile_id = (task.payload or {}).get("profile_id") if task else None
            await db.refresh(file)
            if file.status.startswith("deleting"):
                logger.info("knowledge ingest skipped because file is deleting file_id={}", file_id)
                return
            try:
                if task:
                    task.status, task.message, task.progress = "running", "解析文件", 20
                changed = await db.execute(
                    update(FileAsset)
                    .where(FileAsset.id == file_id, ~FileAsset.status.like("deleting%"))
                    .values(status="parsing")
                )
                if changed.rowcount != 1:
                    await db.rollback()
                    logger.info("knowledge ingest stopped before parsing file_id={}", file_id)
                    return
                await db.commit()
                logger.info(
                    "[knowledge ingest] [parsing_started] file_id={} status=parsing",
                    file_id,
                )

                logger.info(
                    "[knowledge ingest] [storage_get_started] file_id={} object_key={}",
                    file_id,
                    file.object_key,
                )
                data = storage.get(file.object_key)
                logger.info(
                    "[knowledge ingest] [storage_get_completed] file_id={} size={}",
                    file_id,
                    len(data),
                )
                version = (await db.execute(select(FileVersion).where(FileVersion.file_id == file.id).order_by(FileVersion.version.desc()))).scalars().first()
                if not version:
                    raise ValueError("文件版本不存在")

                profile = indexing_service.profiles.get(profile_id)
                logger.info(
                    "[knowledge ingest] [parser_started] file_id={} version={} profile_id={}",
                    file_id,
                    version.version,
                    profile.id,
                )
                chunks: list[Chunk] = []
                pages = extract_text(file.name, data)
                for page in pages:
                    for index, text in enumerate(split_text(page["text"], profile.chunk_size, profile.chunk_overlap)):
                        chunk_key = hashlib.sha256(f"{version.id}:{page['page']}:{index}:{text}".encode()).hexdigest()
                        chunks.append(Chunk(chunk_key=chunk_key, file=file, file_version=version, workspace_id=file.workspace_id, text=text, page_number=page["page"], metadata_json={"file_name": file.name}))

                logger.info(
                    "[knowledge ingest] [parser_completed] file_id={} version={} page_count={} chunk_count={}",
                    file_id,
                    version.version,
                    len(pages),
                    len(chunks),
                )

                await db.execute(delete(Chunk).where(Chunk.file_id == file.id))
                db.add_all(chunks)
                await db.flush()
                logger.info(
                    "[knowledge ingest] [chunks_persisted] file_id={} chunk_count={}",
                    file_id,
                    len(chunks),
                )
                if task:
                    task.status, task.message, task.progress = "running", f"向量化 {len(chunks)} 个文本块", 60
                changed = await db.execute(
                    update(FileAsset)
                    .where(FileAsset.id == file_id, ~FileAsset.status.like("deleting%"))
                    .values(status="vectorizing")
                )
                if changed.rowcount != 1:
                    await db.rollback()
                    logger.info("knowledge ingest stopped before vectorization file_id={}", file_id)
                    return
                await db.commit()
                logger.info(
                    "[knowledge ingest] [vectorizing_started] file_id={} chunk_count={} status=vectorizing",
                    file_id,
                    len(chunks),
                )

                # The delete endpoint may have marked this file while parsing.
                current = await db.get(FileAsset, file_id)
                if not current:
                    logger.info("knowledge ingest stopped because file disappeared file_id={}", file_id)
                    return
                await db.refresh(current)
                if current.status.startswith("deleting"):
                    logger.info("knowledge ingest stopped because file is deleting file_id={}", file_id)
                    return
                logger.info("knowledge vectorization started file_id={} profile_id={}", file_id, profile_id)
                await indexing_service.delete_file(file.id, profile_id)
                await indexing_service.index(chunks, profile_id)
                logger.info(
                    "[knowledge ingest] [index_sinks_completed] file_id={} chunk_count={} profile_id={}",
                    file_id,
                    len(chunks),
                    profile_id,
                )

                # Clean up an index written concurrently with a delete request.
                current = await db.get(FileAsset, file_id)
                if not current:
                    await indexing_service.delete_file(file_id, profile_id)
                    logger.info("knowledge index cleaned after concurrent deletion file_id={}", file_id)
                    return
                await db.refresh(current)
                if current.status.startswith("deleting"):
                    await indexing_service.delete_file(file_id, profile_id)
                    logger.info("knowledge index cleaned for deleting file_id={}", file_id)
                    return
                changed = await db.execute(
                    update(FileAsset)
                    .where(FileAsset.id == file_id, FileAsset.status == "vectorizing")
                    .values(status="completed")
                )
                if changed.rowcount != 1:
                    await db.rollback()
                    await indexing_service.delete_file(file_id, profile_id)
                    logger.info("knowledge ingest stopped after status race file_id={}", file_id)
                    return
                if task:
                    task.status, task.message, task.progress = "completed", "索引完成", 100
                await db.commit()
                logger.info(
                    "[knowledge ingest] [completed] file_id={} task_id={} chunk_count={} status=completed",
                    file_id,
                    task_id,
                    len(chunks),
                )
            except Exception as exc:
                logger.exception("knowledge ingest failed file_id={} task_id={}", file_id, task_id)
                current = await db.get(FileAsset, file_id)
                if current:
                    changed = await db.execute(
                        update(FileAsset)
                        .where(FileAsset.id == file_id, ~FileAsset.status.like("deleting%"))
                        .values(status="failed")
                    )
                    if task:
                        task.status, task.message, task.error = "failed", "索引失败", str(exc)
                    if changed.rowcount:
                        await db.commit()
                    else:
                        await db.rollback()
                raise


@celery_app.task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def ingest_file_task(self, file_id: int | str, task_id: int | str) -> None:
    logger.info("celery knowledge ingest received file_id={} task_id={}", file_id, task_id)
    _run_in_worker_event_loop(ingest_file(file_id, task_id))
