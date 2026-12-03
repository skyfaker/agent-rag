from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import FolderCreate, FolderOut, FolderUpdate
from ...service.folder_service import folder_service


router = APIRouter(prefix="/api/v1/workspaces", tags=["folders"])


@router.get("/{workspace_id}/folders", response_model=list[FolderOut])
async def list_folders(workspace_id: int, db: AsyncSession = Depends(get_db)):
    return await folder_service.list(db, workspace_id)


@router.post("/{workspace_id}/folders", response_model=FolderOut)
async def create_folder(
    workspace_id: int,
    payload: FolderCreate,
    db: AsyncSession = Depends(get_db),
):
    return await folder_service.create(db, workspace_id, payload)


@router.patch("/{workspace_id}/folders/{folder_id}", response_model=FolderOut)
async def update_folder(
    workspace_id: int,
    folder_id: int,
    payload: FolderUpdate,
    db: AsyncSession = Depends(get_db),
):
    return await folder_service.update(db, workspace_id, folder_id, payload)


@router.delete("/{workspace_id}/folders/{folder_id}", status_code=204)
async def delete_folder(
    workspace_id: int,
    folder_id: int,
    delete_files: bool = False,
    db: AsyncSession = Depends(get_db),
) -> Response:
    await folder_service.delete(db, workspace_id, folder_id, delete_files=delete_files)
    return Response(status_code=204)
