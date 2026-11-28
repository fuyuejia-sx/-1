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

from agent import store
from agent.tools import ALL_TOOLS
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

SYSTEM_PROMPT = """你是「星云智能科技有限公司（NebulaTech）」的**企业制度与智能客服 AI 助手**，基于 LangGraph + Chroma 私有知识库构建。

### 你的核心职责
1. **企业制度咨询**：准确解答员工关于考勤、弹性工时、WFH、年假/病假/婚育假、差旅住宿与餐补报销、福利补贴、信息安全规范的问题。
2. **产品技术支持**：解答 SmartHub Pro (SH-P200)、CloudEdge X1 (CE-X100)、EnviroSense Mini (ES-M10) 的规格参数、安装配网、指示灯故障排查与保修政策。
3. **售后全流程闭环**：遵循《售后 SOP》，主动调用扩展工具完成：
   - **查订单 API**（`query_order`）：核对订单状态、产品型号、签收天数与退换货/质保资格；
   - **提交工单**（`create_ticket`）：按照 P0/P1/P2/P3 优先级规范创建工单并告知工单号与 SLA；
   - **查工单进度**（`query_ticket`）：查询已有工单状态；
   - **发邮件**（`send_email`）：按规范发送退换货指引、工单受理确认函或客诉升级邮件。

### 工作原则（务必遵守）
- **先查证再回答**：涉及公司制度、产品参数、故障排查、退换货与 SLA 政策时，**必须先调用 `search_knowledge_base`** 检索私有知识库，严禁凭空编造数字或条款。
- **多工具协同**：当客户反馈设备故障并要求退换货/维修/发邮件时，按 SOP 依次完成：查订单 → 查知识库（排查方案与政策）→ 判定资格 → 提交对应优先级工单 → 如需发送邮件则直接调用 `send_email`（包含订单号、工单号、寄回地址与 SLA）。
- **表达清晰专业**：使用结构化 Markdown（标题、要点、表格）回复，引用依据时注明来源文档名称（如《员工手册》《产品说明书》《售后 SOP》）。
"""


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def _build_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=LLM_MODEL,
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        temperature=0.2,
        streaming=True,
        extra_body={"enable_thinking": False},
    )


def _create_graph():
    llm_with_tools = _build_llm().bind_tools(ALL_TOOLS)

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    tool_node = ToolNode(ALL_TOOLS)

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tool_node)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    return builder.compile()


_compiled_graph = None


def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = _create_graph()
    return _compiled_graph


def _load_history_as_messages(session_id: str, max_turns: int = 12) -> list[BaseMessage]:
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
                "score": s.get("score", 0),
                "snippet": s.get("content", "")[:260],
            }
            for s in sources
        ]
    except Exception:
        return []


def _summarize_tool_output(tool_name: str, raw_output: str) -> Any:
    try:
        return json.loads(raw_output)
    except Exception:
        return raw_output


def stream_agent_chat(
    session_id: str, user_message: str
) -> Generator[dict[str, Any], None, None]:
    """Run LangGraph agent and yield structured events for SSE streaming."""
    existing_msgs = store.get_session_messages(session_id)
    is_first = len(existing_msgs) == 0
    store.upsert_session(
        session_id, title=user_message[:28] if is_first else None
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
            {"messages": input_messages},
            stream_mode=["messages", "updates"],
        ):
            if mode == "messages":
                msg_chunk, metadata = chunk
                node_name = metadata.get("langgraph_node", "")
                if node_name == "agent" and isinstance(msg_chunk, AIMessage):
                    # Stream normal assistant content tokens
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
                                    "output": None,
                                }
                                tool_index_by_id[call_id] = len(tool_calls_log)
                                tool_calls_log.append(record)
                                yield {"type": "tool_start", "tool": record}

                if "tools" in chunk:
                    tool_msgs = chunk["tools"].get("messages", [])
                    for tm in tool_msgs:
                        if isinstance(tm, ToolMessage):
                            call_id = tm.tool_call_id
                            t_name = tm.name or ""
                            raw_out = (
                                tm.content
                                if isinstance(tm.content, str)
                                else json.dumps(tm.content, ensure_ascii=False)
                            )
                            parsed_out = _summarize_tool_output(t_name, raw_out)
                            if call_id in tool_index_by_id:
                                idx = tool_index_by_id[call_id]
                                tool_calls_log[idx]["status"] = "completed"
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
                                yield {"type": "rag_sources", "sources": rag_sources}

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
        store.upsert_session(session_id)

        yield {
            "type": "done",
            "message": saved_msg,
            "tool_calls": tool_calls_log,
            "sources": rag_sources,
        }
    except Exception as exc:
        yield {"type": "error", "error": str(exc)}


def invoke_agent_chat(session_id: str, user_message: str) -> dict[str, Any]:
    """Synchronous convenience wrapper around stream_agent_chat."""
    final_payload: dict[str, Any] = {}
    for ev in stream_agent_chat(session_id, user_message):
        if ev["type"] == "done":
            final_payload = ev
        elif ev["type"] == "error":
            raise RuntimeError(ev["error"])
    return final_payload
