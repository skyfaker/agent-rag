import asyncio

import pytest
from sqlalchemy import select

from app.models import Chunk, FileAsset, FileVersion, Task, Workspace
from app.rag.profile import IndexProfileRegistry
from app.workers import tasks


def test_worker_task_runner_reuses_event_loop() -> None:
    original_loop = tasks._worker_event_loop
    tasks._worker_event_loop = None
    seen_loops = []

    async def record_loop() -> None:
        seen_loops.append(asyncio.get_running_loop())

    try:
        tasks._run_in_worker_event_loop(record_loop())
        tasks._run_in_worker_event_loop(record_loop())
        assert len(seen_loops) == 2
        assert seen_loops[0] is seen_loops[1]
    finally:
        if tasks._worker_event_loop and not tasks._worker_event_loop.is_closed():
            tasks._worker_event_loop.close()
        tasks._worker_event_loop = original_loop


class SessionContext:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class Indexing:
    def __init__(self):
        self.profiles = IndexProfileRegistry()
        self.deleted = []
        self.indexed = []

    async def delete_file(self, file_id, profile_id=None):
        self.deleted.append((file_id, profile_id))

    async def index(self, chunks, profile_id=None):
        self.indexed.append((list(chunks), profile_id))


class Storage:
    def __init__(self, data):
        self.data = data

    def get(self, key):
        return self.data


def _bind_worker_session(monkeypatch, db_session):
    monkeypatch.setattr(tasks, "SessionLocal", lambda: SessionContext(db_session))


@pytest.mark.asyncio
async def test_ingest_file_transitions_status_and_indexes_chunks(db_session, monkeypatch) -> None:
    workspace = Workspace(name="worker-ok")
    asset = FileAsset(
        workspace=workspace,
        name="notes.txt",
        object_key="notes.txt",
        status="uploading",
    )
    version = FileVersion(
        file=asset,
        version=1,
        object_key=asset.object_key,
        content_hash="hash",
    )
    db_session.add_all([workspace, asset, version])
    await db_session.flush()
    task = Task(file=asset, kind="ingest", payload={"file_id": asset.id}, message="等待解析")
    db_session.add(task)
    await db_session.commit()

    indexing = Indexing()
    monkeypatch.setattr(tasks, "indexing_service", indexing)
    monkeypatch.setattr(tasks, "storage", Storage(b"source"))
    monkeypatch.setattr(tasks, "extract_text", lambda name, data: [{"page": 1, "text": "alpha beta"}])
    _bind_worker_session(monkeypatch, db_session)

    # Numeric strings can be left in an already queued Celery message after
    # the primary-key migration. The worker must normalize them before SQL.
    await tasks.ingest_file(str(asset.id), str(task.id))

    await db_session.refresh(asset)
    await db_session.refresh(task)
    chunks = (await db_session.execute(select(Chunk).where(Chunk.file_id == asset.id))).scalars().all()
    assert asset.status == "completed"
    assert task.status == "completed"
    assert task.progress == 100
    assert len(chunks) == 1
    assert indexing.deleted == [(asset.id, None)]
    assert indexing.indexed[0][1] is None


@pytest.mark.asyncio
async def test_ingest_file_marks_failed_and_preserves_error(db_session, monkeypatch) -> None:
    workspace = Workspace(name="worker-fail")
    asset = FileAsset(
        workspace=workspace,
        name="broken.pdf",
        object_key="broken.pdf",
        status="uploading",
    )
    version = FileVersion(
        file=asset,
        version=1,
        object_key=asset.object_key,
        content_hash="hash",
    )
    db_session.add_all([workspace, asset, version])
    await db_session.flush()
    task = Task(file=asset, kind="ingest", payload={"file_id": asset.id}, message="等待解析")
    db_session.add(task)
    await db_session.commit()

    monkeypatch.setattr(tasks, "indexing_service", Indexing())
    monkeypatch.setattr(tasks, "storage", Storage(b"source"))

    def fail_parse(name, data):
        raise ValueError("解析失败")

    monkeypatch.setattr(tasks, "extract_text", fail_parse)
    _bind_worker_session(monkeypatch, db_session)

    with pytest.raises(ValueError, match="解析失败"):
        await tasks.ingest_file(asset.id, task.id)

    await db_session.refresh(asset)
    await db_session.refresh(task)
    assert asset.status == "failed"
    assert task.status == "failed"
    assert task.error == "解析失败"


@pytest.mark.asyncio
async def test_ingest_file_does_not_touch_deleted_asset(db_session, monkeypatch) -> None:
    workspace = Workspace(name="worker-delete")
    asset = FileAsset(
        workspace=workspace,
        name="gone.pdf",
        object_key="gone.pdf",
        status="deleting",
    )
    db_session.add_all([workspace, asset])
    await db_session.commit()
    indexing = Indexing()
    monkeypatch.setattr(tasks, "indexing_service", indexing)
    monkeypatch.setattr(tasks, "storage", Storage(b"source"))
    _bind_worker_session(monkeypatch, db_session)

    await tasks.ingest_file(asset.id)
    assert indexing.indexed == []


@pytest.mark.asyncio
async def test_ingest_file_does_not_touch_file_in_delete_stage(db_session, monkeypatch) -> None:
    workspace = Workspace(name="worker-delete-stage")
    asset = FileAsset(
        workspace=workspace,
        name="gone.pdf",
        object_key="gone.pdf",
        status="deleting_index",
    )
    db_session.add_all([workspace, asset])
    await db_session.commit()
    indexing = Indexing()
    monkeypatch.setattr(tasks, "indexing_service", indexing)
    monkeypatch.setattr(tasks, "storage", Storage(b"source"))
    _bind_worker_session(monkeypatch, db_session)

    await tasks.ingest_file(asset.id)
    assert indexing.indexed == []
