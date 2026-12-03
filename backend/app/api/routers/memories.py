from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import MemoryCreate, MemoryOut, MemoryUpdate
from ...service.memory_service import memory_service


router = APIRouter(prefix="/api/v1/memories", tags=["memories"])


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    scope: str | None = None,
    query: str | None = None,
    workspace_id: int | None = None,
    conversation_id: int | None = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    return await memory_service.list(db, scope, query, workspace_id, conversation_id, limit)


@router.post("", response_model=MemoryOut)
async def create_memory(payload: MemoryCreate, db: AsyncSession = Depends(get_db)):
    return await memory_service.create(db, payload)


@router.get("/{memory_id}", response_model=MemoryOut)
async def get_memory(memory_id: int, db: AsyncSession = Depends(get_db)):
    return await memory_service.get(db, memory_id)


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(memory_id: int, payload: MemoryUpdate, db: AsyncSession = Depends(get_db)):
    return await memory_service.update(db, memory_id, payload)


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: int, db: AsyncSession = Depends(get_db)):
    await memory_service.delete(db, memory_id)
