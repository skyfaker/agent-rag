import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.db import get_db
from app.main import app
from app.models import AuditLog, Chunk, FileAsset, FileVersion, Memory, ModelConfig, PromptConfig, Task, Workspace
from app.service.file_service import file_service


@pytest.fixture
def api_client(db_session):
    async def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db

    async def request(method: str, path: str, **kwargs):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    yield request
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_file_stats_tool_route(api_client, db_session) -> None:
    workspace = Workspace(name="stats-api")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add(FileAsset(workspace=workspace, name="report.pdf", object_key="stats-report", status="failed"))
    await db_session.commit()
    response = await api_client(
        "POST", "/api/v1/tools/get_file_stats/execute",
        json={"workspace_id": workspace.id, "arguments": {}},
    )
    assert response.status_code == 200
    assert response.json()["total"]["total_files"] == 1
    assert response.json()["total"]["pdf_files"] == 1
    assert response.json()["total"]["not_indexed_files"] == 1


@pytest.mark.asyncio
async def test_agent_and_tool_management_routes(api_client, db_session) -> None:
    tools_response = await api_client("GET", "/api/v1/tools")
    assert tools_response.status_code == 200
    assert "retrieve_knowledge" in {item["name"] for item in tools_response.json()}

    created = await api_client(
        "POST",
        "/api/v1/agents",
        json={"name": "api-agent", "allowed_tools": ["retrieve_knowledge"]},
    )
    assert created.status_code == 200
    agent_id = created.json()["id"]
    assert created.json()["allowed_tools"] == ["retrieve_knowledge"]

    updated = await api_client(
        "PATCH", f"/api/v1/agents/{agent_id}", json={"status": "active", "max_steps": 3}
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "active"
    assert updated.json()["version"] == 2

    disabled = await api_client(
        "PATCH", "/api/v1/tools/retrieve_knowledge", json={"enabled": False}
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False

    deleted = await api_client("DELETE", f"/api/v1/agents/{agent_id}")
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_memory_routes_validate_scope_and_support_crud(api_client, db_session) -> None:
    workspace = Workspace(name="api-memory")
    db_session.add(workspace)
    await db_session.commit()

    created = await api_client(
        "POST",
        "/api/v1/memories",
        json={"content": "只在测试工作区生效", "scope": "workspace", "workspace_id": workspace.id},
    )
    assert created.status_code == 200
    memory_id = created.json()["id"]

    listed = await api_client("GET", "/api/v1/memories", params={"workspace_id": workspace.id})
    assert [item["id"] for item in listed.json()] == [memory_id]

    updated = await api_client("PATCH", f"/api/v1/memories/{memory_id}", json={"confidence": 0.5})
    assert updated.status_code == 200
    assert updated.json()["confidence"] == 0.5

    invalid = await api_client(
        "POST", "/api/v1/memories", json={"content": "bad", "scope": "workspace"}
    )
    assert invalid.status_code == 400

    deleted = await api_client("DELETE", f"/api/v1/memories/{memory_id}")
    assert deleted.status_code == 204
    assert (await db_session.execute(select(Memory).where(Memory.id == memory_id))).scalars().all() == []


@pytest.mark.asyncio
async def test_folder_routes_create_and_list_for_workspace(api_client, db_session) -> None:
    workspace = Workspace(name="api-folders")
    db_session.add(workspace)
    await db_session.commit()
    await db_session.refresh(workspace)

    created = await api_client(
        "POST",
        f"/api/v1/workspaces/{workspace.id}/folders",
        json={"name": "年度报告"},
    )
    assert created.status_code == 200
    assert created.json()["name"] == "年度报告"
    assert created.json()["file_count"] == 0

    duplicate = await api_client(
        "POST",
        f"/api/v1/workspaces/{workspace.id}/folders",
        json={"name": " 年度报告 "},
    )
    assert duplicate.status_code == 409

    listed = await api_client("GET", f"/api/v1/workspaces/{workspace.id}/folders")
    assert [(item["name"], item["file_count"]) for item in listed.json()] == [("年度报告", 0)]


@pytest.mark.asyncio
async def test_todo_routes_and_retrieval_route(api_client, db_session, monkeypatch) -> None:
    workspace = Workspace(name="api-todos")
    db_session.add(workspace)
    await db_session.commit()

    created = await api_client(
        "POST",
        "/api/v1/todos",
        json={"title": "检查混合检索", "workspace_id": workspace.id, "priority": 2},
    )
    assert created.status_code == 200
    todo_id = created.json()["id"]
    completed = await api_client("PATCH", f"/api/v1/todos/{todo_id}", json={"status": "completed"})
    assert completed.status_code == 200
    assert completed.json()["completed_at"] is not None
    listed = await api_client("GET", "/api/v1/todos", params={"workspace_id": workspace.id, "status": "completed"})
    assert [item["id"] for item in listed.json()] == [todo_id]

    async def fake_search(*args, **kwargs):
        return [{"chunk_id": "chunk-1", "source": "milvus", "text": "向量结果"}]

    monkeypatch.setattr("app.api.routers.retrieval.retrieval_service.search", fake_search)
    search = await api_client(
        "POST",
        "/api/v1/retrieval/search",
        json={"query": "向量", "workspace_id": workspace.id, "sources": ["milvus"]},
    )
    assert search.status_code == 200
    assert search.json()["items"][0]["source"] == "milvus"


@pytest.mark.asyncio
async def test_conversation_message_persists_run_and_messages(api_client, db_session, monkeypatch) -> None:
    workspace = Workspace(name="api-conversation")
    db_session.add(workspace)
    await db_session.commit()

    run_count = 0

    async def fake_run_agent(*args, **kwargs):
        nonlocal run_count
        run_count += 1
        return "测试回答", [{"chunk_id": "chunk-1"}], [{"tool": "retrieve_knowledge", "ok": True}]

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    conversation = await api_client(
        "POST", "/api/v1/conversations", json={"title": "测试对话", "workspace_id": workspace.id}
    )
    assert conversation.status_code == 200
    conversation_id = conversation.json()["id"]

    response = await api_client(
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "你好"},
        headers={"X-Trace-ID": "conversation-trace-001", "Idempotency-Key": "message-request-1"},
    )
    assert response.status_code == 200
    assert response.headers["X-Trace-ID"] == "conversation-trace-001"
    assert response.json()["answer"] == "测试回答"
    assert response.json()["run_id"]
    assert response.json()["workspace_ids"] == [workspace.id]

    replay = await api_client(
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "你好"},
        headers={"Idempotency-Key": "message-request-1"},
    )
    assert replay.status_code == 200
    assert replay.json() == response.json()
    assert run_count == 1

    conflict = await api_client(
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "另一条消息"},
        headers={"Idempotency-Key": "message-request-1"},
    )
    assert conflict.status_code == 409

    messages = await api_client("GET", f"/api/v1/conversations/{conversation_id}/messages")
    assert [item["role"] for item in messages.json()] == ["user", "assistant"]
    assert [item["workspace_ids"] for item in messages.json()] == [[workspace.id], [workspace.id]]
    runs = await api_client("GET", f"/api/v1/runs?conversation_id={conversation_id}")
    assert runs.status_code == 200
    assert runs.json()[0]["status"] == "completed"
    assert runs.json()[0]["trace_id"] == "conversation-trace-001"
    assert runs.json()[0]["tool_trace"][0]["ok"] is True


