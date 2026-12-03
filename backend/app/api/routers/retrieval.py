from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import RetrievalSearchRequest
from ...service.container import retrieval_service


router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


@router.post("/search")
async def search(
    payload: RetrievalSearchRequest,
    db: AsyncSession = Depends(get_db),
):
    """Run hybrid retrieval; callers can select Elasticsearch/Milvus sources."""
    query = payload.query.strip()
    sources = payload.sources
    return {
        "items": await retrieval_service.search(
            db,
            query,
            payload.workspace_id,
            payload.limit,
            payload.profile_id,
            sources,
            payload.workspace_ids,
        ),
        "sources": sources or ["elasticsearch", "milvus"],
    }
