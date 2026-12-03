import pytest
from sqlalchemy import select

from app.config import settings
from app.models import AuditLog, FileAsset, FileVersion, Task, Workspace
from app.observability import trace_context
from app.schemas import FileWriteRequest
from app.service.file_service import FileService


class Storage:
    def __init__(self):
        self.objects = {}

    def put(self, key, data, content_type):
        self.objects[key] = data

    def get(self, key):
        return self.objects[key]

    def delete(self, key):
        self.objects.pop(key, None)


@pytest.mark.asyncio
async def test_upload_starts_in_uploading_state_and_creates_ingest_task(db_session, monkeypatch) -> None:
    workspace = Workspace(name="file-lifecycle")
    db_session.add(workspace)
    await db_session.commit()
    service = FileService(Storage())
    dispatched = []

    async def dispatch(file_id, task_id):
        dispatched.append((file_id, task_id))

    monkeypatch.setattr(service, "_dispatch_ingest", dispatch)
    with trace_context("knowledge-trace-001"):
        asset = await service.upload(db_session, workspace.id, "report.pdf", b"pdf bytes")

    assert asset.status == "uploading"
    task = (await db_session.execute(select(Task).where(Task.kind == "ingest"))).scalars().one()
    assert task.payload["file_id"] == asset.id
    assert task.payload["trace_id"] == "knowledge-trace-001"
    assert task.status == "queued"
    assert dispatched == [(asset.id, task.id)]


@pytest.mark.asyncio
async def test_inline_ingest_failure_returns_failed_file_state(db_session, monkeypatch) -> None:
    workspace = Workspace(name="inline-ingest-failure")
    db_session.add(workspace)
    await db_session.commit()
    service = FileService(Storage())
    monkeypatch.setattr(settings, "tasks_mode", "inline")

    async def failed_dispatch(file_id, task_id):
        asset = await db_session.get(FileAsset, file_id)
        task = await db_session.get(Task, task_id)
        asset.status = "failed"
        task.status = "failed"
        task.error = "invalid pdf"
        await db_session.commit()
        raise ValueError("invalid pdf")

    monkeypatch.setattr(service, "_dispatch_ingest", failed_dispatch)
    asset = await service.upload(db_session, workspace.id, "broken.pdf", b"not a pdf")

    assert asset.status == "failed"
    task = (await db_session.execute(select(Task).where(Task.file_id == asset.id))).scalars().one()
    assert task.status == "failed"
    assert task.error == "invalid pdf"


@pytest.mark.asyncio
async def test_inline_reindex_failure_returns_failed_task_state(db_session, monkeypatch) -> None:
    workspace = Workspace(name="inline-reindex-failure")
    asset = FileAsset(
        workspace=workspace,
        name="broken.pdf",
        object_key="broken.pdf",
        status="failed",
    )
    db_session.add_all([workspace, asset])
    await db_session.commit()
    await db_session.refresh(asset)
    service = FileService(Storage())
    monkeypatch.setattr(settings, "tasks_mode", "inline")

    async def failed_dispatch(file_id, task_id):
        current = await db_session.get(FileAsset, file_id)
        task = await db_session.get(Task, task_id)
        current.status = "failed"
        task.status = "failed"
        task.error = "invalid pdf"
        await db_session.commit()
        raise ValueError("invalid pdf")

    monkeypatch.setattr(service, "_dispatch_ingest", failed_dispatch)
    task = await service.reindex(db_session, asset.id)

    assert task.status == "failed"
    assert task.error == "invalid pdf"
    await db_session.refresh(asset)
    assert asset.status == "failed"


@pytest.mark.asyncio
async def test_write_content_creates_new_version_and_restarts_ingestion(db_session, monkeypatch) -> None:
    workspace = Workspace(name="file-version")
    storage = Storage()
    service = FileService(storage)
    db_session.add(workspace)
    await db_session.commit()
    monkeypatch.setattr(service, "_dispatch_ingest", lambda file_id, task_id: _noop())
    asset = await service.save_file(db_session, "notes.txt", b"old", workspace.id, "upload")

    updated = await service.write_content(
        db_session,
        asset.id,
        FileWriteRequest(content="new", confirm=True),
        workspace.id,
    )
    versions = (
        await db_session.execute(select(FileVersion).where(FileVersion.file_id == asset.id).order_by(FileVersion.version))
    ).scalars().all()
    assert updated.status == "uploading"
    assert updated.size == 3
    assert [version.version for version in versions] == [1, 2]
    audit = (await db_session.execute(select(AuditLog).where(AuditLog.action == "file.write"))).scalars().one()
    assert audit.detail["confirmed"] is True


async def _noop():
    return None


@pytest.mark.asyncio
async def test_delete_failure_restores_previous_file_status(db_session, monkeypatch) -> None:
    workspace = Workspace(name="file-rollback")
    asset = FileAsset(
        workspace=workspace,
        name="report.pdf",
        object_key="report.pdf",
        status="completed",
    )
    db_session.add_all([workspace, asset])
    await db_session.commit()
    service = FileService(Storage())

    class BrokenIndex:
        async def delete_file(self, file_id, profile_id):
            raise RuntimeError("index unavailable")

    monkeypatch.setattr("app.service.container.indexing_service", BrokenIndex())
    with pytest.raises(RuntimeError, match="index unavailable"):
        await service.delete(db_session, asset.id)

    await db_session.refresh(asset)
    assert asset.status == "completed"
