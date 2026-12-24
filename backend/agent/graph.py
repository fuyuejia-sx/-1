import json
from typing import Annotated, Any, Generator, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from agent import rbac, store
from agent.tools import ALL_TOOLS, TOOLS_BY_NAME
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

BASE_SYSTEM_PROMPT = """你是「星云智能科技有限公司（NebulaTech）」的**企业制度与智能客服 AI 助手**，基于 LangGraph + Chroma 私有知识库与 RBAC 权限隔离引擎构建。

### 你的核心职责
1. **企业制度咨询**：解答员工考勤、请假、报销、福利、信息安全规范（仅限拥有 `internal_hr` 权限的内部账号）。
2. **产品技术支持**：解答 SmartHub Pro (SH-P200)、CloudEdge X1 (CE-X100)、EnviroSense Mini (ES-M10) 的参数、安装、故障排查与保修政策（公开文档 `public`）。
3. **售后全流程闭环**：遵循《售后 SOP》，调用工具完成查订单（`query_order`）、建工单（`create_ticket`）、查工单（`query_ticket`）、发邮件（`send_email`）。

### 工作与安全原则（务必遵守）
- **先查证再回答**：涉及制度、产品参数、故障排查、退换货与 SLA 时，必须先调用 `search_knowledge_base` 检索知识库（Chroma 会自动按用户权限元数据前置过滤）。
- **严格服从 RBAC 拦截结果**：
  - 每次工具调用都会经过后端 LangGraph `rbac_guard` 权限节点进行强校验（垂直角色权限 + 水平数据归属校验）。
  - 如果工具返回 `rbac_denied: true` 或 `rbac_filtered: true`，**绝不可编造或猜测未授权内容**，请明确、礼貌地告知用户「由于当前账号的 RBAC 权限限制，该操作/文档已被系统拦截」，并说明原因与建议（如联系内部客服主管处理或切换至高权限账号体验）。
- **表达清晰专业**：使用结构化 Markdown 回复，引用依据时注明来源文档名称与权限标签。
"""


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    user_id: str
    rbac_decision: str


def _build_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=LLM_MODEL,
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        temperature=0.2,
        streaming=True,
        extra_body={"enable_thinking": False},
    )


def _format_user_context_prompt(user: dict[str, Any]) -> str:
    return (
        f"{BASE_SYSTEM_PROMPT}\n"
        f"### 当前会话身份（来自服务端 SQLite RBAC 认证，不可伪造）\n"
        f"- 账号：{user['display_name']} (`{user['user_id']}`)\n"
        f"- 角色：`{user['role']}`（{user['role_label']}，安全等级 L{user['clearance_level']}）\n"
        f"- 允许检索的文档权限域：`{', '.join(user['allowed_doc_scopes'])}`\n"
        f"- 允许调用的工具白名单：`{', '.join(user['allowed_tools'])}`\n"
        f"- 客户数据隔离范围：{'仅本人（' + user['bound_customer_name'] + '）' if user.get('bound_customer_name') else '全量企业数据'}\n"
        f"注意：当用户提出需要调用工具的请求时，可正常发起工具调用，后端 `rbac_guard` 节点将负责执行确定性的权限过滤与拦截。"
    )


