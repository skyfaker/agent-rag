import json
from typing import Any, Awaitable, Callable, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from ..observability import compact_for_log, ensure_trace_id, logger
from ..service.model_client import OpenAICompatibleLLM
from ..service.runtime_settings import DEFAULT_SYSTEM_PROMPT, get_runtime_settings
from .tools import DEFAULT_AGENT_TOOLS, execute_tool, retrieve_knowledge


class AgentState(TypedDict, total=False):
    question: str
    workspace_id: int | None
    workspace_ids: list[int] | None
    system_prompt: str
    evidence: list[dict]
    answer: str
    history: list[dict]
    memories: list[str]
    model_profile: dict
    allowed_tools: list[str]
    allowed_subagents: list[int]
    conversation_id: int | None
    workspace_policy: str
    max_steps: int
    messages: list[dict[str, Any]]
    pending_tool_calls: list[dict[str, Any]]
    tool_trace: list[dict[str, Any]]
    steps: int


def _evidence_context(evidence: list[dict]) -> str:
    return "\n\n".join(
        f"[{item.get('file_name', item.get('metadata', {}).get('file_name', '文件'))} p.{item.get('page_number') or '-'}]\n{item['text']}"
        for item in evidence
    )


def _initial_messages(
    system_prompt: str,
    question: str,
    evidence: list[dict],
    history: list[dict] | None,
    memories: list[str] | None,
) -> list[dict[str, Any]]:
    recent_history = "\n".join(
        f"{item.get('role', 'user')}: {item.get('content', '')}"
        for item in (history or [])[-10:]
    )
    memory_context = "\n".join(memories or [])
    return [
        {"role": "system", "content": system_prompt or get_runtime_settings()["system_prompt"] or DEFAULT_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"历史上下文：\n{recent_history or '无'}\n\n"
                f"长期记忆：\n{memory_context or '无'}\n\n"
                f"问题：{question}\n\n知识库证据：\n{_evidence_context(evidence) or '无'}"
            ),
        },
    ]


async def _call_model(
    system_prompt: str,
    question: str,
    evidence: list[dict],
    history: list[dict] | None = None,
    memories: list[str] | None = None,
    model_profile: dict | None = None,
) -> str:
    context = _evidence_context(evidence)
    llm = OpenAICompatibleLLM.from_profile(model_profile)
    if not llm.configured:
        if not evidence:
            return "当前未配置 OpenAI-compatible 模型服务，且知识库中没有检索到相关内容。"
        return "未配置模型服务，以下是知识库检索结果：\n\n" + context
    return await llm.generate(_initial_messages(system_prompt, question, evidence, history, memories))


def _assistant_message(response: dict[str, Any]) -> dict[str, Any]:
    calls = [
        {
            "id": call["id"],
            "type": "function",
            "function": {"name": call["name"], "arguments": call.get("arguments", "{}")},
        }
        for call in response.get("tool_calls", [])
    ]
    message: dict[str, Any] = {"role": "assistant", "content": response.get("content") or None}
    if calls:
        message["tool_calls"] = calls
    return message


