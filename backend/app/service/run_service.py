from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AgentRun, Conversation
from ..utils import NotFoundError


class RunService:
    async def list(self, db: AsyncSession, conversation_id: int | None = None) -> list[AgentRun]:
        statement = select(AgentRun).order_by(AgentRun.started_at.desc()).limit(100)
        if conversation_id:
            statement = statement.where(AgentRun.conversation_id == conversation_id)
        return (await db.execute(statement)).scalars().all()

    async def get(self, db: AsyncSession, run_id: int) -> AgentRun:
        run = await db.get(AgentRun, run_id)
        if not run:
            raise NotFoundError("Agent 运行记录不存在")
        return run


run_service = RunService()
