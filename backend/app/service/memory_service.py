from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Conversation, Memory, Workspace
from ..observability import logger
from ..schemas import MemoryCreate, MemoryUpdate
from ..utils import NotFoundError, ServiceError


MEMORY_SCOPES = {"user", "workspace", "conversation"}


class MemoryService:
    async def list(
        self,
        db: AsyncSession,
        scope: str | None = None,
        query: str | None = None,
        workspace_id: int | None = None,
        conversation_id: int | None = None,
        limit: int = 100,
    ) -> list[Memory]:
        statement = select(Memory).order_by(Memory.created_at.desc()).limit(min(max(limit, 1), 500))
        if scope:
            statement = statement.where(Memory.scope == scope)
        if query:
            statement = statement.where(Memory.content.ilike(f"%{query}%"))
        if conversation_id:
            statement = statement.where(Memory.conversation_id == conversation_id)
        if workspace_id:
            statement = statement.where(Memory.workspace_id == workspace_id)
        return (await db.execute(statement)).scalars().all()

    async def list_for_context(
        self,
        db: AsyncSession,
        workspace_id: int | None,
        conversation_id: int | None,
        limit: int = 10,
    ) -> list[Memory]:
        conditions = [and_(Memory.scope == "user", Memory.workspace_id.is_(None), Memory.conversation_id.is_(None))]
        if workspace_id:
            conditions.append(and_(Memory.scope == "workspace", Memory.workspace_id == workspace_id))
        if conversation_id:
            conditions.append(and_(Memory.scope == "conversation", Memory.conversation_id == conversation_id))
        statement = select(Memory).where(or_(*conditions)).order_by(Memory.created_at.desc()).limit(min(max(limit, 1), 100))
        return (await db.execute(statement)).scalars().all()

    async def get(self, db: AsyncSession, memory_id: int) -> Memory:
        memory = await db.get(Memory, memory_id)
        if not memory:
            raise NotFoundError("记忆不存在")
        return memory

    async def create(self, db: AsyncSession, payload: MemoryCreate) -> Memory:
        logger.info(
            "memory create requested scope={} workspace_id={} conversation_id={} content_chars={}",
            payload.scope,
            payload.workspace_id,
            payload.conversation_id,
            len(payload.content),
        )
        workspace = await db.get(Workspace, payload.workspace_id) if payload.workspace_id else None
        conversation = await db.get(Conversation, payload.conversation_id) if payload.conversation_id else None
        await self._validate(db, payload.scope, workspace, conversation)
        memory = Memory(
            scope=payload.scope,
            content=payload.content,
            source=payload.source,
            confidence=payload.confidence,
            workspace=workspace,
            conversation=conversation,
        )
        db.add(memory)
        await db.commit()
        await db.refresh(memory)
        logger.info("memory created memory_id={} scope={}", memory.id, memory.scope)
        return memory

    async def update(self, db: AsyncSession, memory_id: int, payload: MemoryUpdate) -> Memory:
        memory = await self.get(db, memory_id)
        logger.info("memory update requested memory_id={}", memory_id)
        values = payload.model_dump(exclude_unset=True)
        workspace_id = values.get("workspace_id", memory.workspace_id)
        conversation_id = values.get("conversation_id", memory.conversation_id)
        workspace = await db.get(Workspace, workspace_id) if workspace_id else None
        conversation = await db.get(Conversation, conversation_id) if conversation_id else None
        await self._validate(
            db,
            values.get("scope", memory.scope),
            workspace,
            conversation,
        )
        for key in {"content", "scope", "source", "confidence"} & values.keys():
            setattr(memory, key, values[key])
        memory.workspace = workspace
        memory.conversation = conversation
        await db.commit()
        await db.refresh(memory)
        logger.info("memory updated memory_id={} scope={}", memory.id, memory.scope)
        return memory

    async def delete(self, db: AsyncSession, memory_id: int) -> None:
        memory = await self.get(db, memory_id)
        await db.delete(memory)
        await db.commit()
        logger.info("memory deleted memory_id={}", memory.id)

    @staticmethod
    async def _validate(
        db: AsyncSession,
        scope: str,
        workspace: Workspace | None,
        conversation: Conversation | None,
    ) -> None:
        if scope not in MEMORY_SCOPES:
            raise ServiceError("记忆 scope 必须是 user、workspace 或 conversation")
        if scope == "user" and (workspace or conversation):
            raise ServiceError("user 级记忆不能绑定工作区或对话")
        if scope == "workspace":
            if not workspace:
                raise ServiceError("workspace 级记忆必须绑定有效工作区")
            if conversation:
                raise ServiceError("workspace 级记忆不能绑定对话")
        if scope == "conversation":
            if not conversation:
                raise ServiceError("conversation 级记忆必须绑定有效对话")
            if workspace and conversation.workspace_id != workspace.id:
                raise ServiceError("记忆工作区与对话所属工作区不一致")


memory_service = MemoryService()
