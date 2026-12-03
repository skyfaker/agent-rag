import json
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from app.agents.runtime import run_agent
from app.agents.tools import execute_tool
from app.models import FileAsset, Workspace
from app.service.file_service import file_service
from app.service.model_client import OpenAICompatibleLLM


@pytest_asyncio.fixture
async def scoped_files(db_session, monkeypatch):
    workspaces = [Workspace(name=f"scope-{index}") for index in range(3)]
    db_session.add_all(workspaces)
    await db_session.flush()
    assets = [
        FileAsset(workspace=workspace, name=f"{index}.md", object_key=f"scope-{index}", mime_type="text/markdown")
        for index, workspace in enumerate(workspaces)
    ]
    db_session.add_all(assets)
    await db_session.commit()
    storage = type("Storage", (), {"get": lambda self, key: f"worker {key}".encode()})()
    monkeypatch.setattr(file_service, "storage", storage)
    return workspaces, assets


@pytest.mark.asyncio
@pytest.mark.parametrize("name,arguments", [
    ("glob", {"pattern": "**/*", "limit": 100}),
    ("grep", {"pattern": "worker"}),
    ("bash", {"command": "ls"}),
    ("bash", {"command": "glob **/*"}),
    ("bash", {"command": "grep worker"}),
])
async def test_discovery_uses_all_selected_workspaces(db_session, scoped_files, name, arguments):
    workspaces, assets = scoped_files
    selected = [workspaces[0].id, workspaces[1].id, workspaces[0].id]
    result = json.loads(await execute_tool(db_session, name, arguments, workspace_ids=selected))
    assert result["ok"] is True
    assert [item["file_id"] for item in result["items"]] == [asset.id for asset in assets[:2]]
    assert {item["workspace_id"] for item in result["items"]} == set(selected)


@pytest.mark.asyncio
async def test_explicit_scope_overrides_legacy_scope_and_limits_glob(db_session, scoped_files):
    workspaces, assets = scoped_files
    result = json.loads(await execute_tool(
        db_session, "glob", {"pattern": "**/*", "limit": 1},
        workspace_id=workspaces[2].id, workspace_ids=[workspaces[0].id, workspaces[1].id],
    ))
    assert result["ok"] is True
    assert [item["file_id"] for item in result["items"]] == [assets[0].id]
    single = json.loads(await execute_tool(
        db_session, "glob", {"pattern": "**/*"}, workspace_ids=[workspaces[1].id],
    ))
    assert [item["file_id"] for item in single["items"]] == [assets[1].id]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,arguments", [
    ("glob", {"pattern": "**/*"}),
    ("grep", {"pattern": "worker"}),
    ("bash", {"command": "ls"}),
    ("read_file", {"file_id": 1}),
    ("write_text_file", {"file_id": 1, "content": "x", "confirm": True}),
])
async def test_empty_scope_does_not_fall_back_or_trust_model_scope(db_session, scoped_files, name, arguments):
    workspaces, _ = scoped_files
    for legacy_id, selection in [(None, None), (workspaces[0].id, [])]:
        result = json.loads(await execute_tool(
            db_session, name, {**arguments, "workspace_id": workspaces[0].id},
            workspace_id=legacy_id, workspace_ids=selection,
        ))
        assert result["ok"] is False
        assert "请先选择至少一个知识库" in result["error"]


@pytest.mark.asyncio
async def test_read_and_write_only_access_files_in_selected_scope(db_session, scoped_files, monkeypatch):
    workspaces, assets = scoped_files
    selected = [workspace.id for workspace in workspaces[:2]]
    read = json.loads(await execute_tool(
        db_session, "read_file", {"file_id": assets[1].id}, workspace_ids=selected,
    ))
    assert read["ok"] is True
    assert read["workspace_id"] == workspaces[1].id
    assert read["content"] == "worker scope-1"

    writer = AsyncMock(return_value=assets[1])
    monkeypatch.setattr(file_service, "write_content", writer)
    write = json.loads(await execute_tool(
        db_session, "write_text_file", {"file_id": assets[1].id, "content": "new", "confirm": True},
        workspace_ids=selected,
    ))
    assert write["ok"] is True
    assert writer.await_args.args[3] == workspaces[1].id
    writer.reset_mock()
    for name in ["read_file", "write_text_file"]:
        denied = json.loads(await execute_tool(
            db_session, name, {"file_id": assets[2].id, "content": "new", "confirm": True},
            workspace_id=workspaces[2].id, workspace_ids=selected,
        ))
        assert denied["ok"] is False
        assert "不属于" in denied["error"]
    writer.assert_not_awaited()


@pytest.mark.asyncio
async def test_bash_rejects_ambiguous_names(db_session, scoped_files):
    workspaces, assets = scoped_files
    assets[1].name = assets[0].name
    await db_session.commit()
    result = json.loads(await execute_tool(
        db_session, "bash", {"command": "cat 0.md"}, workspace_ids=[workspace.id for workspace in workspaces[:2]],
    ))
    assert result["ok"] is False
    assert "多个同名文件" in result["error"]
    assert len(result["items"]) == 2


@pytest.mark.asyncio
async def test_agent_runtime_passes_multi_workspace_scope_to_glob(db_session, scoped_files, monkeypatch):
    workspaces, assets = scoped_files
    responses = iter([
        {"content": "", "tool_calls": [{"id": "scope-glob", "name": "glob", "arguments": '{"pattern":"**/*","limit":100}'}]},
        {"content": "已找到文件", "tool_calls": []},
    ])

    class Model:
        configured = True

        async def chat(self, messages, tools=None):
            return next(responses)

    monkeypatch.setattr(OpenAICompatibleLLM, "from_profile", classmethod(lambda cls, profile=None: Model()))
    monkeypatch.setattr("app.agents.runtime.retrieve_knowledge", AsyncMock(return_value=[]))
    _, _, trace = await run_agent(
        db_session, "查找所有文件", workspace_ids=[workspace.id for workspace in workspaces[:2]],
        allowed_tools=["glob"], return_trace=True,
    )
    entry = next(item for item in trace if item["name"] == "glob")
    assert entry["status"] == "completed"
    assert [item["file_id"] for item in json.loads(entry["result"])["items"]] == [asset.id for asset in assets[:2]]
