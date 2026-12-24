import json
import re
import uuid
from pathlib import Path

from flask import Flask, Response, jsonify, request, stream_with_context
from flask_cors import CORS

from agent import graph, rag, rbac, store
from config import EMBEDDING_MODEL, FLASK_HOST, FLASK_PORT, KB_DIR, LLM_MODEL

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Initialize local SQLite DB (including RBAC users table) on import
store.init_db()


def _safe_md_filename(filename: str) -> str:
    name = Path(filename).name.strip()
    if not name.endswith(".md"):
        name += ".md"
    if not re.match(r"^[\w\u4e00-\u9fff\-. ]+\.md$", name):
        raise ValueError("文件名不合法，仅支持中文、字母、数字、下划线、连字符和 .md 后缀")
    return name


def _get_request_user(body: dict | None = None) -> dict:
    user_id = (
        request.headers.get("X-User-Id")
        or request.args.get("user_id")
        or (body or {}).get("user_id")
        or rbac.DEFAULT_USER_ID
    )
    return rbac.resolve_user(user_id)


# -------------------- Auth / RBAC Accounts & Audit --------------------


@app.route("/api/auth/users", methods=["GET"])
def list_auth_users():
    current_user = _get_request_user()
    return jsonify(
        {
            "users": store.list_users(),
            "current_user": current_user,
        }
    )


@app.route("/api/audit/logs", methods=["GET"])
def get_audit_logs():
    limit = min(int(request.args.get("limit", "30") or "30"), 100)
    return jsonify({"logs": store.list_audit_logs(limit=limit)})


@app.route("/api/health", methods=["GET"])
def health():
    user = _get_request_user()
    kb_stats = rag.get_index_stats()
    scoped_name = user.get("bound_customer_name", "")
    scoped_email = user.get("bound_customer_email", "") if scoped_name else ""
    return jsonify(
        {
            "status": "ok",
            "model": LLM_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "current_user": user,
            "kb": kb_stats,
            "counts": {
                "orders": len(store.list_orders(scoped_customer_name=scoped_name)),
                "tickets": len(store.list_tickets(scoped_customer_name=scoped_name)),
                "emails": len(store.list_emails(scoped_email=scoped_email)),
                "sessions": len(store.list_sessions(user_id=user["user_id"])),
            },
        }
    )


# -------------------- Sessions & Chat --------------------


@app.route("/api/sessions", methods=["GET"])
def get_sessions():
    user = _get_request_user()
    return jsonify({"sessions": store.list_sessions(user_id=user["user_id"])})


@app.route("/api/sessions", methods=["POST"])
def create_session():
    data = request.get_json(silent=True) or {}
    user = _get_request_user(data)
    session_id = data.get("session_id") or str(uuid.uuid4())
    title = data.get("title") or "新对话"
    session = store.upsert_session(
        session_id, title=title, user_id=user["user_id"]
    )
    return jsonify({"session": session}), 201


@app.route("/api/sessions/<session_id>/messages", methods=["GET"])
def get_messages(session_id: str):
    return jsonify({"messages": store.get_session_messages(session_id)})


@app.route("/api/sessions/<session_id>", methods=["DELETE"])
def remove_session(session_id: str):
    store.delete_session(session_id)
    return jsonify({"deleted": True, "session_id": session_id})


@app.route("/api/chat", methods=["POST"])
def chat_sync():
    data = request.get_json(silent=True) or {}
    user = _get_request_user(data)
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message 不能为空"}), 400
    session_id = data.get("session_id") or str(uuid.uuid4())
    try:
        result = graph.invoke_agent_chat(
            session_id, message, user_id=user["user_id"]
        )
        return jsonify({"session_id": session_id, **result})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/chat/stream", methods=["POST"])