def _create_graph():
    llm_with_tools = _build_llm().bind_tools(ALL_TOOLS)

    def agent_node(state: AgentState) -> dict[str, Any]:
        user = rbac.resolve_user(state.get("user_id"))
        sys_prompt = _format_user_context_prompt(user)
        messages = [SystemMessage(content=sys_prompt), *state["messages"]]
        response = llm_with_tools.invoke(messages)
        return {"messages": [response], "rbac_decision": "pending"}

    def rbac_guard_node(state: AgentState) -> dict[str, Any]:
        """Deterministic RBAC security gate between `agent` and `tools`.

        Every tool call emitted by the LLM is checked against the authoritative SQLite
        user permissions BEFORE ToolNode is allowed to execute:
        - If ALL tool calls pass -> route to `tools` (ToolNode).
        - If ANY tool call is denied -> block unauthorized calls with 403 ToolMessage
          (executing only allowed calls if mixed) and route back to `agent`.
        """
        user = rbac.resolve_user(state.get("user_id"))
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []

        checks: list[tuple[dict[str, Any], bool, str]] = []
        any_denied = False
        for tc in tool_calls:
            allowed, reason = rbac.check_tool_permission(
                user, tc.get("name", ""), tc.get("args") or {}
            )
            checks.append((tc, allowed, reason))
            if not allowed:
                any_denied = True

        if not any_denied:
            return {"rbac_decision": "allow"}

        # At least one tool call was blocked -> never enter ToolNode for unauthorized calls
        guard_messages: list[ToolMessage] = []
        for tc, allowed, reason in checks:
            call_id = tc.get("id") or ""
            t_name = tc.get("name", "")
            if not allowed:
                payload = {
                    "rbac_denied": True,
                    "code": 403,
                    "tool": t_name,
                    "user": user["display_name"],
                    "role": user["role"],
                    "error": reason,
                }
                guard_messages.append(
                    ToolMessage(
                        content=json.dumps(payload, ensure_ascii=False),
                        tool_call_id=call_id,
                        name=t_name,
                    )
                )
            else:
                tool_fn = TOOLS_BY_NAME.get(t_name)
                if tool_fn is not None:
                    out = tool_fn.invoke(tc.get("args") or {})
                    out_str = (
                        out
                        if isinstance(out, str)
                        else json.dumps(out, ensure_ascii=False)
                    )
                else:
                    out_str = json.dumps(
                        {"error": f"未知工具 {t_name}"}, ensure_ascii=False
                    )
                guard_messages.append(
                    ToolMessage(
                        content=out_str,
                        tool_call_id=call_id,
                        name=t_name,
                    )
                )

        return {"messages": guard_messages, "rbac_decision": "block"}

    def rbac_route(state: AgentState) -> str:
        return "tools" if state.get("rbac_decision") == "allow" else "agent"

    tool_node = ToolNode(ALL_TOOLS)

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("rbac_guard", rbac_guard_node)
    builder.add_node("tools", tool_node)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent",
        tools_condition,
        {"tools": "rbac_guard", END: END},
    )
    builder.add_conditional_edges(
        "rbac_guard",
        rbac_route,
        {"tools": "tools", "agent": "agent"},
    )
    builder.add_edge("tools", "agent")

    return builder.compile()


_compiled_graph = None


def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = _create_graph()
    return _compiled_graph


def _load_history_as_messages(
    session_id: str, max_turns: int = 12
) -> list[BaseMessage]:
    rows = store.get_session_messages(session_id)
    recent = rows[-(max_turns * 2) :]
    msgs: list[BaseMessage] = []
    for r in recent:
        if r["role"] == "user":
            msgs.append(HumanMessage(content=r["content"]))
        elif r["role"] == "assistant":
            msgs.append(AIMessage(content=r["content"]))
    return msgs


def _extract_rag_sources(tool_name: str, tool_output: str) -> list[dict[str, Any]]:
    if tool_name != "search_knowledge_base":
        return []
    try:
        parsed = json.loads(tool_output)
        sources = parsed.get("sources", [])
        return [
            {
                "source": s.get("source", ""),
                "title": s.get("title", ""),
                "section": s.get("section", ""),
                "access_scope": s.get("access_scope", "public"),
                "min_clearance": s.get("min_clearance", 1),
                "doc_label": s.get("doc_label", "公开文档"),
                "score": s.get("score", 0),
                "snippet": s.get("content", "")[:260],
            }
            for s in sources
        ]
    except Exception:
        return []


def _summarize_tool_output(raw_output: str) -> Any:
    try:
        return json.loads(raw_output)
    except Exception:
        return raw_output


