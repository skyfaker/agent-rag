from typing import Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import TodoCreate, TodoOut, TodoUpdate
from ...service.todo_service import todo_service


router = APIRouter(prefix="/api/v1/todos", tags=["todos"])


@router.get("", response_model=list[TodoOut])
async def list_todos(
    workspace_id: int | None = None,
    conversation_id: int | None = None,
    status: Literal["pending", "in_progress", "completed", "cancelled"] | None = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    return await todo_service.list(db, workspace_id, conversation_id, status, limit)


@router.post("", response_model=TodoOut)
async def create_todo(payload: TodoCreate, db: AsyncSession = Depends(get_db)):
    return await todo_service.create(db, payload)


@router.get("/{todo_id}", response_model=TodoOut)
async def get_todo(todo_id: int, db: AsyncSession = Depends(get_db)):
    return await todo_service.get(db, todo_id)


@router.patch("/{todo_id}", response_model=TodoOut)
async def update_todo(todo_id: int, payload: TodoUpdate, db: AsyncSession = Depends(get_db)):
    return await todo_service.update(db, todo_id, payload)


@router.delete("/{todo_id}", status_code=204)
async def delete_todo(todo_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    await todo_service.delete(db, todo_id)
    return Response(status_code=204)
