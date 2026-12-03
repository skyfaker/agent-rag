from __future__ import annotations

import json
import fnmatch
import re
import shlex
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import FileAsset
from ..observability import ensure_trace_id, logger
from ..service.container import retrieval_service
from ..service.idempotency_service import idempotency_service


TOOL_CATALOG = {
    "retrieve_knowledge": "检索当前工作区的关键词和向量知识库",
    "get_file_stats": "统计当前消息选中知识库的文件总数、PDF 数、未完成索引数及处理状态；精确计数应使用此工具。基于数据库状态，不验证外部索引是否存在",
    "read_file": "读取当前消息选中的知识库内的文件内容",
    "write_text_file": "生成文本文件的新版本；必须显式确认",
    "glob": "在当前消息选中的知识库内按文件名模式查找文件，例如 **/*.pdf",
    "grep": "在当前消息选中的知识库文件内容中查找文本或正则表达式",
    "bash": "在当前消息选中的知识库内执行受限虚拟命令，仅允许 ls、cat、head、tail、wc、glob、grep",
    "manage_todos": "创建、查询、更新、完成和删除当前工作区或对话的 TODO",
    "save_memory": "保存一条长期记忆供后续对话使用",
    "delegate_to_agent": "把一个明确的问题委派给授权的子 Agent",
}


TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "get_file_stats": {
        "type": "function",
        "function": {
            "name": "get_file_stats",
            "description": TOOL_CATALOG["get_file_stats"],
            "parameters": {
                "type": "object",
                "properties": {
                    "workspace_id": {"type": "integer", "description": "可选，仅统计本轮已选知识库中的某一个；省略则按知识库分别统计并汇总"},
                },
                "additionalProperties": False,
            },
        },
    },
    "retrieve_knowledge": {
        "type": "function",
        "function": {
            "name": "retrieve_knowledge",
            "description": TOOL_CATALOG["retrieve_knowledge"],
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "要检索的问题或关键词"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    "sources": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["elasticsearch", "milvus"]},
                        "description": "可选检索来源；省略时同时使用 Elasticsearch 和 Milvus",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    "read_file": {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": TOOL_CATALOG["read_file"],
            "parameters": {
                "type": "object",
                "properties": {"file_id": {"type": "integer"}},
                "required": ["file_id"],
                "additionalProperties": False,
            },
        },
    },
    "write_text_file": {
        "type": "function",
        "function": {
            "name": "write_text_file",
            "description": TOOL_CATALOG["write_text_file"],
            "parameters": {
                "type": "object",
                "properties": {
                    "file_id": {"type": "integer"},
                    "content": {"type": "string"},
                    "confirm": {"type": "boolean", "description": "必须为 true 才允许写入"},
                },
                "required": ["file_id", "content", "confirm"],
                "additionalProperties": False,
            },
        },
    },
    "glob": {
        "type": "function",
        "function": {
            "name": "glob",
            "description": TOOL_CATALOG["glob"],
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "文件模式，例如 **/*.md 或 *.pdf"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                "required": ["pattern"],
                "additionalProperties": False,
            },
        },
    },
    "grep": {
        "type": "function",
        "function": {
            "name": "grep",
            "description": TOOL_CATALOG["grep"],
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "要查找的文本或正则表达式"},
                    "glob": {"type": "string", "description": "可选的文件模式"},
                    "ignore_case": {"type": "boolean"},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 200},
                },
                "required": ["pattern"],
                "additionalProperties": False,
            },
        },
    },
    "bash": {
        "type": "function",
        "function": {
            "name": "bash",
            "description": TOOL_CATALOG["bash"],
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "单条受限命令，不支持管道、重定向和命令串"}},
                "required": ["command"],
                "additionalProperties": False,
            },
        },
    },
    "manage_todos": {
        "type": "function",
        "function": {
            "name": "manage_todos",
            "description": TOOL_CATALOG["manage_todos"],
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "create", "update", "complete", "delete"]},
                    "todo_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed", "cancelled"]},
                    "priority": {"type": "integer", "minimum": 0, "maximum": 3},
                    "scope": {"type": "string", "enum": ["conversation", "workspace"]},
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    },
    "save_memory": {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": TOOL_CATALOG["save_memory"],
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "scope": {"type": "string", "enum": ["user", "workspace", "conversation"]},
                    "source": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
                "required": ["content"],
                "additionalProperties": False,
            },
        },
    },
    "delegate_to_agent": {
        "type": "function",
        "function": {
            "name": "delegate_to_agent",
            "description": TOOL_CATALOG["delegate_to_agent"],
            "parameters": {
                "type": "object",
                "properties": {
                    "agent_id": {"type": "integer"},
                    "question": {"type": "string"},
                },
                "required": ["agent_id", "question"],
                "additionalProperties": False,
            },
        },
    },
}


