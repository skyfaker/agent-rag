from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import AuditLog, Chunk, FileAsset, FileVersion, Task, Workspace
from ..observability import ensure_trace_id, logger
from ..rag.profile import DEFAULT_INDEX_PROFILE_ID
from ..schemas import FileWriteRequest
from .idempotency_service import idempotency_service
from .folder_service import folder_service
from ..storage import ObjectStorage, storage
from ..utils import NotFoundError, ServiceError, content_hash, file_content_type, file_object_key, is_pdf, is_writable_text_file, require_int_id


class FileService:
    def __init__(self, object_storage: ObjectStorage) -> None:
        self.storage = object_storage

    async def list(
        self,
        db: AsyncSession,
        workspace_id: int | None = None,
        status: str | None = None,
        source: str | None = None,
        limit: int = 100,
        folder_id: int | None = None,
        sort_by: Literal["name", "created_at", "updated_at", "size", "mime_type", "status"] = "updated_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> list[FileAsset]:
        sort_columns = {
            "name": FileAsset.name,
            "created_at": FileAsset.created_at,
            "updated_at": FileAsset.updated_at,
            "size": FileAsset.size,
            "mime_type": FileAsset.mime_type,
            "status": FileAsset.status,
        }
        sort_column = sort_columns[sort_by]
        ordering = sort_column.asc() if sort_order == "asc" else sort_column.desc()
        statement = select(FileAsset).order_by(ordering, FileAsset.id.asc()).limit(min(max(limit, 1), 500))
        if workspace_id is not None:
            workspace = await self._require_workspace(db, workspace_id)
            statement = statement.where(FileAsset.workspace_id == workspace.id)
        if folder_id is not None:
            if workspace_id is None:
                raise ServiceError("按文件夹查询必须提供 workspace_id")
            await folder_service.get_for_workspace(db, folder_id, workspace_id)
            statement = statement.where(FileAsset.folder_id == folder_id)
        if status:
            statement = statement.where(FileAsset.status == status)
        if source:
            statement = statement.where(FileAsset.source == source)
        return list((await db.execute(statement)).scalars().all())

    async def get(self, db: AsyncSession, file_id: int) -> FileAsset:
        return await self._get_file(db, file_id)

    async def versions(self, db: AsyncSession, file_id: int) -> list[FileVersion]:
        asset = await self._get_file(db, file_id)
        statement = select(FileVersion).where(FileVersion.file_id == asset.id).order_by(FileVersion.version.desc())
        return list((await db.execute(statement)).scalars().all())

    async def chunks(
        self,
        db: AsyncSession,
        file_id: int,
        version_number: int | None = None,
        page_number: int | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Chunk]:
        """Read persisted parser chunks for a file in deterministic order."""
        asset = await self._get_file(db, file_id)
        statement = select(Chunk).where(Chunk.file_id == asset.id)
        if version_number is not None:
            version = (
                await db.execute(
                    select(FileVersion.id).where(
                        FileVersion.file_id == asset.id,
                        FileVersion.version == version_number,
                    )
                )
            ).scalar_one_or_none()
            if not version:
                raise NotFoundError("文件版本不存在")
            statement = statement.where(Chunk.file_version_id == version)
        if page_number is not None:
            statement = statement.where(Chunk.page_number == page_number)
        statement = (
            statement.order_by(Chunk.page_number.asc(), Chunk.id.asc())
            .offset(max(offset, 0))
            .limit(min(max(limit, 1), 500))
        )
        # SQLAlchemy types ``ScalarResult.all()`` as ``Sequence``. Materialize
        # it explicitly because this service promises a mutable ``list``.
        result = list((await db.execute(statement)).scalars().all())
        logger.info(
            "knowledge chunks read file_id={} version_number={} page_number={} offset={} limit={} result_count={}",
            file_id,
            version_number,
            page_number,
            offset,
            limit,
            len(result),
        )
        return result

    async def read_version(self, db: AsyncSession, file_id: int, version_number: int) -> tuple[FileAsset, FileVersion, bytes]:
        asset = await self._get_file(db, file_id)
        version = (
            await db.execute(
                select(FileVersion).where(
                    FileVersion.file_id == asset.id, FileVersion.version == version_number
                )
            )
        ).scalars().first()
        if not version:
            raise NotFoundError("文件版本不存在")
        return asset, version, self.storage.get(version.object_key)

    async def upload(
        self,
        db: AsyncSession,
        workspace_id: int,
        filename: str,
        data: bytes,
        idempotency_key: str | None = None,
        folder_id: int | None = None,
    ) -> FileAsset:
        logger.info(
            "knowledge upload requested workspace_id={} filename={} size={}",
            workspace_id,
            filename,
            len(data),
        )
        await self._require_workspace(db, workspace_id)
        if not is_pdf(filename):
            raise ServiceError("当前仅支持 PDF 文件导入")
        from ..rag.parser import looks_like_html

        if looks_like_html(data):
            logger.warning(
                "[knowledge upload] [rejected] reason=html_content workspace_id={} filename={}",
                workspace_id,
                filename,
            )
            raise ServiceError("上传内容不是有效 PDF，而是 HTML 页面；请检查下载地址或上传内容")
        return await self.save_file(db, filename, data, workspace_id, "upload", idempotency_key, folder_id)

    async def import_directory(
        self,
        db: AsyncSession,
        workspace_id: int,
        idempotency_key: str | None = None,
    ) -> int:
        logger.info("knowledge directory import started workspace_id={}", workspace_id)
        await self._require_workspace(db, workspace_id)
        root = Path(settings.import_dir)
        if not root.exists():
            raise NotFoundError(f"导入目录不存在：{root}")
        imported = 0
        for path in root.rglob("*"):
            if path.is_file() and is_pdf(path.name):
                data = path.read_bytes()
                item_key = (
                    hashlib.sha256(f"{idempotency_key}:{path.relative_to(root)}".encode("utf-8")).hexdigest()
                    if idempotency_key
                    else None
                )
                await self.save_file(db, path.name, data, workspace_id, "directory", item_key)
                imported += 1
        logger.info("knowledge directory import completed workspace_id={} imported={}", workspace_id, imported)
        return imported

    async def save_file(
        self,
        db: AsyncSession,
        filename: str,
        data: bytes,
        workspace_id: int,
        source: str,
        idempotency_key: str | None = None,
        folder_id: int | None = None,
    ) -> FileAsset:
        trace_id = ensure_trace_id()
        workspace = await self._require_workspace(db, workspace_id)
        folder = await folder_service.get_for_workspace(db, folder_id, workspace.id) if folder_id is not None else None
        logger.info(
            "[knowledge upload] [workspace_validated] workspace_id={} filename={} source={}",
            workspace.id,
            filename,
            source,
        )
        record = await idempotency_service.begin(
            db,
            f"workspace:{workspace_id}:file:{source}",
            idempotency_key,
            {
                "filename": filename,
                "content_hash": content_hash(data),
                "source": source,
                "folder_id": folder_id,
            },
        )
        if record and record.status == "completed" and record.resource_id:
            asset = await db.get(FileAsset, record.resource_id)
            if asset:
                return asset
            raise ServiceError("幂等记录对应的文件不存在")
        if record and record.status == "running" and record.resource_id and record.response_json:
            raw_task_id = record.response_json.get("task_id")
            task_id = require_int_id(raw_task_id, "task_id") if raw_task_id is not None else None
            asset = await db.get(FileAsset, record.resource_id)
            if task_id and asset:
                try:
                    logger.info("knowledge upload dispatch resumed file_id={} task_id={}", asset.id, task_id)
                    await self._dispatch_ingest(asset.id, task_id)
                    await idempotency_service.complete(db, record, resource_type="file", resource_id=asset.id)
                    if settings.tasks_mode == "inline":
                        await db.refresh(asset)
                    return asset
                except Exception as exc:
                    await db.rollback()
                    await idempotency_service.fail(db, record, str(exc))
                    raise
        mime_type = file_content_type(filename)
        asset = FileAsset(
            workspace=workspace,
            folder=folder,
            name=filename,
            object_key="",
            mime_type=mime_type,
            size=len(data),
            status="uploading",
            source=source,
        )
        db.add(asset)
        await db.flush()
        object_key = file_object_key(workspace.id, asset.id, filename)
        asset.object_key = object_key
        logger.info(
            "[knowledge upload] [database_asset_allocated] file_id={} workspace_id={} object_key={} status={}",
            asset.id,
            workspace.id,
            object_key,
            asset.status,
        )
        dispatch_started = False
        try:
            logger.info(
                "[knowledge upload] [storage_put_started] file_id={} object_key={} size={}",
                asset.id,
                object_key,
                len(data),
            )
            self.storage.put(object_key, data, mime_type)
            logger.info(
                "[knowledge upload] [storage_put_completed] file_id={} object_key={}",
                asset.id,
                object_key,
            )
            version = FileVersion(file=asset, version=1, object_key=object_key, content_hash=content_hash(data), size=len(data))
            task = Task(
                file=asset,
                kind="ingest",
                payload={
                    "file_id": asset.id,
                    "profile_id": DEFAULT_INDEX_PROFILE_ID,
                    "trace_id": trace_id,
                },
                message="等待解析",
            )
            db.add_all([version, task])
            await db.commit()
            logger.info(
                "[knowledge upload] [database_task_persisted] file_id={} task_id={} status={} task_status={}",
                asset.id,
                task.id,
                asset.status,
                task.status,
            )
            if record:
                record.resource_type = "file"
                record.resource_id = asset.id
                record.response_json = {"file_id": asset.id, "task_id": task.id}
                await db.commit()
            logger.info(
                "[knowledge upload] [dispatch_ready] file_id={} task_id={} workspace_id={} source={} status={}",
                asset.id,
                task.id,
                workspace_id,
                source,
                asset.status,
            )
            dispatch_started = True
            await self._dispatch_ingest(asset.id, task.id)
            await idempotency_service.complete(db, record, resource_type="file", resource_id=asset.id)
            if settings.tasks_mode == "inline":
                await db.refresh(asset)
            return asset
        except Exception as exc:
            await db.rollback()
            # In inline mode the file row has already been committed before
            # parsing starts. ``ingest_file`` records parser/index failures as
            # failed, so return that durable state instead of turning an
            # otherwise successful upload into an unhandled HTTP 500.
            if dispatch_started and settings.tasks_mode == "inline":
                failed_asset = await db.get(FileAsset, asset.id)
                if failed_asset and failed_asset.status == "failed":
                    await idempotency_service.complete(
                        db,
                        record,
                        resource_type="file",
                        resource_id=failed_asset.id,
                    )
                    await db.refresh(failed_asset)
                    logger.warning(
                        "[knowledge upload] [ingest_failed] file_id={} task_id={} error={}",
                        failed_asset.id,
                        task.id,
                        str(exc),
                    )
                    return failed_asset
            await idempotency_service.fail(db, record, str(exc))
            raise

    async def move(self, db: AsyncSession, file_id: int, folder_id: int | None) -> FileAsset:
        """Move a file between the knowledge-base root and a top-level folder."""
        asset = await self._get_file(db, file_id)
        folder = (
            await folder_service.get_for_workspace(db, folder_id, asset.workspace_id)
            if folder_id is not None
            else None
        )
        asset.folder = folder
        await db.commit()
        await db.refresh(asset)
        logger.info(
            "knowledge file moved file_id={} workspace_id={} folder_id={}",
            asset.id,
            asset.workspace_id,
            folder_id,
        )
        return asset

    async def delete(
        self,
        db: AsyncSession,
        file_id: int,
        idempotency_key: str | None = None,
    ) -> None:
        """Delete a file and all of its database, storage, and index artifacts."""
        ensure_trace_id()
        record = await idempotency_service.begin(
            db,
            f"file:{file_id}:delete",
            idempotency_key,
            {"file_id": file_id},
        )
        if record and record.status == "completed":
            logger.info("knowledge file deletion replayed file_id={}", file_id)
            return

        try:
            asset = await self._get_file(db, file_id)
        except Exception as exc:
            await idempotency_service.fail(db, record, str(exc))
            raise
        logger.info("knowledge file deletion started file_id={} status={}", file_id, asset.status)

        # Mark the asset before touching external indexes. A worker that is
        # already running will observe this marker and avoid re-indexing it.
        previous_status = asset.status
        asset.status = "deleting"
        await db.commit()

        try:
            tasks = (await db.execute(select(Task).where(Task.kind == "ingest"))).scalars().all()
            file_tasks = [task for task in tasks if task.file_id == asset.id or (task.payload or {}).get("file_id") == asset.id]
            profile_ids = {(task.payload or {}).get("profile_id") or DEFAULT_INDEX_PROFILE_ID for task in file_tasks}
            if not profile_ids:
                profile_ids = {DEFAULT_INDEX_PROFILE_ID}

            from .container import indexing_service

            asset.status = "deleting_index"
            await db.commit()
            logger.info("[knowledge delete] [index_started] file_id={} profile_count={}", asset.id, len(profile_ids))
            for profile_id in profile_ids:
                await indexing_service.delete_file(asset.id, profile_id)

            asset.status = "deleting_storage"
            await db.commit()
            logger.info("[knowledge delete] [storage_started] file_id={}", asset.id)
            versions = (await db.execute(select(FileVersion).where(FileVersion.file_id == asset.id))).scalars().all()
            object_keys = {asset.object_key, *(version.object_key for version in versions)}
            for object_key in object_keys:
                self.storage.delete(object_key)

            asset.status = "deleting_database"
            await db.commit()
            logger.info("[knowledge delete] [database_started] file_id={}", asset.id)
            await db.execute(delete(Chunk).where(Chunk.file_id == asset.id))
            await db.execute(delete(FileVersion).where(FileVersion.file_id == asset.id))
            if file_tasks:
                await db.execute(delete(Task).where(Task.id.in_([task.id for task in file_tasks])))
            db.add(AuditLog(action="file.delete", resource_type="file", resource_id=asset.id, detail={"name": asset.name}))
            await db.delete(asset)
            await db.commit()
            await idempotency_service.complete(db, record, resource_type="file", resource_id=asset.id, response_status=204)
            logger.info("knowledge file deletion completed file_id={}", file_id)
        except Exception as exc:
            logger.exception("knowledge file deletion failed file_id={}", file_id)
            await db.rollback()
            asset = await db.get(FileAsset, file_id)
            if asset:
                asset.status = previous_status
                await db.commit()
            await idempotency_service.fail(db, record, str(exc))
            raise

    async def reindex(
        self,
        db: AsyncSession,
        file_id: int,
        idempotency_key: str | None = None,
    ) -> Task:
        trace_id = ensure_trace_id()
        record = await idempotency_service.begin(
            db,
            f"file:{file_id}:reindex",
            idempotency_key,
            {"file_id": file_id},
        )
        if record and record.status == "completed" and record.resource_id:
            task = await db.get(Task, record.resource_id)
            if task:
                logger.info("knowledge reindex replayed file_id={} task_id={}", file_id, task.id)
                return task
            raise ServiceError("幂等记录对应的重建任务不存在")
        if record and record.status == "running" and record.resource_type == "task" and record.resource_id:
            task = await db.get(Task, record.resource_id)
            if task:
                try:
                    logger.info("knowledge reindex dispatch resumed file_id={} task_id={}", file_id, task.id)
                    await self._dispatch_ingest(file_id, task.id)
                    await idempotency_service.complete(db, record, resource_type="task", resource_id=task.id)
                    await db.refresh(task)
                    return task
                except Exception as exc:
                    await db.rollback()
                    await idempotency_service.fail(db, record, str(exc))
                    raise

        dispatch_started = False
        task: Task | None = None
        try:
            asset = await self._get_file(db, file_id)
            task = Task(
                file=asset,
                kind="ingest",
                payload={"file_id": asset.id, "profile_id": DEFAULT_INDEX_PROFILE_ID, "trace_id": trace_id},
                message="等待重新解析",
            )
            asset.status = "parsing"
            db.add(task)
            await db.commit()
            if record:
                record.resource_type = "task"
                record.resource_id = task.id
                await db.commit()
            logger.info("knowledge reindex queued file_id={} task_id={}", asset.id, task.id)
            dispatch_started = True
            await self._dispatch_ingest(asset.id, task.id)
            await idempotency_service.complete(db, record, resource_type="task", resource_id=task.id)
            await db.refresh(task)
            return task
        except Exception as exc:
            await db.rollback()
            # The ingest worker persists parser/index failures as a failed
            # task. In inline mode return that durable task state so the
            # reindex endpoint remains useful for inspecting failures instead
            # of surfacing an unhandled HTTP 500.
            if dispatch_started and settings.tasks_mode == "inline" and task is not None:
                failed_task = await db.get(Task, task.id)
                if failed_task and failed_task.status == "failed":
                    await idempotency_service.complete(
                        db,
                        record,
                        resource_type="task",
                        resource_id=failed_task.id,
                    )
                    await db.refresh(failed_task)
                    logger.warning(
                        "[knowledge ingest] [reindex_failed] file_id={} task_id={} error={}",
                        file_id,
                        failed_task.id,
                        str(exc),
                    )
                    return failed_task
            await idempotency_service.fail(db, record, str(exc))
            raise

    async def read_content(
        self,
        db: AsyncSession,
        file_id: int,
        workspace_id: int | None = None,
    ) -> tuple[FileAsset, bytes]:
        asset = await self._get_file(db, file_id)
        self._check_workspace(asset, workspace_id)
        return asset, self.storage.get(asset.object_key)

    async def write_content(
        self,
        db: AsyncSession,
        file_id: int,
        payload: FileWriteRequest,
        workspace_id: int | None = None,
        idempotency_key: str | None = None,
    ) -> FileAsset:
        asset = await self._get_file(db, file_id)
        trace_id = ensure_trace_id()
        self._check_workspace(asset, workspace_id)
        if not is_writable_text_file(asset.name):
            raise ServiceError("首期仅支持 Markdown、TXT 和 HTML 写入")
        versions = (await db.execute(select(FileVersion).where(FileVersion.file_id == asset.id).order_by(FileVersion.version.desc()))).scalars().all()
        next_version = (versions[0].version if versions else 0) + 1
        record = await idempotency_service.begin(
            db,
            f"file:{file_id}:write",
            idempotency_key,
            {"file_id": file_id, "content_hash": content_hash(payload.content.encode("utf-8")), "confirm": payload.confirm},
        )
        if record and record.status == "completed" and record.resource_id:
            existing = await db.get(FileAsset, record.resource_id)
            if existing:
                logger.info("knowledge file write replayed file_id={}", file_id)
                return existing
            raise ServiceError("幂等记录对应的文件不存在")
        if record and record.status == "running" and record.resource_id and record.response_json:
            raw_task_id = record.response_json.get("task_id")
            task_id = require_int_id(raw_task_id, "task_id") if raw_task_id is not None else None
            if task_id:
                try:
                    logger.info("knowledge file write dispatch resumed file_id={} task_id={}", file_id, task_id)
                    await self._dispatch_ingest(asset.id, task_id)
                    await idempotency_service.complete(db, record, resource_type="file", resource_id=asset.id)
                    if settings.tasks_mode == "inline":
                        await db.refresh(asset)
                    return asset
                except Exception as exc:
                    await db.rollback()
                    await idempotency_service.fail(db, record, str(exc))
                    raise
        object_key = file_object_key(asset.workspace_id, asset.id, asset.name, next_version)
        data = payload.content.encode("utf-8")
        mime_type = file_content_type(asset.name)
        try:
            self.storage.put(object_key, data, mime_type)
            version = FileVersion(file=asset, version=next_version, object_key=object_key, content_hash=content_hash(data), size=len(data))
            task = Task(
                file=asset,
                kind="ingest",
                payload={
                    "file_id": asset.id,
                    "version": next_version,
                    "profile_id": DEFAULT_INDEX_PROFILE_ID,
                    "trace_id": trace_id,
                },
                message="等待重新索引",
            )
            asset.object_key, asset.size, asset.mime_type, asset.status = object_key, len(data), mime_type, "uploading"
            db.add_all([version, task, AuditLog(action="file.write", resource_type="file", resource_id=asset.id, detail={"version": next_version, "confirmed": payload.confirm})])
            await db.commit()
            if record:
                record.resource_type = "file"
                record.resource_id = asset.id
                record.response_json = {"file_id": asset.id, "task_id": task.id}
                await db.commit()
            logger.info(
                "knowledge file version written file_id={} version={} task_id={}",
                asset.id,
                next_version,
                task.id,
            )
            await self._dispatch_ingest(asset.id, task.id)
            await idempotency_service.complete(db, record, resource_type="file", resource_id=asset.id)
            if settings.tasks_mode == "inline":
                await db.refresh(asset)
            return asset
        except Exception as exc:
            await db.rollback()
            await idempotency_service.fail(db, record, str(exc))
            raise

    async def _dispatch_ingest(self, file_id: int, task_id: int) -> None:
        from ..workers.tasks import ingest_file, ingest_file_task

        ensure_trace_id()
        logger.info(
            "[knowledge ingest] [dispatch_started] file_id={} task_id={} mode={}",
            file_id,
            task_id,
            settings.tasks_mode,
        )
        if settings.tasks_mode == "inline":
            await ingest_file(file_id, task_id)
            logger.info(
                "[knowledge ingest] [dispatch_completed] file_id={} task_id={} mode=inline",
                file_id,
                task_id,
            )
        else:
            celery_result = ingest_file_task.delay(file_id, task_id)
            logger.info(
                "[knowledge ingest] [queued] file_id={} task_id={} broker=celery celery_task_id={}",
                file_id,
                task_id,
                celery_result.id,
            )

    @staticmethod
    async def _require_workspace(db: AsyncSession, workspace_id: int) -> Workspace:
        workspace = await db.get(Workspace, workspace_id)
        if not workspace:
            raise NotFoundError("工作区不存在")
        return workspace

    @staticmethod
    async def _get_file(db: AsyncSession, file_id: int) -> FileAsset:
        asset = await db.get(FileAsset, file_id)
        if not asset:
            raise NotFoundError("文件不存在")
        return asset

    @staticmethod
    def _check_workspace(asset: FileAsset, workspace_id: int | None) -> None:
        if workspace_id and asset.workspace_id != workspace_id:
            raise NotFoundError("工作区内不存在该文件")


file_service = FileService(storage)