def chat_stream():
    data = request.get_json(silent=True) or {}
    user = _get_request_user(data)
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message 不能为空"}), 400
    session_id = data.get("session_id") or str(uuid.uuid4())

    def event_stream():
        yield f"data: {json.dumps({'type': 'session', 'session_id': session_id, 'user_id': user['user_id']}, ensure_ascii=False)}\n\n"
        for event in graph.stream_agent_chat(
            session_id, message, user_id=user["user_id"]
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# -------------------- Knowledge Base (Markdown + Chroma + RBAC) --------------------


@app.route("/api/kb/docs", methods=["GET"])
def list_kb_docs():
    user = _get_request_user()
    docs = []
    for path in sorted(KB_DIR.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = rag.parse_markdown_with_metadata(raw)
        accessible = rbac.can_access_doc(user, meta)
        title = path.stem
        for line in body.splitlines():
            if line.strip().startswith("# "):
                title = line.strip()[2:].strip()
                break
        docs.append(
            {
                "filename": path.name,
                "title": title,
                "size_bytes": path.stat().st_size,
                "char_count": len(body),
                "preview": body[:240] if accessible else "🔒 当前账号权限不足，正文已屏蔽",
                "accessible": accessible,
                **meta,
            }
        )
    return jsonify({"docs": docs, "index": rag.get_index_stats()})


@app.route("/api/kb/docs/<filename>", methods=["GET"])
def read_kb_doc(filename: str):
    user = _get_request_user()
    try:
        safe = _safe_md_filename(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    path = KB_DIR / safe
    if not path.exists():
        return jsonify({"error": "文档不存在"}), 404
    raw = path.read_text(encoding="utf-8")
    meta, _ = rag.parse_markdown_with_metadata(raw)
    if not rbac.can_access_doc(user, meta):
        return (
            jsonify(
                {
                    "error": f"403 越权拦截：当前账号「{user['display_name']}」无权查看文档 {safe}（需要权限域 {meta['access_scope']} / 等级 L{meta['min_clearance']}）"
                }
            ),
            403,
        )
    return jsonify({"filename": safe, "content": raw, "meta": meta})


@app.route("/api/kb/docs", methods=["POST"])
def save_kb_doc():
    data = request.get_json(silent=True) or {}
    user = _get_request_user(data)
    if not user.get("can_manage_kb"):
        return (
            jsonify(
                {
                    "error": f"403 权限不足：当前账号「{user['display_name']}」无权修改或新增知识库文档"
                }
            ),
            403,
        )

    filename = (data.get("filename") or "").strip()
    content = data.get("content") or ""
    auto_reindex = bool(data.get("reindex", True))

    if not filename or not content.strip():
        return jsonify({"error": "filename 和 content 不能为空"}), 400
    try:
        safe = _safe_md_filename(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    target = KB_DIR / safe
    target.write_text(content, encoding="utf-8")
    index_stats = rag.rebuild_index() if auto_reindex else rag.get_index_stats()
    return jsonify({"saved": True, "filename": safe, "index": index_stats})


@app.route("/api/kb/docs/<filename>", methods=["DELETE"])
def delete_kb_doc(filename: str):
    user = _get_request_user()
    if not user.get("can_manage_kb"):
        return (
            jsonify(
                {
                    "error": f"403 权限不足：当前账号「{user['display_name']}」无权删除知识库文档"
                }
            ),
            403,
        )
    try:
        safe = _safe_md_filename(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    target = KB_DIR / safe
    if not target.exists():
        return jsonify({"error": "文档不存在"}), 404
    target.unlink()
    index_stats = rag.rebuild_index()
    return jsonify({"deleted": True, "filename": safe, "index": index_stats})


@app.route("/api/kb/reindex", methods=["POST"])
def reindex_kb():
    user = _get_request_user()
    if not user.get("can_manage_kb"):
        return (
            jsonify(
                {
                    "error": f"403 权限不足：当前账号「{user['display_name']}」无权重建 Chroma 向量索引"
                }
            ),
            403,
        )
    try:
        stats = rag.rebuild_index()
        return jsonify({"success": True, "index": stats})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# -------------------- Business Data (Orders / Tickets / Emails with RBAC Scope) --------------------


@app.route("/api/orders", methods=["GET"])
def get_orders():
    user = _get_request_user()
    scoped_name = user.get("bound_customer_name", "")
    order_id = request.args.get("order_id", "")
    customer_name = request.args.get("customer_name", "")
    phone = request.args.get("phone", "")
    return jsonify(
        {
            "orders": store.list_orders(
                order_id=order_id,
                customer_name=customer_name,
                phone=phone,
                scoped_customer_name=scoped_name,
            )
        }
    )


@app.route("/api/tickets", methods=["GET"])
def get_tickets():
    user = _get_request_user()
    scoped_name = user.get("bound_customer_name", "")
    ticket_id = request.args.get("ticket_id", "")
    order_id = request.args.get("order_id", "")
    return jsonify(
        {
            "tickets": store.list_tickets(
                ticket_id=ticket_id,
                order_id=order_id,
                scoped_customer_name=scoped_name,
            )
        }
    )


@app.route("/api/tickets/<ticket_id>", methods=["PATCH"])
def patch_ticket(ticket_id: str):
    data = request.get_json(silent=True) or {}
    user = _get_request_user(data)
    if user.get("role") != "support_admin":
        return (
            jsonify(
                {
                    "error": f"403 权限不足：当前账号「{user['display_name']}」无权变更工单状态"
                }
            ),
            403,
        )
    status = (data.get("status") or "").strip()
    if not status:
        return jsonify({"error": "status 不能为空"}), 400
    updated = store.update_ticket_status(ticket_id, status)
    if not updated:
        return jsonify({"error": "工单不存在"}), 404
    return jsonify({"ticket": updated})


@app.route("/api/emails", methods=["GET"])
def get_emails():
    user = _get_request_user()
    scoped_email = (
        user.get("bound_customer_email", "")
        if user.get("bound_customer_name")
        else ""
    )
    return jsonify({"emails": store.list_emails(scoped_email=scoped_email)})


if __name__ == "__main__":
    print("Initializing local Chroma vector index (with RBAC metadata)...")
    stats = rag.ensure_indexed()
    print(f"Chroma ready: {stats}")
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False, threaded=True)