@pytest.mark.asyncio
async def test_conversation_stream_route_returns_sse_events(api_client, db_session, monkeypatch) -> None:
    workspace = Workspace(name="api-conversation-stream")
    db_session.add(workspace)
    await db_session.commit()

    async def fake_run_agent(*args, **kwargs):
        await kwargs["token_callback"]("流式回答")
        return "流式回答", [], []

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    conversation = await api_client(
        "POST", "/api/v1/conversations", json={"title": "流式对话", "workspace_id": workspace.id}
    )
    conversation_id = conversation.json()["id"]

    response = await api_client(
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages/stream",
        json={"content": "请流式回答"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert [event["type"] for event in events] == ["answer_delta", "done"]
    assert events[-1]["answer"] == "流式回答"


@pytest.mark.asyncio
async def test_conversation_sidebar_state_can_be_updated(api_client) -> None:
    first = await api_client("POST", "/api/v1/conversations", json={"title": "第一条对话"})
    second = await api_client("POST", "/api/v1/conversations", json={"title": "第二条对话"})
    first_id = first.json()["id"]

    updated = await api_client(
        "PATCH",
        f"/api/v1/conversations/{first_id}",
        json={"title": "重命名后的对话", "pinned": True},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "重命名后的对话"
    assert updated.json()["pinned"] is True
    assert updated.json()["archived"] is False

    listed = await api_client("GET", "/api/v1/conversations")
    assert listed.json()[0]["id"] == first_id

    archived = await api_client("PATCH", f"/api/v1/conversations/{first_id}", json={"archived": True})
    assert archived.status_code == 200
    assert archived.json()["archived"] is True
    assert archived.json()["pinned"] is True
    assert second.json()["archived"] is False

    restored = await api_client("PATCH", f"/api/v1/conversations/{first_id}", json={"archived": False, "pinned": False})
    assert restored.status_code == 200
    assert restored.json()["archived"] is False
    assert restored.json()["pinned"] is False


@pytest.mark.asyncio
async def test_conversation_supports_zero_or_multiple_workspaces(api_client, db_session) -> None:
    first = Workspace(name="api-conversation-scope-1")
    second = Workspace(name="api-conversation-scope-2")
    db_session.add_all([first, second])
    await db_session.commit()

    unscoped = await api_client("POST", "/api/v1/conversations", json={"title": "不绑定知识库", "workspace_ids": []})
    assert unscoped.status_code == 200
    assert unscoped.json()["workspace_id"] is None
    assert unscoped.json()["workspace_ids"] == []

    scoped = await api_client(
        "POST",
        "/api/v1/conversations",
        json={"title": "多知识库对话", "workspace_ids": [first.id, second.id]},
    )
    assert scoped.status_code == 200
    assert scoped.json()["workspace_id"] is None
    assert scoped.json()["workspace_ids"] == [first.id, second.id]


@pytest.mark.asyncio
async def test_each_conversation_turn_persists_its_effective_workspace_scope(api_client, db_session, monkeypatch) -> None:
    first = Workspace(name="api-message-scope-1")
    second = Workspace(name="api-message-scope-2")
    db_session.add_all([first, second])
    await db_session.commit()

    async def fake_run_agent(*args, **kwargs):
        return "按本轮范围回答", [], []

    monkeypatch.setattr("app.service.conversation_service.run_agent", fake_run_agent)
    conversation = await api_client(
        "POST",
        "/api/v1/conversations",
        json={"title": "逐轮知识库范围", "workspace_ids": [first.id]},
    )
    conversation_id = conversation.json()["id"]

    for index, workspace_ids in enumerate(([first.id], [second.id], []), start=1):
        response = await api_client(
            "POST",
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": f"第 {index} 轮", "workspace_ids": workspace_ids},
            headers={"Idempotency-Key": f"message-scope-{index}"},
        )
        assert response.status_code == 200
        assert response.json()["workspace_ids"] == workspace_ids

    messages = await api_client("GET", f"/api/v1/conversations/{conversation_id}/messages")
    assert [item["workspace_ids"] for item in messages.json()] == [
        [first.id], [first.id], [second.id], [second.id], [], [],
    ]


@pytest.mark.asyncio
async def test_file_delete_route_removes_database_storage_and_index(api_client, db_session, monkeypatch) -> None:
    workspace = Workspace(name="api-delete")
    asset = FileAsset(
        workspace=workspace,
        name="delete.pdf",
        object_key="workspaces/ws-api-delete/file.pdf",
        status="completed",
    )
    version = FileVersion(
        file=asset,
        version=1,
        object_key=asset.object_key,
        content_hash="hash",
    )
    chunk = Chunk(
        chunk_key="chunk-api-delete-key",
        file=asset,
        file_version=version,
        workspace=workspace,
        text="content",
    )
    db_session.add_all([workspace, asset, version, chunk])
    await db_session.flush()
    task = Task(file=asset, kind="ingest", payload={"file_id": asset.id, "profile_id": "p-test"})
    db_session.add(task)
    await db_session.commit()

    class Storage:
        def __init__(self):
            self.deleted = []

        def delete(self, key):
            self.deleted.append(key)

    storage = Storage()
    monkeypatch.setattr(file_service, "storage", storage)
    deleted_from_index = []

    async def delete_from_index(file_id, profile_id):
        deleted_from_index.append((file_id, profile_id))

    monkeypatch.setattr(
        "app.service.container.indexing_service",
        SimpleNamespace(delete_file=delete_from_index),
    )

    response = await api_client(
        "DELETE",
        f"/api/v1/files/{asset.id}",
        headers={"Idempotency-Key": "delete-request-1"},
    )
    assert response.status_code == 204
    assert storage.deleted == [asset.object_key]
    assert deleted_from_index == [(asset.id, "p-test")]
    assert (await db_session.execute(select(FileAsset).where(FileAsset.id == asset.id))).scalars().all() == []
    assert (await db_session.execute(select(Chunk).where(Chunk.id == chunk.id))).scalars().all() == []
    assert (await db_session.execute(select(FileVersion).where(FileVersion.id == version.id))).scalars().all() == []
    assert (await db_session.execute(select(Task).where(Task.id == task.id))).scalars().all() == []
    assert (await db_session.execute(select(AuditLog).where(AuditLog.resource_id == asset.id))).scalars().first()

    replay = await api_client(
        "DELETE",
        f"/api/v1/files/{asset.id}",
        headers={"Idempotency-Key": "delete-request-1"},
    )
    assert replay.status_code == 204


@pytest.mark.asyncio
async def test_file_chunks_route_filters_versions_and_orders_chunks(api_client, db_session) -> None:
    workspace = Workspace(name="api-chunks")
    asset = FileAsset(
        workspace=workspace,
        name="chunks.pdf",
        object_key="chunks.pdf",
        status="completed",
    )
    version_one = FileVersion(
        file=asset,
        version=1,
        object_key="chunks-v1.pdf",
        content_hash="hash-1",
    )
    version_two = FileVersion(
        file=asset,
        version=2,
        object_key="chunks-v2.pdf",
        content_hash="hash-2",
    )
    db_session.add_all(
        [
            workspace,
            asset,
            version_one,
            version_two,
            Chunk(chunk_key="chunk-api-b-key", file=asset, file_version=version_one, workspace=workspace, text="page two", page_number=2),
            Chunk(chunk_key="chunk-api-a-key", file=asset, file_version=version_one, workspace=workspace, text="page one", page_number=1),
            Chunk(chunk_key="chunk-api-v2-key", file=asset, file_version=version_two, workspace=workspace, text="new version", page_number=1),
        ]
    )
    await db_session.commit()

    all_chunks = await api_client("GET", f"/api/v1/files/{asset.id}/chunks")
    assert all_chunks.status_code == 200
    assert [item["text"] for item in all_chunks.json()] == ["page one", "new version", "page two"]

    version_chunks = await api_client(
        "GET", f"/api/v1/files/{asset.id}/chunks", params={"version_number": 1, "page_number": 2}
    )
    assert version_chunks.status_code == 200
    assert [item["text"] for item in version_chunks.json()] == ["page two"]

    missing_version = await api_client(
        "GET", f"/api/v1/files/{asset.id}/chunks", params={"version_number": 99}
    )
    assert missing_version.status_code == 404


@pytest.mark.asyncio
async def test_model_and_prompt_settings_are_persisted(api_client, db_session) -> None:
    initial = await api_client("GET", "/api/v1/settings")
    assert initial.status_code == 200
    assert initial.json()["llm"]["kind"] == "llm"
    assert initial.json()["embedding"]["kind"] == "embedding"
    assert initial.json()["prompt"]["is_default"] is True

    updated = await api_client(
        "PUT",
        "/api/v1/settings",
        json={
            "llm": {
                "base_url": "http://llm.test/v1",
                "api_key": "llm-key",
                "model": "chat-model",
                "temperature": 0.3,
            },
            "embedding": {
                "base_url": "http://embedding.test/v1",
                "api_key": "embedding-key",
                "model": "embedding-model",
                "dimension": 1024,
                "api_format": "openai",
            },
            "prompt": {"name": "assistant-system", "content": "使用证据回答问题。"},
        },
    )
    assert updated.status_code == 200
    assert updated.json()["llm"]["model"] == "chat-model"
    assert updated.json()["embedding"]["dimension"] == 1024
    assert updated.json()["system_prompt"] == "使用证据回答问题。"

    model_rows = (await db_session.execute(select(ModelConfig).order_by(ModelConfig.kind))).scalars().all()
    assert {(item.kind, item.model, item.is_default) for item in model_rows} == {
        ("embedding", "embedding-model", True),
        ("llm", "chat-model", True),
    }
    prompt = (await db_session.execute(select(PromptConfig).where(PromptConfig.is_default.is_(True)))).scalars().one()
    assert prompt.name == "assistant-system"
    assert prompt.content == "使用证据回答问题。"

    models = await api_client("GET", "/api/v1/settings/models", params={"kind": "embedding"})
    prompts = await api_client("GET", "/api/v1/settings/prompts", params={"prompt_type": "system"})
    assert models.status_code == 200
    assert [item["model"] for item in models.json()] == ["embedding-model"]
    assert prompts.status_code == 200
    assert prompts.json()[0]["content"] == "使用证据回答问题。"


@pytest.mark.asyncio
async def test_model_connection_test_routes(api_client, db_session, monkeypatch) -> None:
    async def fake_test(payload):
        assert payload["kind"] == "llm"
        return {
            "ok": True,
            "kind": "llm",
            "model": payload["model"],
            "message": "LLM 连接成功",
            "latency_ms": 1.2,
            "error": None,
        }

    monkeypatch.setattr("app.api.routers.settings.test_model_connection", fake_test)
    unsaved = await api_client(
        "POST",
        "/api/v1/settings/models/test-connection",
        json={"kind": "llm", "base_url": "http://llm", "api_key": "key", "model": "chat"},
    )
    assert unsaved.status_code == 200
    assert unsaved.json()["ok"] is True
    assert unsaved.json()["model"] == "chat"

    model = ModelConfig(kind="llm", name="saved", base_url="http://llm", api_key="key", model="chat")
    db_session.add(model)
    await db_session.commit()

    async def fake_saved(db, model_id):
        assert model_id == model.id
        return {"ok": False, "kind": "llm", "model": "chat", "message": "模型连接失败", "latency_ms": 2.0, "error": "timeout"}

    monkeypatch.setattr("app.api.routers.settings.test_saved_model_connection", fake_saved)
    saved = await api_client("POST", f"/api/v1/settings/models/{model.id}/test-connection")
    assert saved.status_code == 200
    assert saved.json()["ok"] is False
    assert saved.json()["error"] == "timeout"