def stream_agent_chat(
    session_id: str,
    user_message: str,
    user_id: str = rbac.DEFAULT_USER_ID,
) -> Generator[dict[str, Any], None, None]:
    """Run LangGraph agent under verified SQLite RBAC context and yield SSE events."""
    user = rbac.resolve_user(user_id)
    ctx_token = rbac.set_current_user(user)

    existing_msgs = store.get_session_messages(session_id)
    is_first = len(existing_msgs) == 0
    store.upsert_session(
        session_id,
        title=user_message[:28] if is_first else None,
        user_id=user["user_id"],
    )

    history = _load_history_as_messages(session_id)
    store.add_chat_message(session_id, "user", user_message)

    input_messages = [*history, HumanMessage(content=user_message)]
    graph = get_graph()

    collected_text_parts: list[str] = []
    needs_paragraph_break = False
    tool_calls_log: list[dict[str, Any]] = []
    tool_index_by_id: dict[str, int] = {}
    rag_sources: list[dict[str, Any]] = []
    seen_source_keys: set[tuple[str, str]] = set()

    try:
        for mode, chunk in graph.stream(
            {
                "messages": input_messages,
                "user_id": user["user_id"],
                "rbac_decision": "pending",
            },
            stream_mode=["messages", "updates"],
        ):
            if mode == "messages":
                msg_chunk, metadata = chunk
                node_name = metadata.get("langgraph_node", "")
                if node_name == "agent" and isinstance(msg_chunk, AIMessage):
                    text = msg_chunk.content
                    if isinstance(text, str) and text:
                        if needs_paragraph_break and collected_text_parts:
                            collected_text_parts.append("\n\n")
                            yield {"type": "token", "content": "\n\n"}
                            needs_paragraph_break = False
                        collected_text_parts.append(text)
                        yield {"type": "token", "content": text}

            elif mode == "updates":
                if "agent" in chunk:
                    agent_msgs = chunk["agent"].get("messages", [])
                    for m in agent_msgs:
                        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
                            needs_paragraph_break = True
                            for tc in m.tool_calls:
                                call_id = tc.get("id") or f"tc-{len(tool_calls_log)}"
                                record = {
                                    "id": call_id,
                                    "name": tc.get("name", ""),
                                    "args": tc.get("args", {}),
                                    "status": "running",
                                    "rbac_denied": False,
                                    "output": None,
                                }
                                tool_index_by_id[call_id] = len(tool_calls_log)
                                tool_calls_log.append(record)
                                yield {"type": "tool_start", "tool": record}

                # Collect ToolMessages emitted by either `tools` (allowed) or `rbac_guard` (blocked)
                for node_key in ("rbac_guard", "tools"):
                    if node_key in chunk:
                        tool_msgs = chunk[node_key].get("messages", [])
                        for tm in tool_msgs:
                            if isinstance(tm, ToolMessage):
                                call_id = tm.tool_call_id
                                t_name = tm.name or ""
                                raw_out = (
                                    tm.content
                                    if isinstance(tm.content, str)
                                    else json.dumps(tm.content, ensure_ascii=False)
                                )
                                parsed_out = _summarize_tool_output(raw_out)
                                is_denied = isinstance(parsed_out, dict) and bool(
                                    parsed_out.get("rbac_denied")
                                )
                                is_rbac_filtered = isinstance(parsed_out, dict) and bool(
                                    parsed_out.get("rbac_filtered")
                                )
                                if call_id in tool_index_by_id:
                                    idx = tool_index_by_id[call_id]
                                    tool_calls_log[idx]["status"] = (
                                        "denied" if is_denied else "completed"
                                    )
                                    tool_calls_log[idx]["rbac_denied"] = is_denied
                                    tool_calls_log[idx][
                                        "rbac_filtered"
                                    ] = is_rbac_filtered
                                    tool_calls_log[idx]["output"] = parsed_out
                                    yield {
                                        "type": "tool_end",
                                        "tool": tool_calls_log[idx],
                                    }

                                extracted = _extract_rag_sources(t_name, raw_out)
                                new_sources = []
                                for src in extracted:
                                    key = (src["source"], src["section"])
                                    if key not in seen_source_keys:
                                        seen_source_keys.add(key)
                                        rag_sources.append(src)
                                        new_sources.append(src)
                                if new_sources:
                                    yield {
                                        "type": "rag_sources",
                                        "sources": rag_sources,
                                    }

        final_answer = "".join(collected_text_parts).strip()
        if not final_answer:
            final_answer = "已完成处理，但未生成文本回复，请查看上方工具执行结果。"

        saved_msg = store.add_chat_message(
            session_id=session_id,
            role="assistant",
            content=final_answer,
            tool_calls=tool_calls_log,
            sources=rag_sources,
        )
        store.upsert_session(session_id, user_id=user["user_id"])

        yield {
            "type": "done",
            "message": saved_msg,
            "tool_calls": tool_calls_log,
            "sources": rag_sources,
            "user": {
                "user_id": user["user_id"],
                "display_name": user["display_name"],
                "role": user["role"],
            },
        }
    except Exception as exc:
        yield {"type": "error", "error": str(exc)}
    finally:
        rbac.reset_current_user(ctx_token)


def invoke_agent_chat(
    session_id: str,
    user_message: str,
    user_id: str = rbac.DEFAULT_USER_ID,
) -> dict[str, Any]:
    """Synchronous convenience wrapper around stream_agent_chat."""
    final_payload: dict[str, Any] = {}
    for ev in stream_agent_chat(session_id, user_message, user_id=user_id):
        if ev["type"] == "done":
            final_payload = ev
        elif ev["type"] == "error":
            raise RuntimeError(ev["error"])
    return final_payload