async def run_agent(
    db: AsyncSession,
    question: str,
    workspace_id: int | None = None,
    system_prompt: str = "",
    history: list[dict] | None = None,
    memories: list[str] | None = None,
    model_profile: dict | None = None,
    allowed_tools: list[str] | None = None,
    max_steps: int = 8,
    allowed_subagents: list[int] | None = None,
    conversation_id: int | None = None,
    workspace_policy: str = "workspace_write",
    _depth: int = 0,
    return_trace: bool = False,
    workspace_ids: list[int] | None = None,
    trace_callback: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None,
    token_callback: Callable[[str], Awaitable[None]] | None = None,
    thinking_callback: Callable[[str], Awaitable[None]] | None = None,
) -> tuple[str, list[dict]] | tuple[str, list[dict], list[dict]]:
    """Run the retrieval/answer graph and its bounded tool loop."""
    from langgraph.graph import END, START, StateGraph

    from ..service.tool_service import tool_service

    ensure_trace_id()
    logger.info(
        "agent run started workspace_id={} conversation_id={} max_steps={}",
        workspace_id,
        conversation_id,
        max_steps,
    )
    enabled_tools, tool_schemas = await tool_service.enabled_schemas(
        db, allowed_tools or DEFAULT_AGENT_TOOLS
    )
    if workspace_policy in {"read_only", "no_write"}:
        blocked = {"write_text_file", "manage_todos", "save_memory"}
        enabled_tools = [name for name in enabled_tools if name not in blocked]
        tool_schemas = [schema for schema in tool_schemas if schema["function"]["name"] not in blocked]
    if workspace_policy == "no_tools":
        enabled_tools, tool_schemas = [], []

    if thinking_callback:
        await thinking_callback("正在理解问题并规划下一步。")
    logger.info(
        "agent tools resolved tools={} workspace_policy={}",
        enabled_tools,
        workspace_policy,
    )

    async def retrieve(state: AgentState) -> AgentState:
        trace = list(state.get("tool_trace", []))
        retrieval_arguments: dict[str, Any] = {"query": state["question"]}
        if state.get("workspace_ids") is not None:
            retrieval_arguments["workspace_ids"] = state.get("workspace_ids") or []
        trace_entry = {"name": "retrieve_knowledge", "arguments": retrieval_arguments, "status": "running"}
        trace.append(trace_entry)
        if trace_callback:
            await trace_callback(trace)
        try:
            if state.get("workspace_ids") is None:
                evidence = await retrieve_knowledge(db, state["question"], state.get("workspace_id"))
            else:
                evidence = await retrieve_knowledge(
                    db,
                    state["question"],
                    state.get("workspace_id"),
                    workspace_ids=state.get("workspace_ids"),
                )
        except Exception as exc:
            trace_entry["result"] = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
            trace_entry["status"] = "failed"
            if trace_callback:
                await trace_callback(trace)
            raise
        trace_entry["result"] = json.dumps(
            {
                "ok": True,
                "count": len(evidence),
                "sources": [
                    {"file_name": item.get("file_name"), "page_number": item.get("page_number")}
                    for item in evidence[:8]
                ],
            },
            ensure_ascii=False,
        )
        trace_entry["status"] = "completed"
        if trace_callback:
            await trace_callback(trace)
        if thinking_callback:
            await thinking_callback("资料检索已完成，正在分析下一步。")
        logger.info("agent retrieval completed evidence_count={}", len(evidence))
        return {
            "evidence": evidence,
            "messages": _initial_messages(
                state.get("system_prompt", ""),
                state["question"],
                evidence,
                state.get("history"),
                state.get("memories"),
            ),
            "steps": 0,
            "tool_trace": trace,
        }

    async def model(state: AgentState) -> AgentState:
        llm = OpenAICompatibleLLM.from_profile(state.get("model_profile"))
        if thinking_callback:
            await thinking_callback("正在分析当前上下文并决定下一步。")
        if not llm.configured:
            logger.info("agent using unconfigured-model fallback")
            answer = await _call_model(
                state.get("system_prompt", ""),
                state["question"],
                state.get("evidence", []),
                state.get("history"),
                state.get("memories"),
                state.get("model_profile"),
            )
            if token_callback and answer:
                await token_callback(answer)
            return {
                "answer": answer,
                "pending_tool_calls": [],
            }
        if token_callback:
            response = await llm.chat_stream(state.get("messages", []), tool_schemas or None, token_callback)
        else:
            response = await llm.chat(state.get("messages", []), tool_schemas or None)
        calls = response.get("tool_calls", [])
        answer = response.get("content", "")
        logger.info(
            "agent model response step={} tool_call_count={} answer_chars={}",
            state.get("steps", 0) + 1,
            len(calls),
            len(answer or ""),
        )
        if calls and state.get("steps", 0) + 1 >= state.get("max_steps", 8):
            answer = answer or "已达到本次 Agent 的最大工具调用步数。"
            calls = []
        if calls and thinking_callback:
            await thinking_callback("已确定下一步操作，准备调用工具。")
        return {
            "messages": state.get("messages", []) + [_assistant_message(response)],
            "answer": answer,
            "pending_tool_calls": calls,
            "steps": state.get("steps", 0) + 1,
        }

    async def tools(state: AgentState) -> AgentState:
        messages = list(state.get("messages", []))
        trace = list(state.get("tool_trace", []))
        for call in state.get("pending_tool_calls", []):
            logger.info(
                "[agent tool] [started] [tool={}] call_id={} step={}",
                call.get("name"),
                call.get("id"),
                state.get("steps", 0),
            )
            logger.debug(
                "[agent tool] [input] [tool={}] call_id={} arguments={}",
                call.get("name"),
                call.get("id"),
                compact_for_log(call.get("arguments") or "{}"),
            )
            arguments: dict[str, Any] = {}
            try:
                arguments = json.loads(call.get("arguments") or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("工具参数必须是 JSON 对象")
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                result = json.dumps({"ok": False, "error": f"工具参数无效：{exc}"}, ensure_ascii=False)
                trace_entry = {"name": call.get("name"), "arguments": arguments, "result": result, "status": "failed"}
                trace.append(trace_entry)
                if trace_callback:
                    await trace_callback(trace)
            else:
                trace_entry = {"name": call.get("name"), "arguments": arguments, "status": "running"}
                trace.append(trace_entry)
                if trace_callback:
                    await trace_callback(trace)
                try:
                    if call.get("name") not in enabled_tools:
                        result = json.dumps({"ok": False, "error": "Agent 未获授权调用该工具"}, ensure_ascii=False)
                    else:
                        result = await execute_tool(
                            db,
                            call["name"],
                            arguments,
                            state.get("workspace_id"),
                            state.get("conversation_id"),
                            state.get("allowed_subagents", []),
                            _depth,
                            idempotency_key=call.get("id"),
                            workspace_ids=state.get("workspace_ids"),
                        )
                except Exception as exc:
                    result = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
                    trace_entry["result"] = result
                    trace_entry["status"] = "failed"
                    if trace_callback:
                        await trace_callback(trace)
                    raise
                trace_entry["result"] = result
                trace_entry["status"] = "failed" if '"ok": false' in result.lower() else "completed"
                if trace_callback:
                    await trace_callback(trace)
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "name": call.get("name", ""), "content": result})
            logger.debug(
                "[agent tool] [output] [tool={}] call_id={} result={}",
                call.get("name"),
                call.get("id"),
                compact_for_log(result),
            )
            logger.info(
                "[agent tool] [completed] [tool={}] call_id={} result_chars={}",
                call.get("name"),
                call.get("id"),
                len(result),
            )
        if state.get("pending_tool_calls") and thinking_callback:
            await thinking_callback("工具结果已返回，正在继续分析。")
        return {"messages": messages, "pending_tool_calls": [], "tool_trace": trace}

    def next_node(state: AgentState) -> str:
        return "tools" if state.get("pending_tool_calls") else END

    graph = StateGraph(AgentState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("model", model)
    graph.add_node("tools", tools)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "model")
    graph.add_conditional_edges("model", next_node, {"tools": "tools", END: END})
    graph.add_edge("tools", "model")
    result = await graph.compile().ainvoke(
        {
            "question": question,
            "workspace_id": workspace_id,
            "workspace_ids": workspace_ids,
            "system_prompt": system_prompt,
            "history": history or [],
            "memories": memories or [],
            "model_profile": model_profile or {},
            "allowed_tools": enabled_tools,
            "allowed_subagents": allowed_subagents or [],
            "conversation_id": conversation_id,
            "workspace_policy": workspace_policy,
            "max_steps": max(1, min(max_steps, 50)),
        }
    )
    answer = result.get("answer", "")
    evidence = result.get("evidence", [])
    logger.info(
        "agent run completed evidence_count={} tool_count={} answer_chars={}",
        len(evidence),
        len(result.get("tool_trace", [])),
        len(answer),
    )
    if return_trace:
        return answer, evidence, result.get("tool_trace", [])
    return answer, evidence
