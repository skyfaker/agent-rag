from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents.runtime import run_agent
from ..models import Agent, AgentRun, Conversation, Memory, Message, Workspace
from ..observability import ensure_trace_id, logger
from ..schemas import ConversationCreate, ConversationUpdate, MessageCreate
from ..utils import NotFoundError, ServiceError
from .idempotency_service import idempotency_service


class ConversationService:
    async def create(self, db: AsyncSession, payload: ConversationCreate) -> Conversation:
        workspace_ids = list(dict.fromkeys(payload.workspace_ids or ([payload.workspace_id] if payload.workspace_id is not None else [])))
        workspaces = []
        for workspace_id in workspace_ids:
            workspace = await db.get(Workspace, workspace_id)
            if not workspace:
                raise NotFoundError("工作区不存在")
            workspaces.append(workspace)
        primary_workspace_id = workspace_ids[0] if len(workspace_ids) == 1 else None
        logger.info("conversation create requested workspace_ids={} title_chars={}", workspace_ids, len(payload.title))
        item = Conversation(
            title=payload.title,
            workspace=workspaces[0] if primary_workspace_id is not None else None,
            workspace_ids=workspace_ids,
        )
        db.add(item)
        await db.commit()
        await db.refresh(item)
        logger.info("conversation created conversation_id={} workspace_id={}", item.id, item.workspace_id)
        return item

    async def list(self, db: AsyncSession) -> list[Conversation]:
        return (await db.execute(select(Conversation).order_by(Conversation.pinned.desc(), Conversation.updated_at.desc()))).scalars().all()

    async def update(self, db: AsyncSession, conversation_id: int, payload: ConversationUpdate) -> Conversation:
        conversation = await db.get(Conversation, conversation_id)
        if not conversation:
            raise NotFoundError("对话不存在")
        original_updated_at = conversation.updated_at
        if payload.title is not None:
            title = payload.title.strip()
            if not title:
                raise ServiceError("对话名称不能为空")
            conversation.title = title
        if payload.archived is not None:
            conversation.archived = payload.archived
        if payload.pinned is not None:
            conversation.pinned = payload.pinned
        # 重命名、归档和置顶属于会话资料操作，不应伪装成新的对话活动，
        # 否则侧边栏会因为修改名称而改变会话原本的位置。
        conversation.updated_at = original_updated_at
        await db.commit()
        await db.refresh(conversation)
        logger.info(
            "conversation updated conversation_id={} archived={} pinned={}",
            conversation.id,
            conversation.archived,
            conversation.pinned,
        )
        return conversation

    async def messages(self, db: AsyncSession, conversation_id: int) -> list[Message]:
        conversation = await db.get(Conversation, conversation_id)
        if not conversation:
            raise NotFoundError("对话不存在")
        rows = (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.asc())
            )
        ).scalars().all()
        return rows

    async def send_message(
        self,
        db: AsyncSession,
        conversation_id: int,
        payload: MessageCreate,
        return_run_id: bool = False,
        return_process_trace: bool = False,
        idempotency_key: str | None = None,
        trace_callback: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None,
        token_callback: Callable[[str], Awaitable[None]] | None = None,
        thinking_callback: Callable[[str], Awaitable[None]] | None = None,
    ) -> (
        tuple[str, list[dict]]
        | tuple[str, list[dict], int, list[int]]
        | tuple[str, list[dict], int, list[int], list[dict[str, Any]]]
    ):
        conversation = await db.get(Conversation, conversation_id)
        if not conversation:
            raise NotFoundError("对话不存在")
        conversation_workspace_ids = list(getattr(conversation, "workspace_ids", None) or [])
        if not conversation_workspace_ids and conversation.workspace_id is not None:
            conversation_workspace_ids = [conversation.workspace_id]
        workspace_ids = list(dict.fromkeys(payload.workspace_ids)) if payload.workspace_ids is not None else conversation_workspace_ids
        for workspace_id in workspace_ids:
            if not await db.get(Workspace, workspace_id):
                raise NotFoundError("工作区不存在")
        primary_workspace_id = workspace_ids[0] if len(workspace_ids) == 1 else None
        trace_id = ensure_trace_id()
        logger.info(
            "conversation run started conversation_id={} workspace_ids={} agent_id={} query={}",
            conversation_id,
            workspace_ids,
            payload.agent_id,
            payload.content[:100],
        )
        agent_prompt = ""
        model_profile: dict = {}
        allowed_tools: list[str] = []
        allowed_subagents: list[int] = []
        max_steps = 8
        workspace_policy = "workspace_write"
        agent = None
        if payload.agent_id:
            agent = await db.get(Agent, payload.agent_id)
            if not agent:
                raise NotFoundError("Agent 不存在")
            agent_prompt = agent.system_prompt
            model_profile = agent.model_profile
            allowed_tools = agent.allowed_tools
            allowed_subagents = agent.allowed_subagents
            max_steps = agent.max_steps
            workspace_policy = agent.workspace_policy
        record = await idempotency_service.begin(
            db,
            f"conversation:{conversation_id}:message",
            idempotency_key,
            {"content": payload.content, "agent_id": payload.agent_id, "workspace_ids": workspace_ids},
        )
        if record and record.status == "completed" and record.response_json:
            response = record.response_json
            logger.info("conversation message replayed conversation_id={} run_id={}", conversation_id, response.get("run_id"))
            if return_run_id:
                replay = (
                    response["answer"],
                    response.get("evidence", []),
                    response["run_id"],
                    response.get("workspace_ids", workspace_ids),
                )
                if return_process_trace:
                    return (*replay, response.get("process_trace", []))
                return replay
            return response["answer"], response.get("evidence", [])
        history_rows = (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.desc())
                .limit(10)
            )
        ).scalars().all()
        memories = await self._memories_for_context(db, primary_workspace_id, conversation.id)
        db.add(
            Message(
                conversation=conversation,
                role="user",
                content=payload.content,
                workspace_ids=workspace_ids,
            )
        )
        run = AgentRun(
            conversation=conversation,
            agent=agent if payload.agent_id else None,
            trace_id=trace_id,
            question=payload.content,
            status="running",
        )
        db.add(run)
        await db.commit()
        process_trace: list[dict[str, Any]] = []
        try:
            async def publish_thinking(content: str) -> None:
                value = content.strip()
                if not value:
                    return
                if process_trace and process_trace[-1].get("kind") == "thinking" and process_trace[-1].get("content") == value:
                    return
                process_trace.append({"kind": "thinking", "content": value})
                if thinking_callback:
                    await thinking_callback(value)

            async def publish_tool_trace(trace: list[dict]) -> None:
                for index, item in enumerate(trace):
                    step = {"kind": "tool", "tool_index": index, **dict(item)}
                    existing_index = next(
                        (position for position, current in enumerate(process_trace)
                         if current.get("kind") == "tool" and current.get("tool_index") == index),
                        None,
                    )
                    if existing_index is None:
                        process_trace.append(step)
                    else:
                        process_trace[existing_index] = step
                run.tool_trace = [dict(item) for item in trace]
                await db.commit()
                if trace_callback:
                    await trace_callback([dict(item) for item in trace])

            answer, evidence, tool_trace = await run_agent(
                db,
                payload.content,
                primary_workspace_id,
                agent_prompt,
                [{"role": row.role, "content": row.content} for row in reversed(history_rows)],
                [item.content for item in memories],
                model_profile,
                allowed_tools,
                max_steps,
                allowed_subagents,
                conversation.id,
                workspace_policy,
                return_trace=True,
                workspace_ids=workspace_ids,
                trace_callback=publish_tool_trace,
                token_callback=token_callback,
                thinking_callback=publish_thinking,
            )
            for index, item in enumerate(tool_trace):
                step = {"kind": "tool", "tool_index": index, **dict(item)}
                existing_index = next(
                    (position for position, current in enumerate(process_trace)
                     if current.get("kind") == "tool" and current.get("tool_index") == index),
                    None,
                )
                if existing_index is None:
                    process_trace.append(step)
                else:
                    process_trace[existing_index] = step
        except asyncio.CancelledError:
            run_internal_id = run.id
            logger.info("conversation run cancelled conversation_id={} run_id={}", conversation_id, run_internal_id)
            await db.rollback()
            run = await db.get(AgentRun, run_internal_id)
            if run:
                run.status, run.error, run.completed_at = "cancelled", "用户停止了本次回答", datetime.now(timezone.utc)
                await db.commit()
            await idempotency_service.fail(db, record, "用户停止了本次回答")
            raise
        except Exception as exc:
            run_internal_id = run.id
            logger.exception("conversation run failed conversation_id={} run_id={}", conversation_id, run.id)
            await db.rollback()
            run = await db.get(AgentRun, run_internal_id)
            if run:
                run.status, run.error, run.completed_at = "failed", str(exc), datetime.now(timezone.utc)
                await db.commit()
            await idempotency_service.fail(db, record, str(exc))
            raise
        run.answer, run.evidence, run.tool_trace = answer, evidence, tool_trace
        run.status, run.completed_at = "completed", datetime.now(timezone.utc)
        db.add(
            Message(
                conversation=conversation,
                role="assistant",
                content=answer,
                workspace_ids=workspace_ids,
                metadata_json={"evidence": evidence, "tool_trace": tool_trace, "process_trace": process_trace, "run_id": run.id},
            )
        )
        await db.commit()
        response = {"answer": answer, "evidence": evidence, "run_id": run.id, "workspace_ids": workspace_ids, "process_trace": process_trace}
        await idempotency_service.complete(
            db,
            record,
            response_json=response,
            resource_type="agent_run",
            resource_id=run.id,
        )
        logger.info(
            "conversation run completed conversation_id={} run_id={} evidence_count={} tool_count={}",
            conversation_id,
            run.id,
            len(evidence),
            len(tool_trace),
        )
        if return_run_id:
            result = (answer, evidence, run.id, workspace_ids)
            if return_process_trace:
                return (*result, process_trace)
            return result
        return answer, evidence

    async def stream_message(
        self,
        db: AsyncSession,
        conversation_id: int,
        payload: MessageCreate,
        idempotency_key: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run one conversation turn and expose its ordered SSE events."""
        events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def publish_tool_trace(trace: list[dict[str, Any]]) -> None:
            await events.put({"type": "tool_trace", "tool_trace": [dict(item) for item in trace]})

        async def publish_thinking(content: str) -> None:
            await events.put({"type": "thinking", "content": content})

        async def publish_token(token: str) -> None:
            await events.put({"type": "answer_delta", "delta": token})

        async def worker() -> None:
            try:
                answer, evidence, run_id, workspace_ids, process_trace = await self.send_message(
                    db,
                    conversation_id,
                    payload,
                    return_run_id=True,
                    return_process_trace=True,
                    idempotency_key=idempotency_key,
                    trace_callback=publish_tool_trace,
                    token_callback=publish_token,
                    thinking_callback=publish_thinking,
                )
                run = await db.get(AgentRun, run_id)
                await events.put(
                    {
                        "type": "done",
                        "answer": answer,
                        "evidence": evidence,
                        "tool_trace": run.tool_trace if run else [],
                        "process_trace": process_trace,
                        "run_id": run_id,
                        "workspace_ids": workspace_ids,
                    }
                )
            except Exception as exc:
                await events.put({"type": "error", "message": str(exc) or "对话请求失败"})
            finally:
                await events.put(None)

        task = asyncio.create_task(worker())
        try:
            while True:
                event = await events.get()
                if event is None:
                    break
                yield event
        finally:
            if not task.done():
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    @staticmethod
    async def _memories_for_context(
        db: AsyncSession,
        workspace_id: int | None,
        conversation_id: int,
    ) -> list[Memory]:
        from .memory_service import memory_service

        return await memory_service.list_for_context(db, workspace_id, conversation_id)


conversation_service = ConversationService()
