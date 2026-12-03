from typing import Literal

from fastapi import APIRouter, Depends, File, Header, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import ChunkOut, FileMoveRequest, FileOut, FileVersionOut, FileWriteRequest, TaskOut
from ...service.file_service import file_service


router = APIRouter(prefix="/api/v1/files", tags=["files"])


@router.get("", response_model=list[FileOut])
async def list_files(
    workspace_id: int | None = None,
    status: str | None = None,
    source: str | None = None,
    folder_id: int | None = None,
    limit: int = 100,
    sort_by: Literal["name", "created_at", "updated_at", "size", "mime_type", "status"] = "updated_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: AsyncSession = Depends(get_db),
):
    return await file_service.list(db, workspace_id, status, source, limit, folder_id, sort_by, sort_order)


@router.get("/{file_id}", response_model=FileOut)
async def get_file(file_id: int, db: AsyncSession = Depends(get_db)):
    return await file_service.get(db, file_id)


@router.get("/{file_id}/versions", response_model=list[FileVersionOut])
async def list_file_versions(file_id: int, db: AsyncSession = Depends(get_db)):
    return await file_service.versions(db, file_id)


@router.get("/{file_id}/chunks", response_model=list[ChunkOut])
async def list_file_chunks(
    file_id: int,
    version_number: int | None = None,
    page_number: int | None = None,
    offset: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    return await file_service.chunks(db, file_id, version_number, page_number, offset, limit)


@router.get("/{file_id}/versions/{version_number}/content")
async def read_file_version(file_id: int, version_number: int, db: AsyncSession = Depends(get_db)):
    asset, version, data = await file_service.read_version(db, file_id, version_number)
    return Response(
        data,
        media_type=asset.mime_type,
        headers={"Content-Disposition": f'inline; filename="{asset.name}"', "X-File-Version": str(version.version)},
    )


@router.post("/{file_id}/reindex", response_model=TaskOut)
async def reindex_file(
    file_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    return await file_service.reindex(db, file_id, idempotency_key)


@router.post("/upload", response_model=FileOut)
async def upload_file(
    workspace_id: int,
    folder_id: int | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    upload: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    return await file_service.upload(
        db,
        workspace_id,
        upload.filename or "unnamed",
        await upload.read(),
        idempotency_key,
        folder_id,
    )


@router.post("/import-directory")
async def import_directory(
    workspace_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    return {"imported": await file_service.import_directory(db, workspace_id, idempotency_key)}


@router.get("/{file_id}/content")
async def read_file(file_id: int, db: AsyncSession = Depends(get_db)):
    asset, data = await file_service.read_content(db, file_id)
    return Response(
        data,
        media_type=asset.mime_type,
        headers={"Content-Disposition": f'inline; filename="{asset.name}"'},
    )


@router.delete("/{file_id}", status_code=204)
async def delete_file(
    file_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await file_service.delete(db, file_id, idempotency_key)
    return Response(status_code=204)


@router.put("/{file_id}/folder", response_model=FileOut)
async def move_file(
    file_id: int,
    payload: FileMoveRequest,
    db: AsyncSession = Depends(get_db),
):
    return await file_service.move(db, file_id, payload.folder_id)


@router.put("/{file_id}/content", response_model=FileOut)
async def write_file(
    file_id: int,
    payload: FileWriteRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    return await file_service.write_content(db, file_id, payload, idempotency_key=idempotency_key)
