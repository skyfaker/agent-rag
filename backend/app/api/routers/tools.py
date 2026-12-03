from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...agents.tools import execute_tool as run_tool
from ...schemas import ToolDefinitionCreate, ToolDefinitionOut, ToolDefinitionUpdate, ToolExecuteRequest
from ...utils import ServiceError
from ...service.tool_service import tool_service


router = APIRouter(prefix="/api/v1/tools", tags=["tools"])


@router.get("", response_model=list[ToolDefinitionOut])
async def list_tools(db: AsyncSession = Depends(get_db)):
    return await tool_service.list(db)


@router.post("", response_model=ToolDefinitionOut)
async def configure_tool(payload: ToolDefinitionCreate, db: AsyncSession = Depends(get_db)):
    return await tool_service.create_or_update(db, payload)


@router.patch("/{name}", response_model=ToolDefinitionOut)
async def update_tool(name: str, payload: ToolDefinitionUpdate, db: AsyncSession = Depends(get_db)):
    return await tool_service.update(db, name, payload)


@router.delete("/{name}", status_code=204)
async def disable_tool(name: str, db: AsyncSession = Depends(get_db)) -> Response:
    await tool_service.delete(db, name)
    return Response(status_code=204)


@router.post("/{name}/execute")
async def execute_registered_tool(
    name: str,
    payload: ToolExecuteRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    tool = await tool_service.get(db, name)
    if not tool.enabled:
        raise ServiceError("工具已停用")
    result = await run_tool(db, name, payload.arguments, payload.workspace_id, idempotency_key=idempotency_key)
    import json

    return json.loads(result)
