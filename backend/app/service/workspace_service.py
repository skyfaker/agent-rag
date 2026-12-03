from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Conversation, FileAsset, Folder, Memory, TodoItem, Workspace
from ..observability import logger
from ..schemas import WorkspaceCreate, WorkspaceUpdate
from ..utils import NotFoundError, ServiceError


class WorkspaceService:
    async def list(self, db: AsyncSession) -> list[Workspace]:
        return (await db.execute(select(Workspace).order_by(Workspace.created_at.desc()))).scalars().all()

    async def create(self, db: AsyncSession, payload: WorkspaceCreate) -> Workspace:
        logger.info("workspace create requested name={}", payload.name)
        workspace = Workspace(name=payload.name, description=payload.description)
        db.add(workspace)
        await db.commit()
        await db.refresh(workspace)
        logger.info("workspace created workspace_id={} name={}", workspace.id, workspace.name)
        return workspace

    async def update(self, db: AsyncSession, workspace_id: int, payload: WorkspaceUpdate) -> Workspace:
        workspace = await self._get(db, workspace_id)
        if payload.name is not None:
            name = payload.name.strip()
            if not name:
                raise ServiceError("知识库名称不能为空")
            duplicate = (
                await db.execute(
                    select(Workspace.id).where(
                        func.lower(Workspace.name) == name.lower(),
                        Workspace.id != workspace.id,
                    )
                )
            ).scalar_one_or_none()
            if duplicate is not None:
                raise ServiceError("知识库名称已存在", 409)
            workspace.name = name
        if payload.description is not None:
            workspace.description = payload.description
        await db.commit()
        await db.refresh(workspace)
        logger.info("workspace updated workspace_id={} name={}", workspace.id, workspace.name)
        return workspace

    async def delete(self, db: AsyncSession, workspace_id: int) -> None:
        workspace = await self._get(db, workspace_id)
        from .file_service import file_service

        file_ids = list(
            (
                await db.execute(
                    select(FileAsset.id).where(FileAsset.workspace_id == workspace.id)
                )
            ).scalars().all()
        )
        for file_id in file_ids:
            await file_service.delete(db, file_id)

        # Keep conversation/history records usable after a knowledge-base
        # deletion, but detach them from the removed workspace.
        conversations = (await db.execute(select(Conversation))).scalars().all()
        for conversation in conversations:
            conversation_workspace_ids = list(getattr(conversation, "workspace_ids", None) or [])
            if not conversation_workspace_ids and conversation.workspace_id is not None:
                conversation_workspace_ids = [conversation.workspace_id]
            if workspace.id not in conversation_workspace_ids:
                continue
            remaining_workspace_ids = [item for item in conversation_workspace_ids if item != workspace.id]
            conversation.workspace_ids = remaining_workspace_ids
            conversation.workspace_id = remaining_workspace_ids[0] if len(remaining_workspace_ids) == 1 else None
        await db.execute(update(Memory).where(Memory.workspace_id == workspace.id).values(workspace_id=None))
        await db.execute(update(TodoItem).where(TodoItem.workspace_id == workspace.id).values(workspace_id=None))
        await db.execute(delete(Folder).where(Folder.workspace_id == workspace.id))
        await db.delete(workspace)
        await db.commit()
        logger.info("workspace deleted workspace_id={} files_deleted={}", workspace_id, len(file_ids))

    @staticmethod
    async def _get(db: AsyncSession, workspace_id: int) -> Workspace:
        workspace = await db.get(Workspace, workspace_id)
        if not workspace:
            raise NotFoundError("知识库不存在")
        return workspace


workspace_service = WorkspaceService()