DEFAULT_AGENT_TOOLS = [
    "retrieve_knowledge",
    "get_file_stats",
    "read_file",
    "write_text_file",
    "glob",
    "grep",
    "bash",
    "manage_todos",
    "save_memory",
]


def _virtual_path(asset: FileAsset) -> str:
    folder = getattr(asset, "folder", None)
    return f"{folder.name}/{asset.name}" if folder else asset.name


def _matches_glob(path: str, pattern: str) -> bool:
    normalized_path = path.replace("\\", "/")
    normalized_pattern = pattern.strip().replace("\\", "/")
    if not normalized_pattern:
        return False
    return (
        fnmatch.fnmatchcase(normalized_path, normalized_pattern)
        or fnmatch.fnmatchcase(normalized_path, normalized_pattern.removeprefix("**/"))
    )


async def _workspace_files(db: AsyncSession, workspace_ids: list[int], pattern: str | None = None) -> list[FileAsset]:
    rows = (
        await db.execute(
            select(FileAsset).where(FileAsset.workspace_id.in_(workspace_ids)).order_by(FileAsset.name.asc(), FileAsset.id.asc())
        )
    ).scalars().all()
    if not pattern:
        return list(rows)
    return [asset for asset in rows if _matches_glob(_virtual_path(asset), pattern)]


def _file_item(asset: FileAsset) -> dict[str, Any]:
    return {
        "file_id": asset.id,
        "workspace_id": asset.workspace_id,
        "name": asset.name,
        "path": _virtual_path(asset),
        "folder_id": asset.folder_id,
        "status": asset.status,
        "mime_type": asset.mime_type,
        "size": asset.size,
    }


async def _read_asset_text(db: AsyncSession, asset: FileAsset) -> str:
    from ..service.file_service import file_service

    _, data = await file_service.read_content(db, asset.id, asset.workspace_id)
    if asset.name.lower().endswith(".pdf"):
        from ..rag.parser import extract_text

        return "\n\n".join(page["text"] for page in extract_text(asset.name, data))
    return data.decode("utf-8", errors="replace")


async def _glob_files(db: AsyncSession, workspace_ids: list[int], pattern: str, limit: int = 100) -> dict[str, Any]:
    if not pattern.strip():
        return {"ok": False, "error": "pattern 不能为空"}
    assets = await _workspace_files(db, workspace_ids, pattern)
    return {"ok": True, "pattern": pattern, "items": [_file_item(item) for item in assets[: min(max(limit, 1), 100)]]}


async def _grep_files(
    db: AsyncSession,
    workspace_ids: list[int],
    pattern: str,
    file_glob: str | None = None,
    ignore_case: bool = False,
    max_results: int = 100,
) -> dict[str, Any]:
    if not pattern.strip():
        return {"ok": False, "error": "pattern 不能为空"}
    try:
        matcher = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        return {"ok": False, "error": f"正则表达式无效：{exc}"}
    results: list[dict[str, Any]] = []
    for asset in await _workspace_files(db, workspace_ids, file_glob):
        try:
            content = await _read_asset_text(db, asset)
        except Exception as exc:
            logger.warning("[agent grep] [file_failed] file_id={} error={}", asset.id, str(exc))
            continue
        for line_number, line in enumerate(content.splitlines(), start=1):
            if matcher.search(line):
                results.append({"file_id": asset.id, "workspace_id": asset.workspace_id, "path": _virtual_path(asset), "line": line_number, "text": line})
                if len(results) >= min(max(max_results, 1), 200):
                    return {"ok": True, "pattern": pattern, "items": results}
    return {"ok": True, "pattern": pattern, "items": results}


