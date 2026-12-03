import json

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...models import AgentRun
from ...schemas import ConversationCreate, ConversationOut, ConversationUpdate, MessageCreate, MessageOut
from ...service.conversation_service import conversation_service


router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("", response_model=ConversationOut)
async def create_conversation(payload: ConversationCreate, db: AsyncSession = Depends(get_db)):
    item = await conversation_service.create(db, payload)
    return item


@router.get("", response_model=list[ConversationOut])
async def list_conversations(db: AsyncSession = Depends(get_db)):
    return await conversation_service.list(db)


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: int,
    payload: ConversationUpdate,
    db: AsyncSession = Depends(get_db),
):
    return await conversation_service.update(db, conversation_id, payload)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(conversation_id: int, db: AsyncSession = Depends(get_db)):
    return await conversation_service.messages(db, conversation_id)


@router.post("/{conversation_id}/messages/stream")
async def stream_message(
    conversation_id: int,
    payload: MessageCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    async def events():
        async for event in conversation_service.stream_message(
            db,
            conversation_id,
            payload,
            idempotency_key=idempotency_key,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: int,
    payload: MessageCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    answer, evidence, run_id, workspace_ids = await conversation_service.send_message(
        db, conversation_id, payload, return_run_id=True, idempotency_key=idempotency_key
    )
    run = await db.get(AgentRun, run_id)
    return {
        "answer": answer,
        "evidence": evidence,
        "tool_trace": run.tool_trace if run else [],
        "run_id": run_id,
        "workspace_ids": workspace_ids,
    }
