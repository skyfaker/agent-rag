from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import IdempotencyRecord
from ..observability import ensure_trace_id, logger
from ..utils import ServiceError


class IdempotencyService:
    """Coordinates replayable mutation results using a database uniqueness key."""

    async def begin(
        self,
        db: AsyncSession,
        scope_key: str,
        idempotency_key: str | None,
        request_data: Any,
    ) -> IdempotencyRecord | None:
        idempotency_key = idempotency_key.strip() if idempotency_key else None
        if not idempotency_key:
            return None
        if len(idempotency_key) > 200:
            raise ServiceError("Idempotency-Key 不能超过 200 个字符")

        request_hash = self._hash(request_data)
        statement = select(IdempotencyRecord).where(
            IdempotencyRecord.scope_key == scope_key,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
        record = (await db.execute(statement)).scalars().first()
        if record:
            return await self._reuse_or_reopen(db, record, request_hash)

        record = IdempotencyRecord(
            scope_key=scope_key,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            status="running",
            trace_id=ensure_trace_id(),
        )
        db.add(record)
        try:
            await db.commit()
        except IntegrityError:
            # Another request won the unique-key race. Read its durable record
            # and apply the same replay/conflict rules.
            await db.rollback()
            record = (await db.execute(statement)).scalars().one()
            return await self._reuse_or_reopen(db, record, request_hash)
        logger.info("idempotency request claimed scope={} key={} record_id={}", scope_key, idempotency_key, record.id)
        return record

    async def complete(
        self,
        db: AsyncSession,
        record: IdempotencyRecord | None,
        response_json: dict[str, Any] | None = None,
        resource_type: str | None = None,
        resource_id: int | None = None,
        response_status: int = 200,
    ) -> None:
        if not record:
            return
        record.status = "completed"
        record.response_json = response_json
        record.resource_type = resource_type
        record.resource_id = resource_id
        record.response_status = response_status
        record.error = None
        await db.commit()
        logger.info("idempotency request completed scope={} key={} record_id={}", record.scope_key, record.idempotency_key, record.id)

    async def fail(self, db: AsyncSession, record: IdempotencyRecord | None, error: str) -> None:
        if not record:
            return
        record.status = "failed"
        record.error = error[:4000]
        await db.commit()
        logger.warning("idempotency request failed scope={} key={} record_id={}", record.scope_key, record.idempotency_key, record.id)

    async def _reuse_or_reopen(
        self,
        db: AsyncSession,
        record: IdempotencyRecord,
        request_hash: str,
    ) -> IdempotencyRecord:
        if record.request_hash != request_hash:
            raise ServiceError("相同 Idempotency-Key 不能复用不同请求参数", status_code=409)
        if record.status == "completed":
            logger.info("idempotency request replayed scope={} key={} record_id={}", record.scope_key, record.idempotency_key, record.id)
            return record
        if record.status == "running":
            raise ServiceError("相同 Idempotency-Key 的请求正在处理中", status_code=409)
        record.status = "running"
        record.error = None
        record.trace_id = ensure_trace_id()
        await db.commit()
        logger.info("idempotency failed request reopened scope={} key={} record_id={}", record.scope_key, record.idempotency_key, record.id)
        return record

    @staticmethod
    def _hash(value: Any) -> str:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


idempotency_service = IdempotencyService()

__all__ = ["IdempotencyService", "idempotency_service"]
