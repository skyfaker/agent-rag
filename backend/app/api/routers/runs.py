from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...models import AgentRun
from ...schemas import AgentRunOut
from ...service.run_service import run_service
from ...service.task_service import task_service


router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


@router.get("", response_model=list[AgentRunOut])
async def list_runs(conversation_id: int | None = None, db: AsyncSession = Depends(get_db)):
    return await run_service.list(db, conversation_id)


@router.get("/{run_id}", response_model=AgentRunOut)
async def get_run(run_id: int, db: AsyncSession = Depends(get_db)):
    return await run_service.get(db, run_id)


@router.get("/{run_id}/events")
async def run_events(run_id: int, db: AsyncSession = Depends(get_db)):
    async def events():
        run = await db.get(AgentRun, run_id)
        if run:
            import json

            yield f"data: {json.dumps({'status': run.status, 'answer': run.answer}, ensure_ascii=False)}\n\n"
            return
        yield f"data: {{\"status\": \"{await task_service.status(db, run_id)}\"}}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")
