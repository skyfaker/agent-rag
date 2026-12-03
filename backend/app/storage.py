from pathlib import Path

from .config import settings


class ObjectStorage:
    def __init__(self) -> None:
        self.backend = settings.storage_backend.lower()
        if self.backend == "minio":
            self.client = None
        else:
            self.root = Path(settings.local_storage_dir).resolve()
            self.root.mkdir(parents=True, exist_ok=True)

    def put(self, object_key: str, data: bytes, content_type: str) -> None:
        if self.backend == "minio":
            from io import BytesIO

            self._ensure_minio().put_object(settings.minio_bucket, object_key, BytesIO(data), len(data), content_type)
            return
        target = self._safe_path(object_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get(self, object_key: str) -> bytes:
        if self.backend == "minio":
            response = self._ensure_minio().get_object(settings.minio_bucket, object_key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()
        return self._safe_path(object_key).read_bytes()

    def delete(self, object_key: str) -> None:
        """Remove an object, treating an already missing object as deleted."""
        if self.backend == "minio":
            self._ensure_minio().remove_object(settings.minio_bucket, object_key)
            return
        self._safe_path(object_key).unlink(missing_ok=True)

    def _safe_path(self, object_key: str) -> Path:
        candidate = (self.root / object_key).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError("invalid object key")
        return candidate

    def _ensure_minio(self):
        if self.client is None:
            from minio import Minio

            self.client = Minio(settings.minio_endpoint, access_key=settings.minio_access_key, secret_key=settings.minio_secret_key, secure=settings.minio_secure)
            if not self.client.bucket_exists(settings.minio_bucket):
                self.client.make_bucket(settings.minio_bucket)
        return self.client


storage = ObjectStorage()
