import json
from unittest.mock import Mock

import pytest
import pytest_asyncio

from app.agents.tools import DEFAULT_AGENT_TOOLS, execute_tool
from app.models import FileAsset, FileVersion, Workspace
from app.service.file_service import file_service
from app.service.file_stats_service import get_file_stats
from app.service.tool_service import tool_service


@pytest_asyncio.fixture
async def stats_data(db_session, monkeypatch):
    workspaces = [Workspace(name=name) for name in ["reports", "notes", "empty", "outside"]]
    db_session.add_all(workspaces)
    await db_session.flush()
    files = [
        FileAsset(workspace=workspaces[0], name=f"report-{i}.PDF", object_key=f"report-{i}", status="completed")
        for i in range(105)
    ]
    files += [
        FileAsset(workspace=workspaces[0], name="waiting.pdf", object_key="waiting", status="uploading"),
        FileAsset(workspace=workspaces[0], name="broken.pdf", object_key="broken", status="failed"),
        FileAsset(workspace=workspaces[0], name="removed.pdf", object_key="removed", status="deleting_storage"),
        FileAsset(workspace=workspaces[1], name="no-extension", mime_type="application/pdf", object_key="pdf", status="parsing"),
        FileAsset(workspace=workspaces[1], name="notes.txt", object_key="notes", status="custom_pending"),
        FileAsset(workspace=workspaces[3], name="secret.pdf", object_key="secret", status="failed"),
    ]
    db_session.add_all(files)
    await db_session.flush()
    # Versions must not inflate the number of logical files.
    db_session.add_all([
        FileVersion(file=files[0], version=version, object_key=f"v{version}", content_hash=str(version), size=1)
        for version in [1, 2]
    ])
    await db_session.commit()
    reader = Mock(side_effect=AssertionError("Statistics must not read object storage"))
    monkeypatch.setattr(file_service.storage, "get", reader)
    return workspaces, reader


@pytest.mark.asyncio
async def test_stats_count_all_files_and_preserve_status_meaning(db_session, stats_data):
    workspaces, reader = stats_data
    result = json.loads(await execute_tool(
        db_session, "get_file_stats", {}, workspace_ids=[w.id for w in workspaces[:3]] + [workspaces[0].id],
    ))
    assert result["ok"] is True
    assert result["source"] == "database"
    assert result["total"] == {
        "total_files": 110, "pdf_files": 109, "completed_files": 105,
        "not_indexed_files": 4, "processing_files": 2, "failed_files": 1, "deleting_files": 1,
        "by_status": {"completed": 105, "uploading": 1, "failed": 1, "deleting_storage": 1, "parsing": 1, "custom_pending": 1},
    }
    assert [row["total_files"] for row in result["workspaces"]] == [108, 2, 0]
    assert result["workspaces"][2]["by_status"] == {}
    assert "未核验" in result["index_status_basis"]
    reader.assert_not_called()


@pytest.mark.asyncio
async def test_stats_can_narrow_but_not_expand_message_scope(db_session, stats_data):
    workspaces, _ = stats_data
    selection = [w.id for w in workspaces[:2]]
    result = json.loads(await execute_tool(
        db_session, "get_file_stats", {"workspace_id": workspaces[1].id}, workspace_ids=selection,
    ))
    assert result["total"]["total_files"] == 2
    assert len(result["workspaces"]) == 1
    for requested in [workspaces[3].id, "1", True, None]:
        denied = json.loads(await execute_tool(
            db_session, "get_file_stats", {"workspace_id": requested}, workspace_ids=selection,
        ))
        assert denied["ok"] is False


@pytest.mark.asyncio
async def test_stats_empty_scope_and_legacy_scope(db_session, stats_data):
    workspaces, _ = stats_data
    legacy = json.loads(await execute_tool(db_session, "get_file_stats", {}, workspace_id=workspaces[0].id))
    assert legacy["total"]["total_files"] == 108
    empty = json.loads(await execute_tool(
        db_session, "get_file_stats", {}, workspace_id=workspaces[0].id, workspace_ids=[],
    ))
    assert empty["ok"] is False
    assert "请选择" in empty["error"] or "请先选择" in empty["error"]
    with pytest.raises(ValueError, match="不存在"):
        await get_file_stats(db_session, [99999])


@pytest.mark.asyncio
async def test_stats_tool_is_registered_and_exposed_by_default(db_session):
    names, schemas = await tool_service.enabled_schemas(db_session, DEFAULT_AGENT_TOOLS)
    assert "get_file_stats" in names
    schema = next(item["function"] for item in schemas if item["function"]["name"] == "get_file_stats")
    assert "workspace_id" in schema["parameters"]["properties"]
