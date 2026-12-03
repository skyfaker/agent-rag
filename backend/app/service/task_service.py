from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Task
from ..observability import logger
from ..utils import NotFoundError


class TaskService:
    async def list(self, db: AsyncSession) -> list[Task]:
        return (await db.execute(select(Task).order_by(Task.created_at.desc()).limit(100))).scalars().all()

    async def status(self, db: AsyncSession, task_id: int) -> str:
        task = await db.get(Task, task_id)
        logger.info("task status requested task_id={} status={}", task_id, task.status if task else "not_found")
        return task.status if task else "not_found"

    async def get(self, db: AsyncSession, task_id: int) -> Task:
        task = await db.get(Task, task_id)
        if not task:
            raise NotFoundError("任务不存在")
        logger.info("task fetched task_id={} status={} progress={}", task_id, task.status, task.progress)
        return task


task_service = TaskService()
