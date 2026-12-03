from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path


class ServiceError(Exception):
    """An expected application error that can be rendered by the API layer."""

    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class NotFoundError(ServiceError):
    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=404)


def file_content_type(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require_int_id(value: int | str, field_name: str = "id") -> int:
    """Convert an id received from an external boundary to a positive integer.

    Database primary keys are integers now.  A few boundaries (Celery payloads
    and old idempotency JSON) can still contain a numeric string, so accepting
    that representation avoids sending a VARCHAR bind value to PostgreSQL.
    Non-numeric legacy identifiers must fail before a database query is built.
    """
    if isinstance(value, bool):
        raise ValueError(f"{field_name} 必须是正整数")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} 必须是正整数") from exc
    if parsed <= 0:
        raise ValueError(f"{field_name} 必须是正整数")
    return parsed


def file_object_key(workspace_id: int, file_id: int, filename: str, version: int | None = None) -> str:
    if version is None:
        return f"workspaces/{workspace_id}/files/{file_id}/{filename}"
    return f"workspaces/{workspace_id}/files/{file_id}/versions/{version}/{filename}"


def is_pdf(filename: str) -> bool:
    return Path(filename).suffix.lower() == ".pdf"


def is_writable_text_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in {".md", ".txt", ".html", ".htm"}
