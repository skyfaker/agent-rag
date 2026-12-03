from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Agent
from ..observability import logger
from ..schemas import AgentCreate, AgentUpdate
from ..utils import NotFoundError, ServiceError


class AgentService:
    async def list(self, db: AsyncSession) -> list[Agent]:
        return (await db.execute(select(Agent).order_by(Agent.created_at.desc()))).scalars().all()

    async def create(self, db: AsyncSession, payload: AgentCreate) -> Agent:
        logger.info("agent create requested name={} allowed_tool_count={}", payload.name, len(payload.allowed_tools))
        await self._validate_tools(db, payload.allowed_tools)
        await self._validate_subagents(db, payload.allowed_subagents)
        values = payload.model_dump()
        if not values["allowed_tools"]:
            values["allowed_tools"] = ["retrieve_knowledge"]
        if values["allowed_subagents"] and "delegate_to_agent" not in values["allowed_tools"]:
            values["allowed_tools"].append("delegate_to_agent")
        agent = Agent(**values)
        db.add(agent)
        await db.commit()
        await db.refresh(agent)
        logger.info("agent created agent_id={} name={}", agent.id, agent.name)
        return agent

    async def get(self, db: AsyncSession, agent_id: int) -> Agent:
        agent = await db.get(Agent, agent_id)
        if not agent:
            raise NotFoundError("Agent 不存在")
        return agent

    async def update(self, db: AsyncSession, agent_id: int, payload: AgentUpdate) -> Agent:
        agent = await self.get(db, agent_id)
        logger.info("agent update requested agent_id={}", agent_id)
        values = payload.model_dump(exclude_unset=True)
        if "allowed_tools" in values:
            await self._validate_tools(db, values["allowed_tools"])
        if "allowed_subagents" in values:
            await self._validate_subagents(db, values["allowed_subagents"])
        for key, value in values.items():
            setattr(agent, key, value)
        agent.version += 1
        await db.commit()
        await db.refresh(agent)
        logger.info("agent updated agent_id={} version={}", agent.id, agent.version)
        return agent

    async def delete(self, db: AsyncSession, agent_id: int) -> None:
        agent = await self.get(db, agent_id)
        await db.delete(agent)
        await db.commit()
        logger.info("agent deleted agent_id={}", agent.id)

    @staticmethod
    async def _validate_tools(db: AsyncSession, names: list[str]) -> None:
        from ..agents.tools import TOOL_CATALOG

        unknown = sorted(set(names) - set(TOOL_CATALOG))
        if unknown:
            raise ServiceError(f"未注册的工具：{', '.join(unknown)}")

    @staticmethod
    async def _validate_subagents(db: AsyncSession, agent_ids: list[int]) -> None:
        if not agent_ids:
            return
        found = {
            agent_id
            for agent_id in (
                await db.execute(select(Agent.id).where(Agent.id.in_(agent_ids)))
            ).scalars().all()
        }
        unknown = sorted(set(agent_ids) - found)
        if unknown:
            raise ServiceError(f"不存在的子 Agent：{', '.join(str(item) for item in unknown)}")


agent_service = AgentService()
