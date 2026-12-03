from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import FileAsset, Workspace


def _empty_counts() -> dict:
    return {
        "total_files": 0,
        "pdf_files": 0,
        "completed_files": 0,
        "not_indexed_files": 0,
        "processing_files": 0,
        "failed_files": 0,
        "deleting_files": 0,
        "by_status": {},
    }


async def get_file_stats(db: AsyncSession, workspace_ids: list[int]) -> dict:
    """Count registered file assets using database metadata only."""
    selected = list(dict.fromkeys(workspace_ids))
    if not selected:
        raise ValueError("请先选择至少一个知识库")
    workspaces = (await db.execute(
        select(Workspace.id, Workspace.name).where(Workspace.id.in_(selected)).order_by(Workspace.id)
    )).all()
    if len(workspaces) != len(selected):
        raise ValueError("所选知识库不存在")

    summaries = {
        row.id: {"workspace_id": row.id, "workspace_name": row.name, **_empty_counts()}
        for row in workspaces
    }
    is_pdf = or_(func.lower(FileAsset.name).like("%.pdf"), func.lower(FileAsset.mime_type) == "application/pdf")
    rows = (await db.execute(
        select(
            FileAsset.workspace_id,
            FileAsset.status,
            func.count(FileAsset.id).label("file_count"),
            func.sum(case((is_pdf, 1), else_=0)).label("pdf_count"),
        )
        .where(FileAsset.workspace_id.in_(selected))
        .group_by(FileAsset.workspace_id, FileAsset.status)
    )).all()
    total = _empty_counts()
    for row in rows:
        for counts in (summaries[row.workspace_id], total):
            counts["total_files"] += row.file_count
            counts["pdf_files"] += row.pdf_count
            counts["by_status"][row.status] = counts["by_status"].get(row.status, 0) + row.file_count
            if row.status == "completed":
                counts["completed_files"] += row.file_count
            elif row.status.startswith("deleting"):
                counts["deleting_files"] += row.file_count
            else:
                counts["not_indexed_files"] += row.file_count
                if row.status in {"uploading", "parsing", "vectorizing", "pending", "queued", "processing"}:
                    counts["processing_files"] += row.file_count
                elif row.status == "failed":
                    counts["failed_files"] += row.file_count
    return {
        "ok": True,
        "source": "database",
        "index_status_basis": (
            "按 files.status 统计：completed_files 为处理流程已完成；not_indexed_files 为非 completed 且非删除中的文件，"
            "包含处理中、失败及其他未完成状态。未核验 Elasticsearch/Milvus 的实际索引；completed 不保证两路索引均存在。"
        ),
        "total": total,
        "workspaces": list(summaries.values()),
    }
