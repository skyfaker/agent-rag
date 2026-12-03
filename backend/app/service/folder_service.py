from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import FileAsset, Folder, Workspace
from ..schemas import FolderCreate, FolderUpdate
from ..utils import NotFoundError, ServiceError


class FolderService:
    @staticmethod
    async def list(db: AsyncSession, workspace_id: int) -> list[dict]:
        workspace = await db.get(Workspace, workspace_id)
        if not workspace:
            raise NotFoundError("工作区不存在")

        rows = (
            await db.execute(
                select(
                    Folder.id,
                    Folder.workspace_id,
                    Folder.name,
                    Folder.created_at,
                    Folder.updated_at,
                    func.count(FileAsset.id).label("file_count"),
                )
                .outerjoin(FileAsset, FileAsset.folder_id == Folder.id)
                .where(Folder.workspace_id == workspace_id)
                .group_by(
                    Folder.id,
                    Folder.workspace_id,
                    Folder.name,
                    Folder.created_at,
                    Folder.updated_at,
                )
                .order_by(Folder.name.asc())
            )
        ).all()
        return [
            {
                "id": row.id,
                "workspace_id": row.workspace_id,
                "name": row.name,
                "file_count": int(row.file_count),
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
            for row in rows
        ]

    @staticmethod
    async def create(db: AsyncSession, workspace_id: int, payload: FolderCreate) -> dict:
        workspace = await db.get(Workspace, workspace_id)
        if not workspace:
            raise NotFoundError("工作区不存在")

        name = FolderService._normalize_name(payload.name)
        existing = (
            await db.execute(
                select(Folder.id).where(
                    Folder.workspace_id == workspace_id,
                    func.lower(Folder.name) == name.lower(),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ServiceError("文件夹已存在", 409)

        folder = Folder(workspace_id=workspace_id, name=name)
        db.add(folder)
        await db.commit()
        await db.refresh(folder)
        return FolderService._as_dict(folder, 0)

    @staticmethod
    async def update(db: AsyncSession, workspace_id: int, folder_id: int, payload: FolderUpdate) -> dict:
        folder = await FolderService.get_for_workspace(db, folder_id, workspace_id)
        name = FolderService._normalize_name(payload.name)
        existing = (
            await db.execute(
                select(Folder.id).where(
                    Folder.workspace_id == workspace_id,
                    Folder.id != folder.id,
                    func.lower(Folder.name) == name.lower(),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ServiceError("文件夹已存在", 409)
        folder.name = name
        await db.commit()
        await db.refresh(folder)
        count = (
            await db.execute(select(func.count(FileAsset.id)).where(FileAsset.folder_id == folder.id))
        ).scalar_one()
        return FolderService._as_dict(folder, int(count))

    @staticmethod
    async def delete(
        db: AsyncSession,
        workspace_id: int,
        folder_id: int,
        delete_files: bool = False,
    ) -> None:
        folder = await FolderService.get_for_workspace(db, folder_id, workspace_id)
        if delete_files:
            # Reuse the file deletion workflow so indexes, stored versions,
            # chunks, tasks and audit records are cleaned up consistently.
            from .file_service import file_service

            file_ids = list(
                (
                    await db.execute(
                        select(FileAsset.id).where(FileAsset.folder_id == folder.id)
                    )
                ).scalars().all()
            )
            for file_id in file_ids:
                await file_service.delete(db, file_id)
        else:
            # Deleting only the folder keeps its files in the knowledge-base root.
            await db.execute(update(FileAsset).where(FileAsset.folder_id == folder.id).values(folder_id=None))
        await db.delete(folder)
        await db.commit()

    @staticmethod
    async def get_for_workspace(db: AsyncSession, folder_id: int, workspace_id: int) -> Folder:
        folder = (
            await db.execute(
                select(Folder).where(Folder.id == folder_id, Folder.workspace_id == workspace_id)
            )
        ).scalar_one_or_none()
        if not folder:
            raise NotFoundError("文件夹不存在或不属于该知识库")
        return folder

    @staticmethod
    def _normalize_name(raw_name: str) -> str:
        name = raw_name.strip()
        if not name:
            raise ServiceError("文件夹名称不能为空")
        if name in {".", ".."} or "/" in name or "\\" in name:
            raise ServiceError("文件夹名称不能包含路径分隔符")
        return name

    @staticmethod
    def _as_dict(folder: Folder, file_count: int) -> dict:
        return {
            "id": folder.id,
            "workspace_id": folder.workspace_id,
            "name": folder.name,
            "file_count": int(file_count),
            "created_at": folder.created_at,
            "updated_at": folder.updated_at,
        }


folder_service = FolderService()
