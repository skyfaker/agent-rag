import json

import pytest
from sqlalchemy import select

from app.agents.runtime import run_agent
from app.agents.tools import execute_tool
from app.models import Agent, Memory, Workspace
from app.service.model_client import OpenAICompatibleLLM


class FakeLLM:
    configured = True

    def __init__(self, responses):
        self.responses = iter(responses)
        self.received_tools = []

    async def chat(self, messages, tools=None):
        self.received_tools.append(tools or [])
        return next(self.responses)


@pytest.mark.asyncio
async def test_langgraph_runtime_executes_tool_and_returns_trace(db_session, monkeypatch) -> None:
    fake_llm = FakeLLM(
        [
            {
                "content": "",
                "tool_calls": [
                    {"id": "call-1", "name": "retrieve_knowledge", "arguments": '{"query":"合同"}'},
                ],
            },
            {"content": "基于知识库的回答", "tool_calls": []},
        ]
    )

    async def fake_retrieve(db, query, workspace_id=None, limit=8):
        return [{"chunk_id": "chunk-1", "text": "合同内容", "file_name": "合同.pdf", "page_number": 2}]

    monkeypatch.setattr(OpenAICompatibleLLM, "from_profile", classmethod(lambda cls, profile=None: fake_llm))
    monkeypatch.setattr("app.agents.runtime.retrieve_knowledge", fake_retrieve)
    monkeypatch.setattr("app.agents.tools.retrieve_knowledge", fake_retrieve)

    answer, evidence, trace = await run_agent(
        db_session,
        "合同是什么？",
        workspace_id=1,
        allowed_tools=["retrieve_knowledge"],
        max_steps=4,
        return_trace=True,
    )
    assert answer == "基于知识库的回答"
    assert evidence[0]["chunk_id"] == "chunk-1"
    assert trace[0]["name"] == "retrieve_knowledge"
    assert json.loads(trace[0]["result"])["ok"] is True
    assert fake_llm.received_tools[0][0]["function"]["name"] == "retrieve_knowledge"


@pytest.mark.asyncio
async def test_runtime_publishes_running_and_completed_tool_trace(db_session, monkeypatch) -> None:
    fake_llm = FakeLLM([
        {"content": "直接回答", "tool_calls": []},
    ])
    updates = []

    async def fake_retrieve(db, query, workspace_id=None, limit=8):
        return [{"chunk_id": "chunk-live", "text": "可用内容"}]

    async def publish(trace):
        updates.append([dict(item) for item in trace])

    monkeypatch.setattr(OpenAICompatibleLLM, "from_profile", classmethod(lambda cls, profile=None: fake_llm))
    monkeypatch.setattr("app.agents.runtime.retrieve_knowledge", fake_retrieve)

    await run_agent(
        db_session,
        "查询资料",
        workspace_id=1,
        allowed_tools=[],
        return_trace=True,
        trace_callback=publish,
    )

    assert updates[0][0]["name"] == "retrieve_knowledge"
    assert updates[0][0]["status"] == "running"
    assert updates[-1][0]["status"] == "completed"


@pytest.mark.asyncio
async def test_runtime_blocks_write_tool_under_read_only_policy(db_session, monkeypatch) -> None:
    fake_llm = FakeLLM(
        [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-write",
                        "name": "write_text_file",
                        "arguments": '{"file_id":"file-1","content":"x","confirm":true}',
                    },
                ],
            },
            {"content": "无法写入", "tool_calls": []},
        ]
    )
    monkeypatch.setattr(OpenAICompatibleLLM, "from_profile", classmethod(lambda cls, profile=None: fake_llm))
    monkeypatch.setattr("app.agents.runtime.retrieve_knowledge", lambda *args, **kwargs: _empty())

    answer, _, trace = await run_agent(
        db_session,
        "写入文件",
        workspace_id=1,
        allowed_tools=["write_text_file"],
        workspace_policy="read_only",
        return_trace=True,
    )
    assert answer == "无法写入"
    write_trace = next(item for item in trace if item["name"] == "write_text_file")
    assert json.loads(write_trace["result"])["ok"] is False
    assert "授权" in json.loads(write_trace["result"])["error"]
    assert all(schema["function"]["name"] != "write_text_file" for schema in fake_llm.received_tools[0])


async def _empty():
    return []


@pytest.mark.asyncio
async def test_save_memory_tool_binds_workspace_and_conversation(db_session) -> None:
    workspace = Workspace(name="tool-memory")
    db_session.add(workspace)
    await db_session.commit()

    result = await execute_tool(
        db_session,
        "save_memory",
        {"content": "用户偏好简洁回答", "scope": "workspace"},
        workspace_id=workspace.id,
    )
    payload = json.loads(result)
    assert payload["ok"] is True
    memory = (await db_session.execute(select(Memory).where(Memory.id == payload["memory_id"]))).scalars().one()
    assert memory.workspace_id == workspace.id
    assert memory.conversation_id is None


@pytest.mark.asyncio
async def test_save_memory_tool_replays_with_same_idempotency_key(db_session) -> None:
    first = await execute_tool(
        db_session,
        "save_memory",
        {"content": "重复请求只保存一次", "scope": "user"},
        idempotency_key="memory-request-1",
    )
    replay = await execute_tool(
        db_session,
        "save_memory",
        {"content": "重复请求只保存一次", "scope": "user"},
        idempotency_key="memory-request-1",
    )

    assert json.loads(replay) == json.loads(first)
    assert len((await db_session.execute(select(Memory))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_file_write_tool_requires_confirmation(db_session) -> None:
    result = await execute_tool(
        db_session,
        "write_text_file",
        {"file_id": 1, "content": "new", "confirm": False},
        workspace_id=1,
    )
    payload = json.loads(result)
    assert payload == {"ok": False, "error": "写入文件必须提供 confirm=true"}
