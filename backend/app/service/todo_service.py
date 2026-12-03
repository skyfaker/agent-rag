from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Conversation, TodoItem, Workspace
from ..observability import ensure_trace_id, logger
from ..schemas import TodoCreate, TodoUpdate
from ..utils import NotFoundError, ServiceError


class TodoService:
    async def list(
        self,
        db: AsyncSession,
        workspace_id: int | None = None,
        conversation_id: int | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[TodoItem]:
        statement = select(TodoItem)
        if workspace_id is not None:
            statement = statement.where(TodoItem.workspace_id == workspace_id)
        if conversation_id is not None:
            statement = statement.where(TodoItem.conversation_id == conversation_id)
        if status:
            statement = statement.where(TodoItem.status == status)
        statement = (
            statement.order_by(
                TodoItem.status.asc(),
                TodoItem.priority.desc(),
                TodoItem.position.asc(),
                TodoItem.created_at.desc(),
            )
            .limit(min(max(limit, 1), 500))
        )
        return list((await db.execute(statement)).scalars().all())

    async def create(self, db: AsyncSession, payload: TodoCreate) -> TodoItem:
        ensure_trace_id()
        await self._validate_scope(db, payload.workspace_id, payload.conversation_id)
        completed_at = datetime.now(timezone.utc) if payload.status == "completed" else None
        item = TodoItem(**payload.model_dump(), completed_at=completed_at)
        db.add(item)
        await db.commit()
        await db.refresh(item)
        logger.info(
            "[todo] [created] todo_id={} workspace_id={} conversation_id={} status={}",
            item.id,
            item.workspace_id,
            item.conversation_id,
            item.status,
        )
        return item

    async def get(self, db: AsyncSession, todo_id: int) -> TodoItem:
        item = await db.get(TodoItem, todo_id)
        if not item:
            raise NotFoundError("TODO 不存在")
        return item

    async def get_for_context(
        self,
        db: AsyncSession,
        todo_id: int,
        workspace_id: int | None,
        conversation_id: int | None,
        scope: str = "conversation",
    ) -> TodoItem:
        item = await self.get(db, todo_id)
        if scope == "workspace" and workspace_id is not None and item.workspace_id == workspace_id:
            return item
        if conversation_id is not None and item.conversation_id == conversation_id:
            return item
        if conversation_id is not None and item.conversation_id is None and item.workspace_id == workspace_id:
            return item
        raise ServiceError("TODO 不属于当前工作区或对话")

    async def update(self, db: AsyncSession, todo_id: int, payload: TodoUpdate) -> TodoItem:
        item = await self.get(db, todo_id)
        values = payload.model_dump(exclude_unset=True)
        for key, value in values.items():
            setattr(item, key, value)
        if "status" in values:
            item.completed_at = datetime.now(timezone.utc) if values["status"] == "completed" else None
        await db.commit()
        await db.refresh(item)
        logger.info("[todo] [updated] todo_id={} status={}", item.id, item.status)
        return item

    async def delete(self, db: AsyncSession, todo_id: int) -> None:
        item = await self.get(db, todo_id)
        await db.delete(item)
        await db.commit()
        logger.info("[todo] [deleted] todo_id={}", todo_id)

    async def _validate_scope(
        self,
        db: AsyncSession,
        workspace_id: int | None,
        conversation_id: int | None,
    ) -> None:
        if workspace_id is not None and not await db.get(Workspace, workspace_id):
            raise NotFoundError("知识库不存在")
        if conversation_id is not None:
            conversation = await db.get(Conversation, conversation_id)
            if not conversation:
                raise NotFoundError("对话不存在")
            if workspace_id is not None and conversation.workspace_id != workspace_id:
                raise ServiceError("对话不属于当前知识库")


todo_service = TodoService()

__all__ = ["TodoService", "todo_service"]
