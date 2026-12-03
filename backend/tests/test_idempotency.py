import pytest
from sqlalchemy import select

from app.models import FileAsset, FileVersion, IdempotencyRecord, Task, Workspace
from app.schemas import FileWriteRequest
from app.service.file_service import FileService
from app.service.idempotency_service import idempotency_service
from app.utils import ServiceError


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
async def test_idempotency_record_replays_conflicts_and_reopens(db_session) -> None:
    first = await idempotency_service.begin(db_session, "test:mutation", "request-1", {"value": 1})
    assert first is not None
    assert first.id == 1

    await idempotency_service.complete(db_session, first, {"ok": True})
    replay = await idempotency_service.begin(db_session, "test:mutation", "request-1", {"value": 1})
    assert replay is not None
    assert replay.id == first.id
    assert replay.response_json == {"ok": True}

    with pytest.raises(ServiceError) as conflict:
        await idempotency_service.begin(db_session, "test:mutation", "request-1", {"value": 2})
    assert conflict.value.status_code == 409

    failed = await idempotency_service.begin(db_session, "test:mutation", "request-2", {"value": 2})
    assert failed is not None
    assert failed.id == 2
    await idempotency_service.fail(db_session, failed, "temporary failure")
    reopened = await idempotency_service.begin(db_session, "test:mutation", "request-2", {"value": 2})
    assert reopened is not None
    assert reopened.id == failed.id
    assert reopened.status == "running"


@pytest.mark.asyncio
async def test_upload_same_idempotency_key_creates_one_file(db_session, monkeypatch) -> None:
    workspace = Workspace(name="idempotent-upload")
    db_session.add(workspace)
    await db_session.commit()
    service = FileService(Storage())
    dispatched = []

    async def dispatch(file_id, task_id):
        dispatched.append((file_id, task_id))

    monkeypatch.setattr(service, "_dispatch_ingest", dispatch)
    first = await service.upload(db_session, workspace.id, "report.pdf", b"same", "upload-request-1")
    replay = await service.upload(db_session, workspace.id, "report.pdf", b"same", "upload-request-1")

    assert replay.id == first.id
    assert len(dispatched) == 1
    assert len((await db_session.execute(select(FileAsset))).scalars().all()) == 1
    assert len((await db_session.execute(select(FileVersion))).scalars().all()) == 1
    assert len((await db_session.execute(select(Task))).scalars().all()) == 1

    with pytest.raises(ServiceError) as conflict:
        await service.upload(db_session, workspace.id, "report.pdf", b"different", "upload-request-1")
    assert conflict.value.status_code == 409


@pytest.mark.asyncio
async def test_upload_retry_resumes_original_task_after_dispatch_failure(db_session, monkeypatch) -> None:
    workspace = Workspace(name="idempotent-retry")
    db_session.add(workspace)
    await db_session.commit()
    service = FileService(Storage())
    attempts = 0

    async def dispatch(file_id, task_id):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("queue unavailable")

    monkeypatch.setattr(service, "_dispatch_ingest", dispatch)
    with pytest.raises(RuntimeError, match="queue unavailable"):
        await service.upload(db_session, workspace.id, "report.pdf", b"same", "upload-request-retry")

    replay = await service.upload(db_session, workspace.id, "report.pdf", b"same", "upload-request-retry")
    records = (await db_session.execute(select(IdempotencyRecord))).scalars().all()
    tasks = (await db_session.execute(select(Task))).scalars().all()

    assert replay.name == "report.pdf"
    assert attempts == 2
    assert len(records) == 1
    assert records[0].status == "completed"
    assert len(tasks) == 1


@pytest.mark.asyncio
async def test_write_same_idempotency_key_creates_one_version(db_session, monkeypatch) -> None:
    workspace = Workspace(name="idempotent-write")
    db_session.add(workspace)
    await db_session.commit()
    service = FileService(Storage())
    monkeypatch.setattr(service, "_dispatch_ingest", lambda file_id, task_id: _noop())
    asset = await service.save_file(db_session, "notes.txt", b"old", workspace.id, "upload")

    first = await service.write_content(
        db_session,
        asset.id,
        FileWriteRequest(content="new", confirm=True),
        workspace.id,
        "write-request-1",
    )
    replay = await service.write_content(
        db_session,
        asset.id,
        FileWriteRequest(content="new", confirm=True),
        workspace.id,
        "write-request-1",
    )
    versions = (await db_session.execute(select(FileVersion).where(FileVersion.file_id == asset.id))).scalars().all()

    assert replay.id == first.id == asset.id
    assert len(versions) == 2
    assert len((await db_session.execute(select(Task))).scalars().all()) == 2


async def _noop():
    return None
