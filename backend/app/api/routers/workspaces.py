from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import WorkspaceCreate, WorkspaceOut, WorkspaceUpdate
from ...service.workspace_service import workspace_service


router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(db: AsyncSession = Depends(get_db)):
    return await workspace_service.list(db)


@router.post("", response_model=WorkspaceOut)
async def create_workspace(payload: WorkspaceCreate, db: AsyncSession = Depends(get_db)):
    return await workspace_service.create(db, payload)


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
async def update_workspace(
    workspace_id: int,
    payload: WorkspaceUpdate,
    db: AsyncSession = Depends(get_db),
):
    return await workspace_service.update(db, workspace_id, payload)


@router.delete("/{workspace_id}", status_code=204)
async def delete_workspace(workspace_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    await workspace_service.delete(db, workspace_id)
    return Response(status_code=204)
