import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from sqlalchemy import select

from app.db import Base
from app.models import AgentRun, Chunk, Conversation, FileAsset, FileVersion, Task, Workspace
from app.schemas import AgentCreate, ConversationCreate, MemoryCreate, MemoryUpdate, MessageCreate
from app.service.agent_service import agent_service
from app.service.conversation_service import conversation_service
from app.service.memory_service import memory_service
from app.service.tool_service import tool_service
from app.service.file_service import FileService


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        yield db
    await engine.dispose()


@pytest.mark.asyncio
async def test_agent_and_tool_management_are_persisted(session: AsyncSession) -> None:
    tools = await tool_service.list(session)
    assert {item.name for item in tools} >= {"retrieve_knowledge", "write_text_file"}

    agent = await agent_service.create(session, AgentCreate(name="researcher"))
    assert agent.allowed_tools == ["retrieve_knowledge"]

    await tool_service.delete(session, "retrieve_knowledge")
    enabled = await tool_service.enabled_names(session, ["retrieve_knowledge", "write_text_file"])
    assert enabled == ["write_text_file"]


@pytest.mark.asyncio
async def test_memory_crud_and_search(session: AsyncSession) -> None:
    memory = await memory_service.create(session, MemoryCreate(content="用户关注半导体供应链"))
    assert (await memory_service.list(session, query="半导体"))[0].id == memory.id

    updated = await memory_service.update(session, memory.id, MemoryUpdate(content="用户关注 AI 服务器"))
    assert updated.content == "用户关注 AI 服务器"
    await memory_service.delete(session, memory.id)
    assert await memory_service.list(session) == []


@pytest.mark.asyncio
async def test_context_memory_and_agent_run_are_isolated(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = Workspace(name="research")
    session.add(workspace)
    await session.commit()
    conversation = await conversation_service.create(session, ConversationCreate(workspace_id=workspace.id))

    await memory_service.create(session, MemoryCreate(content="global preference"))
    await memory_service.create(session, MemoryCreate(content="workspace fact", scope="workspace", workspace_id=workspace.id))
    await memory_service.create(
        session,
        MemoryCreate(content="conversation fact", scope="conversation", conversation_id=conversation.id),
    )
    context = await memory_service.list_for_context(session, workspace.id, conversation.id)
    assert {item.content for item in context} == {"global preference", "workspace fact", "conversation fact"}

    async def fake_run_agent(*args, **kwargs):
        assert kwargs["return_trace"] is True
        return "answer", [{"text": "evidence"}], [{"name": "retrieve_knowledge"}]

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    await conversation_service.send_message(session, conversation.id, MessageCreate(content="question"))
    run = (await session.execute(select(AgentRun))).scalars().one()
    assert run.status == "completed"
    assert run.tool_trace == [{"name": "retrieve_knowledge"}]


@pytest.mark.asyncio
async def test_message_workspace_scope_is_overridden_per_request(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = Workspace(name="request-scope")
    session.add(workspace)
    await session.commit()
    conversation = await conversation_service.create(session, ConversationCreate(workspace_id=workspace.id))
    captured: dict = {}

    async def fake_run_agent(*args, **kwargs):
        captured["workspace_id"] = args[2]
        captured["workspace_ids"] = kwargs["workspace_ids"]
        return "answer", [], []

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    await conversation_service.send_message(session, conversation.id, MessageCreate(content="不使用知识库", workspace_ids=[]))

    assert captured == {"workspace_id": None, "workspace_ids": []}
    await session.refresh(conversation)
    assert conversation.workspace_ids == [workspace.id]


@pytest.mark.asyncio
async def test_stream_message_emits_tool_and_answer_events_in_order(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = Workspace(name="streaming")
    session.add(workspace)
    await session.commit()
    conversation = await conversation_service.create(session, ConversationCreate(workspace_id=workspace.id))

    async def fake_run_agent(*args, **kwargs):
        await kwargs["trace_callback"]([{"name": "retrieve_knowledge", "status": "running"}])
        await kwargs["token_callback"]("流式回答")
        return "流式回答", [], [{"name": "retrieve_knowledge", "status": "completed"}]

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    events = [
        event
        async for event in conversation_service.stream_message(
            session,
            conversation.id,
            MessageCreate(content="请流式回答"),
        )
    ]

    assert [event["type"] for event in events] == ["tool_trace", "answer_delta", "done"]
    assert events[1]["delta"] == "流式回答"
    assert events[2]["answer"] == "流式回答"


@pytest.mark.asyncio
async def test_file_delete_cleans_database_storage_and_indexes(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    class Storage:
        def __init__(self):
            self.deleted = []

        def delete(self, key):
            self.deleted.append(key)

    class Indexing:
        def __init__(self):
            self.calls = []

        async def delete_file(self, file_id, profile_id):
            self.calls.append((file_id, profile_id))

    storage = Storage()
    indexing = Indexing()
    monkeypatch.setattr("app.service.container.indexing_service", indexing)
    workspace = Workspace(name="delete-test")
    asset = FileAsset(workspace=workspace, name="report.pdf", object_key="current", status="completed")
    version = FileVersion(file=asset, version=1, object_key="version", content_hash="hash")
    chunk = Chunk(chunk_key="chunk-delete-key", file=asset, file_version=version, workspace=workspace, text="text")
    session.add_all([workspace, asset, version, chunk])
    await session.commit()
    task = Task(file=asset, kind="ingest", payload={"profile_id": "profile-a"})
    session.add(task)
    await session.commit()

    await FileService(storage).delete(session, asset.id)
    assert set(storage.deleted) == {"current", "version"}
    assert indexing.calls == [(asset.id, "profile-a")]
    assert (await session.execute(select(FileAsset).where(FileAsset.id == asset.id))).scalars().all() == []
    assert (await session.execute(select(FileVersion).where(FileVersion.id == version.id))).scalars().all() == []
    assert (await session.execute(select(Chunk).where(Chunk.id == chunk.id))).scalars().all() == []
    assert (await session.execute(select(Task).where(Task.file_id == asset.id))).scalars().all() == []