async def _bash(db: AsyncSession, workspace_ids: list[int], command: str) -> dict[str, Any]:
    if any(token in command for token in (";", "|", "&", ">", "<", "$", "`", "(", ")")):
        return {"ok": False, "error": "bash 仅允许单条工作区虚拟命令，不允许 shell 拼接、管道或重定向"}
    try:
        parts = shlex.split(command)
    except ValueError as exc:
        return {"ok": False, "error": f"命令格式无效：{exc}"}
    if not parts:
        return {"ok": False, "error": "command 不能为空"}
    name, args = parts[0], parts[1:]
    if name == "glob":
        return await _glob_files(db, workspace_ids, args[0] if args else "**/*")
    if name == "grep":
        if not args:
            return {"ok": False, "error": "grep 需要 pattern"}
        return await _grep_files(db, workspace_ids, args[0], args[1] if len(args) > 1 else None)
    if name == "ls":
        return {"ok": True, "items": [_file_item(item) for item in await _workspace_files(db, workspace_ids, args[0] if args else None)]}
    if name in {"cat", "head", "tail", "wc"}:
        if not args:
            return {"ok": False, "error": f"{name} 需要文件路径"}
        assets = await _workspace_files(db, workspace_ids)
        matches = [item for item in assets if _virtual_path(item) == args[-1] or item.name == args[-1]]
        if not matches:
            return {"ok": False, "error": "文件不存在或不属于当前工作区"}
        if len(matches) > 1:
            return {"ok": False, "error": "匹配到多个同名文件，请使用 read_file 并指定 file_id", "items": [_file_item(item) for item in matches]}
        asset = matches[0]
        content = await _read_asset_text(db, asset)
        if name == "wc":
            return {"ok": True, "file_id": asset.id, "workspace_id": asset.workspace_id, "lines": len(content.splitlines()), "chars": len(content)}
        if name == "head":
            count = int(args[0]) if args and args[0].isdigit() else 10
            content = "\n".join(content.splitlines()[: max(1, min(count, 1000))])
        elif name == "tail":
            count = int(args[0]) if args and args[0].isdigit() else 10
            content = "\n".join(content.splitlines()[-max(1, min(count, 1000)):])
        return {"ok": True, "file_id": asset.id, "workspace_id": asset.workspace_id, "path": _virtual_path(asset), "content": content[:20000]}
    return {"ok": False, "error": f"不允许的 bash 命令：{name}"}


async def retrieve_knowledge(
    db: AsyncSession,
    query: str,
    workspace_id: int | None = None,
    limit: int = 8,
    sources: list[str] | None = None,
    workspace_ids: list[int] | None = None,
) -> list[dict]:
    """Knowledge retrieval tool exposed to the Agent runtime."""
    return await retrieval_service.search(
        db,
        query,
        workspace_id,
        limit,
        sources=sources,
        workspace_ids=workspace_ids,
    )


