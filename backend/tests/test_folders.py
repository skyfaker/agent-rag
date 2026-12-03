import pytest

from app.models import FileAsset, Folder, Workspace
from app.schemas import FolderCreate
from app.service.file_service import FileService
from app.service.folder_service import folder_service
from app.utils import NotFoundError, ServiceError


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
async def test_create_and_list_single_level_folders(db_session):
    workspace = Workspace(name="folder workspace")
    db_session.add(workspace)
    await db_session.commit()
    await db_session.refresh(workspace)

    folder = await folder_service.create(db_session, workspace.id, FolderCreate(name="研究资料"))
    assert folder["id"] > 0
    assert folder["file_count"] == 0
    assert not hasattr(Folder, "parent_id")

    folders = await folder_service.list(db_session, workspace.id)
    assert [(item["name"], item["file_count"]) for item in folders] == [("研究资料", 0)]

    with pytest.raises(ServiceError, match="文件夹已存在"):
        await folder_service.create(db_session, workspace.id, FolderCreate(name="  研究资料 "))

    with pytest.raises(ServiceError, match="路径分隔符"):
        await folder_service.create(db_session, workspace.id, FolderCreate(name="年度/2026"))


@pytest.mark.asyncio
async def test_upload_can_target_folder_and_file_listing_is_scoped(db_session, monkeypatch):
    workspace = Workspace(name="upload workspace")
    db_session.add(workspace)
    await db_session.commit()
    await db_session.refresh(workspace)
    folder = await folder_service.create(db_session, workspace.id, FolderCreate(name="报告"))
    folder_id = folder["id"]

    service = FileService(Storage())

    async def no_dispatch(file_id: int, task_id: int) -> None:
        return None

    monkeypatch.setattr(service, "_dispatch_ingest", no_dispatch)
    asset = await service.upload(db_session, workspace.id, "report.pdf", b"pdf", folder_id=folder_id)

    assert asset.folder_id == folder_id
    assert [item.id for item in await service.list(db_session, workspace.id, folder_id=folder_id)] == [asset.id]
    assert await service.list(db_session, workspace.id, folder_id=None) == [asset]

    folders = await folder_service.list(db_session, workspace.id)
    assert folders[0]["file_count"] == 1


@pytest.mark.asyncio
async def test_folder_must_belong_to_workspace(db_session):
    first = Workspace(name="first workspace")
    second = Workspace(name="second workspace")
    db_session.add_all([first, second])
    await db_session.commit()
    await db_session.refresh(first)
    await db_session.refresh(second)
    folder = await folder_service.create(db_session, first.id, FolderCreate(name="private"))

    with pytest.raises(NotFoundError, match="不属于该知识库"):
        await folder_service.get_for_workspace(db_session, folder["id"], second.id)


@pytest.mark.asyncio
async def test_delete_folder_keeps_files_at_workspace_root_by_default(db_session):
    workspace = Workspace(name="keep-folder-files")
    db_session.add(workspace)
    await db_session.commit()
    await db_session.refresh(workspace)
    folder = await folder_service.create(db_session, workspace.id, FolderCreate(name="保留文件"))
    asset = FileAsset(
        workspace_id=workspace.id,
        folder_id=folder["id"],
        name="kept.pdf",
        object_key="kept.pdf",
        mime_type="application/pdf",
        size=1,
        status="completed",
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    await folder_service.delete(db_session, workspace.id, folder["id"])

    assert await db_session.get(Folder, folder["id"]) is None
    kept = await db_session.get(FileAsset, asset.id)
    assert kept is not None
    assert kept.folder_id is None


@pytest.mark.asyncio
async def test_delete_folder_can_delete_files_too(db_session, monkeypatch):
    workspace = Workspace(name="delete-folder-files")
    db_session.add(workspace)
    await db_session.commit()
    await db_session.refresh(workspace)
    folder = await folder_service.create(db_session, workspace.id, FolderCreate(name="一起删除"))
    asset = FileAsset(
        workspace_id=workspace.id,
        folder_id=folder["id"],
        name="removed.pdf",
        object_key="removed.pdf",
        mime_type="application/pdf",
        size=1,
        status="completed",
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)
    deleted_file_ids = []

    async def fake_delete(db, file_id, idempotency_key=None):
        deleted_file_ids.append(file_id)
        current = await db.get(FileAsset, file_id)
        if current is not None:
            await db.delete(current)
            await db.commit()

    from app.service.file_service import file_service

    monkeypatch.setattr(file_service, "delete", fake_delete)
    await folder_service.delete(db_session, workspace.id, folder["id"], delete_files=True)

    assert deleted_file_ids == [asset.id]
    assert await db_session.get(FileAsset, asset.id) is None
    assert await db_session.get(Folder, folder["id"]) is None
