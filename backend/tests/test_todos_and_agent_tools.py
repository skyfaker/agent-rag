import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import execute_tool
from app.models import FileAsset, Folder, Workspace
from app.schemas import TodoCreate, TodoUpdate
from app.service.todo_service import todo_service


class Storage:
    def __init__(self, values: dict[str, bytes]):
        self.values = values

    def get(self, key: str) -> bytes:
        return self.values[key]


@pytest.mark.asyncio
async def test_todo_crud_and_scope(db_session: AsyncSession) -> None:
    workspace = Workspace(name="todo-workspace")
    db_session.add(workspace)
    await db_session.commit()

    item = await todo_service.create(
        db_session,
        TodoCreate(title="整理资料", workspace_id=workspace.id, priority=2),
    )
    assert item.id > 0
    assert (await todo_service.list(db_session, workspace.id))[0].title == "整理资料"

    updated = await todo_service.update(db_session, item.id, TodoUpdate(status="completed"))
    assert updated.status == "completed"
    assert updated.completed_at is not None
    with pytest.raises(Exception, match="不属于"):
        await todo_service.get_for_context(db_session, item.id, 999, None)

    await todo_service.delete(db_session, item.id)
    with pytest.raises(Exception, match="TODO 不存在"):
        await todo_service.get(db_session, item.id)


@pytest.mark.asyncio
async def test_agent_virtual_file_tools_are_workspace_scoped(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace(name="tool-workspace")
    other_workspace = Workspace(name="other-workspace")
    folder = Folder(workspace=workspace, name="docs")
    db_session.add_all([workspace, other_workspace, folder])
    await db_session.commit()
    asset = FileAsset(
        workspace=workspace,
        folder=folder,
        name="guide.md",
        object_key="guide-object",
        mime_type="text/markdown",
        size=24,
    )
    other = FileAsset(
        workspace=other_workspace,
        name="secret.md",
        object_key="secret-object",
        mime_type="text/markdown",
    )
    db_session.add_all([asset, other])
    await db_session.commit()
    from app.service.file_service import file_service

    monkeypatch.setattr(
        file_service,
        "storage",
        Storage({"guide-object": b"# Deploy\nrun the worker\n", "secret-object": b"run the worker"}),
    )

    glob_result = json.loads(await execute_tool(db_session, "glob", {"pattern": "**/*.md"}, workspace.id))
    assert glob_result["ok"] is True
    assert [item["path"] for item in glob_result["items"]] == ["docs/guide.md"]

    grep_result = json.loads(
        await execute_tool(db_session, "grep", {"pattern": "worker", "glob": "**/*.md"}, workspace.id)
    )
    assert grep_result["ok"] is True
    assert grep_result["items"][0]["file_id"] == asset.id

    bash_result = json.loads(await execute_tool(db_session, "bash", {"command": "cat docs/guide.md"}, workspace.id))
    assert "Deploy" in bash_result["content"]
    rejected = json.loads(await execute_tool(db_session, "bash", {"command": "cat docs/guide.md | grep worker"}, workspace.id))
    assert rejected["ok"] is False
    assert "管道" in rejected["error"]


@pytest.mark.asyncio
async def test_agent_todo_tool_creates_and_completes(db_session: AsyncSession) -> None:
    workspace = Workspace(name="agent-todo-workspace")
    db_session.add(workspace)
    await db_session.commit()

    created = json.loads(
        await execute_tool(
            db_session,
            "manage_todos",
            {"action": "create", "title": "检查索引", "priority": 1},
            workspace.id,
        )
    )
    assert created["ok"] is True
    todo_id = created["todo_id"]
    completed = json.loads(
        await execute_tool(
            db_session,
            "manage_todos",
            {"action": "complete", "todo_id": todo_id},
            workspace.id,
        )
    )
    assert completed == {"ok": True, "todo_id": todo_id, "status": "completed"}