def _tool_error(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


async def execute_tool(
    db: AsyncSession,
    name: str,
    arguments: dict[str, Any],
    workspace_id: int | None = None,
    conversation_id: int | None = None,
    allowed_subagents: list[int] | None = None,
    depth: int = 0,
    idempotency_key: str | None = None,
    workspace_ids: list[int] | None = None,
) -> str:
    """Execute only registered, server-owned tools and return JSON text."""
    ensure_trace_id()
    logger.info(
        "[agent tool] [execution_started] [tool={}] workspace_id={} conversation_id={}",
        name,
        workspace_id,
        conversation_id,
    )
    if name not in TOOL_CATALOG:
        logger.warning("[agent tool] [rejected] [tool={}] reason=unregistered", name)
        return _tool_error(f"工具未注册：{name}")
    record = None
    try:
        # An explicit per-message scope overrides the legacy single workspace,
        # including an empty selection. Never infer scope from model arguments.
        file_workspace_ids = list(dict.fromkeys(workspace_ids)) if workspace_ids is not None else (
            [workspace_id] if workspace_id is not None else []
        )
        if name in {"get_file_stats", "glob", "grep", "bash", "read_file", "write_text_file"} and not file_workspace_ids:
            return _tool_error("当前消息未选择知识库，请先选择至少一个知识库后再使用文件工具")

        if name == "get_file_stats":
            from ..service.file_stats_service import get_file_stats

            selected_ids = file_workspace_ids
            if "workspace_id" in arguments:
                target_id = arguments["workspace_id"]
                if type(target_id) is not int:
                    return _tool_error("workspace_id 必须是整数")
                if target_id not in file_workspace_ids:
                    return _tool_error("只能统计当前消息选中的知识库")
                selected_ids = [target_id]
            return json.dumps(await get_file_stats(db, selected_ids), ensure_ascii=False)

        if name == "retrieve_knowledge":
            query = str(arguments.get("query", "")).strip()
            if not query:
                return _tool_error("query 不能为空")
            limit = max(1, min(int(arguments.get("limit", 8)), 20))
            sources = arguments.get("sources")
            if sources is not None and not isinstance(sources, list):
                return _tool_error("sources 必须是数组")
            if sources is None and workspace_ids is None:
                result = await retrieve_knowledge(db, query, workspace_id, limit)
            elif sources is None:
                result = await retrieve_knowledge(db, query, workspace_id, limit, workspace_ids=workspace_ids)
            elif workspace_ids is None:
                result = await retrieve_knowledge(db, query, workspace_id, limit, sources)
            else:
                result = await retrieve_knowledge(db, query, workspace_id, limit, sources, workspace_ids)
            return json.dumps({"ok": True, "items": result}, ensure_ascii=False)

        if name in {"glob", "grep", "bash"}:
            if name == "glob":
                result = await _glob_files(
                    db,
                    file_workspace_ids,
                    str(arguments.get("pattern", "")),
                    int(arguments.get("limit", 100)),
                )
            elif name == "grep":
                result = await _grep_files(
                    db,
                    file_workspace_ids,
                    str(arguments.get("pattern", "")),
                    arguments.get("glob"),
                    bool(arguments.get("ignore_case", False)),
                    int(arguments.get("max_results", 100)),
                )
            else:
                result = await _bash(db, file_workspace_ids, str(arguments.get("command", "")))
            return json.dumps(result, ensure_ascii=False)

        if name == "manage_todos":
            if workspace_id is None and conversation_id is None:
                return _tool_error("TODO 必须绑定 workspace_id 或 conversation_id")
            from ..schemas import TodoCreate, TodoUpdate
            from ..service.todo_service import todo_service

            action = str(arguments.get("action", "")).strip()
            scope = str(arguments.get("scope", "conversation" if conversation_id is not None else "workspace"))
            scope_conversation_id = conversation_id if scope == "conversation" else None
            scope_workspace_id = workspace_id
            if action == "list":
                items = await todo_service.list(db, scope_workspace_id, scope_conversation_id)
                return json.dumps({"ok": True, "items": [
                    {"id": item.id, "title": item.title, "description": item.description, "status": item.status,
                     "priority": item.priority, "due_at": item.due_at.isoformat() if item.due_at else None}
                    for item in items
                ]}, ensure_ascii=False)
            try:
                todo_id = int(arguments.get("todo_id", 0))
            except (TypeError, ValueError):
                todo_id = 0
            if action == "create":
                title = str(arguments.get("title", "")).strip()
                if not title:
                    return _tool_error("创建 TODO 必须提供 title")
                item = await todo_service.create(
                    db,
                    TodoCreate(
                        title=title,
                        description=str(arguments.get("description", "")),
                        status=str(arguments.get("status", "pending")),
                        priority=int(arguments.get("priority", 0)),
                        workspace_id=scope_workspace_id,
                        conversation_id=scope_conversation_id,
                    ),
                )
                return json.dumps({"ok": True, "todo_id": item.id, "status": item.status}, ensure_ascii=False)
            if not todo_id:
                return _tool_error("该操作必须提供 todo_id")
            item = await todo_service.get_for_context(db, todo_id, workspace_id, conversation_id, scope)
            if action == "delete":
                await todo_service.delete(db, item.id)
                return json.dumps({"ok": True, "todo_id": item.id}, ensure_ascii=False)
            if action == "complete":
                updated = await todo_service.update(db, item.id, TodoUpdate(status="completed"))
            elif action == "update":
                update_values: dict[str, Any] = {}
                for key in ("title", "description", "status", "priority"):
                    if key in arguments:
                        update_values[key] = arguments[key]
                updated = await todo_service.update(
                    db,
                    item.id,
                    TodoUpdate(**update_values),
                )
            else:
                return _tool_error(f"不支持的 TODO 操作：{action}")
            return json.dumps({"ok": True, "todo_id": updated.id, "status": updated.status}, ensure_ascii=False)

        if name == "read_file":
            from ..service.file_service import file_service

            file_id = int(arguments.get("file_id", 0))
            asset = await db.get(FileAsset, file_id)
            if asset is None or asset.workspace_id not in file_workspace_ids:
                return _tool_error("文件不存在或不属于当前消息选中的知识库")
            asset, data = await file_service.read_content(db, file_id, asset.workspace_id)
            if asset.name.lower().endswith(".pdf"):
                from ..rag.parser import extract_text

                content = "\n\n".join(
                    f"[第 {page['page']} 页]\n{page['text']}" for page in extract_text(asset.name, data)
                )
            else:
                content = data.decode("utf-8", errors="replace")
            return json.dumps(
                {"ok": True, "file_id": asset.id, "workspace_id": asset.workspace_id, "name": asset.name, "content": content[:20000]},
                ensure_ascii=False,
            )

        if name == "write_text_file":
            if arguments.get("confirm") is not True:
                return _tool_error("写入文件必须提供 confirm=true")
            from ..schemas import FileWriteRequest
            from ..service.file_service import file_service

            file_id = int(arguments.get("file_id", 0))
            asset = await db.get(FileAsset, file_id)
            if asset is None or asset.workspace_id not in file_workspace_ids:
                return _tool_error("文件不存在或不属于当前消息选中的知识库")
            target_workspace_id = asset.workspace_id
            content = str(arguments.get("content", ""))
            record = await idempotency_service.begin(
                db,
                f"workspace:{target_workspace_id}:file:{file_id}:write-tool",
                idempotency_key,
                {"file_id": file_id, "content": content, "confirm": True},
            )
            if record and record.status == "completed" and record.response_json:
                logger.info("[agent tool] [replayed] [tool={}] operation=write file_id={}", name, file_id)
                return json.dumps(record.response_json, ensure_ascii=False)
            asset = await file_service.write_content(
                db,
                file_id,
                FileWriteRequest(content=content, confirm=True),
                target_workspace_id,
            )
            response = {"ok": True, "file_id": asset.id, "status": asset.status}
            await idempotency_service.complete(db, record, response_json=response, resource_type="file", resource_id=asset.id)
            return json.dumps(response, ensure_ascii=False)

        if name == "save_memory":
            from ..schemas import MemoryCreate
            from ..service.memory_service import memory_service

            content = str(arguments.get("content", "")).strip()
            if not content:
                return _tool_error("content 不能为空")
            scope = str(arguments.get("scope", "user"))
            scope_id: Any = workspace_id if scope == "workspace" else conversation_id if scope == "conversation" else "user"
            record = await idempotency_service.begin(
                db,
                f"{scope_id}:memory:create",
                idempotency_key,
                {
                    "content": content,
                    "scope": scope,
                    "source": str(arguments.get("source", "agent")),
                    "confidence": float(arguments.get("confidence", 1.0)),
                },
            )
            if record and record.status == "completed" and record.response_json:
                logger.info("[agent tool] [replayed] [tool={}] operation=save_memory scope={}", name, scope)
                return json.dumps(record.response_json, ensure_ascii=False)
            memory = await memory_service.create(
                db,
                MemoryCreate(
                    content=content,
                    scope=scope,
                    source=str(arguments.get("source", "agent")),
                    confidence=float(arguments.get("confidence", 1.0)),
                    workspace_id=workspace_id if scope == "workspace" else None,
                    conversation_id=conversation_id if scope == "conversation" else None,
                ),
            )
            response = {"ok": True, "memory_id": memory.id}
            await idempotency_service.complete(db, record, response_json=response, resource_type="memory", resource_id=memory.id)
            return json.dumps(response, ensure_ascii=False)

        if name == "delegate_to_agent":
            try:
                agent_id = int(arguments.get("agent_id", 0))
            except (TypeError, ValueError):
                return _tool_error("agent_id 必须是数字")
            question = str(arguments.get("question", "")).strip()
            if agent_id not in (allowed_subagents or []):
                return _tool_error("该 Agent 不在当前 Agent 的授权子 Agent 列表中")
            if depth >= 2:
                return _tool_error("子 Agent 委派深度不能超过 2")
            if not question:
                return _tool_error("question 不能为空")
            from ..models import Agent
            from .runtime import run_agent

            agent = await db.get(Agent, agent_id)
            if not agent:
                return _tool_error("目标 Agent 不存在")
            answer, evidence = await run_agent(
                db,
                question,
                workspace_id,
                agent.system_prompt,
                [],
                [],
                agent.model_profile,
                agent.allowed_tools,
                agent.max_steps,
                agent.allowed_subagents,
                conversation_id,
                agent.workspace_policy,
                depth + 1,
                workspace_ids=workspace_ids,
                )
            return json.dumps({"ok": True, "answer": answer, "evidence": evidence}, ensure_ascii=False)
    except Exception as exc:
        logger.exception("[agent tool] [failed] [tool={}]", name)
        await db.rollback()
        await idempotency_service.fail(db, record, str(exc))
        return _tool_error(str(exc))
    return _tool_error(f"工具未实现：{name}")
