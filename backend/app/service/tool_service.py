from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents.tools import TOOL_CATALOG
from ..models import ToolDefinition
from ..observability import logger
from ..schemas import ToolDefinitionCreate, ToolDefinitionUpdate
from ..utils import NotFoundError, ServiceError


class ToolService:
    async def ensure_defaults(self, db: AsyncSession) -> None:
        """Persist the built-in tool catalog so it can be managed at runtime."""
        existing = {
            item.name
            for item in (await db.execute(select(ToolDefinition))).scalars().all()
        }
        missing = [
            ToolDefinition(name=name, description=description, enabled=True)
            for name, description in TOOL_CATALOG.items()
            if name not in existing
        ]
        if missing:
            db.add_all(missing)
            await db.commit()
            logger.info("built-in tools initialized count={}", len(missing))

    async def list(self, db: AsyncSession) -> list[ToolDefinition]:
        await self.ensure_defaults(db)
        return (await db.execute(select(ToolDefinition).order_by(ToolDefinition.name))).scalars().all()

    async def get(self, db: AsyncSession, name: str) -> ToolDefinition:
        await self.ensure_defaults(db)
        tool = await db.get(ToolDefinition, name)
        if not tool:
            raise NotFoundError("工具不存在")
        return tool

    async def create_or_update(self, db: AsyncSession, payload: ToolDefinitionCreate) -> ToolDefinition:
        logger.info("tool configuration requested tool={} enabled={}", payload.name, payload.enabled)
        if payload.name not in TOOL_CATALOG:
            raise ServiceError("只能管理后端已注册的内置工具")
        tool = await self.get(db, payload.name)
        if payload.description is not None:
            tool.description = payload.description
        tool.enabled = payload.enabled
        tool.config = payload.config
        await db.commit()
        await db.refresh(tool)
        logger.info("tool configuration saved tool={} enabled={}", tool.name, tool.enabled)
        return tool

    async def update(self, db: AsyncSession, name: str, payload: ToolDefinitionUpdate) -> ToolDefinition:
        tool = await self.get(db, name)
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(tool, key, value)
        await db.commit()
        await db.refresh(tool)
        logger.info("tool updated tool={} enabled={}", tool.name, tool.enabled)
        return tool

    async def delete(self, db: AsyncSession, name: str) -> None:
        """Disable a tool without removing the built-in implementation."""
        tool = await self.get(db, name)
        tool.enabled = False
        await db.commit()
        logger.info("tool disabled tool={}", name)

    async def enabled_names(self, db: AsyncSession, requested: list[str]) -> list[str]:
        await self.ensure_defaults(db)
        if not requested:
            requested = ["retrieve_knowledge"]
        rows = (
            await db.execute(
                select(ToolDefinition).where(
                    ToolDefinition.name.in_(requested), ToolDefinition.enabled.is_(True)
                )
            )
        ).scalars().all()
        enabled = {row.name for row in rows}
        return [name for name in requested if name in enabled and name in TOOL_CATALOG]

    async def enabled_schemas(self, db: AsyncSession, requested: list[str]) -> tuple[list[str], list[dict]]:
        from copy import deepcopy
        from ..agents.tools import TOOL_SCHEMAS

        names = await self.enabled_names(db, requested)
        rows = (
            await db.execute(select(ToolDefinition).where(ToolDefinition.name.in_(names)))
        ).scalars().all()
        descriptions = {row.name: row.description for row in rows}
        schemas = []
        for name in names:
            schema = deepcopy(TOOL_SCHEMAS[name])
            if descriptions.get(name):
                schema["function"]["description"] = descriptions[name]
            schemas.append(schema)
        return names, schemas


tool_service = ToolService()
