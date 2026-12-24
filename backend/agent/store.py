import json
import sqlite3
from datetime import datetime
from typing import Any, Optional

from config import SQLITE_PATH


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                product_name TEXT NOT NULL,
                product_model TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                total_amount REAL NOT NULL,
                status TEXT NOT NULL,
                tracking_no TEXT DEFAULT '',
                order_date TEXT NOT NULL,
                delivered_date TEXT DEFAULT '',
                warranty_years INTEGER NOT NULL DEFAULT 2,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                order_id TEXT DEFAULT '',
                customer_name TEXT DEFAULT '',
                customer_email TEXT DEFAULT '',
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                sla TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '待处理',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS emails (
                email_id TEXT PRIMARY KEY,
                to_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                related_order_id TEXT DEFAULT '',
                related_ticket_id TEXT DEFAULT '',
                delivery_mode TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL,
                role_label TEXT NOT NULL,
                department TEXT NOT NULL,
                clearance_level INTEGER NOT NULL,
                allowed_doc_scopes_json TEXT NOT NULL,
                allowed_tools_json TEXT NOT NULL,
                bound_customer_name TEXT DEFAULT '',
                bound_customer_phone TEXT DEFAULT '',
                bound_customer_email TEXT DEFAULT '',
                can_manage_kb INTEGER NOT NULL DEFAULT 0,
                description TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS rbac_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                user_name TEXT NOT NULL,
                role TEXT NOT NULL,
                action TEXT NOT NULL,
                decision TEXT NOT NULL,
                reason TEXT NOT NULL,
                detail_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT DEFAULT 'user_admin',
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_calls_json TEXT DEFAULT '[]',
                sources_json TEXT DEFAULT '[]',
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id)
            );
            """
        )

        # Safe schema migration for existing chat_sessions table without user_id
        session_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(chat_sessions)").fetchall()
        }
        if "user_id" not in session_cols:
            conn.execute(
                "ALTER TABLE chat_sessions ADD COLUMN user_id TEXT DEFAULT 'user_admin'"
            )

        # Seed 2 RBAC test accounts if users table is empty
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            seed_users = [
                (
                    "user_customer",
                    "zhangwei",
                    "张伟（外部客户）",
                    "customer",
                    "普通客户 · L1",
                    "external",
                    1,
                    json.dumps(["public"], ensure_ascii=False),
                    json.dumps(
                        ["search_knowledge_base", "query_order", "query_ticket"],
                        ensure_ascii=False,
                    ),
                    "张伟",
                    "13800138001",
                    "zhangwei@example.com",
                    0,
                    "外部客户测试账号：仅可检索公开产品说明书（public）、查询本人订单与工单；禁止访问内部员工手册/售后SOP、禁止代建工单与发邮件，且禁止越权查他人订单。",
                ),
                (
                    "user_admin",
                    "admin_lin",
                    "林主管（内部客服主管）",
                    "support_admin",
                    "内部主管 · L3",
                    "customer_service",
                    3,
                    json.dumps(
                        ["public", "internal_hr", "internal_sop"], ensure_ascii=False
                    ),
                    json.dumps(
                        [
                            "search_knowledge_base",
                            "query_order",
                            "create_ticket",
                            "query_ticket",
                            "send_email",
                        ],
                        ensure_ascii=False,
                    ),
                    "",
                    "",
                    "lin.manager@nebulatech.cn",
                    1,
                    "内部高权限测试账号：可检索全量知识库（public / internal_hr / internal_sop）、管理 MD 文档与索引，拥有全部工具调用与全量业务数据访问权限。",
                ),
            ]
            conn.executemany(
                """
                INSERT INTO users (
                    user_id, username, display_name, role, role_label, department,
                    clearance_level, allowed_doc_scopes_json, allowed_tools_json,
                    bound_customer_name, bound_customer_phone, bound_customer_email,
                    can_manage_kb, description
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seed_users,
            )

        # Seed sample orders if table is empty
        count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        if count == 0:
            seed_orders = [
                (
                    "ORD-20261125-001",
                    "张伟",
                    "13800138001",
                    "zhangwei@example.com",
                    "SmartHub Pro 智能中控主机",
                    "SH-P200",
                    1,
                    1299.0,
                    "已签收",
                    "SF1029380011",
                    "2026-11-22",
                    "2026-11-24",
                    2,
                    "官方旗舰店下单，已开具个人电子普通发票",
                ),
                (
                    "ORD-20261118-002",
                    "李娜",
                    "13912345678",
                    "lina@techcorp.cn",
                    "CloudEdge X1 企业级边缘AI网关",
                    "CE-X100",
                    2,
                    9998.0,
                    "已签收",
                    "SF1029380022",
                    "2026-11-14",
                    "2026-11-16",
                    3,
                    "企业VIP客户（华东智造工厂），含首年企业云平台授权",
                ),
                (
                    "ORD-20261126-003",
                    "王强",
                    "13788889999",
                    "wangqiang@example.com",
                    "SmartHub Pro + EnviroSense Mini 三只装套装",
                    "SH-P200 / ES-M10",
                    1,
                    1558.0,
                    "运输中",
                    "SF1029384756",
                    "2026-11-26",
                    "",
                    2,
                    "已从上海嘉定仓发出，预计 2026-11-28 送达",
                ),
                (
                    "ORD-20250610-004",
                    "赵敏",
                    "13666667777",
                    "zhaomin@example.com",
                    "SmartHub Pro 智能中控主机",
                    "SH-P200",
                    1,
                    1299.0,
                    "已签收",
                    "SF9988776655",
                    "2025-06-10",
                    "2025-06-12",
                    2,
                    "已过15天换新期，仍在2年整机质保期内",
                ),
                (
                    "ORD-20261120-005",
                    "陈晨",
                    "13511112222",
                    "chenchen@studio.io",
                    "EnviroSense Mini 智能温湿度传感器（3只装）",
                    "ES-M10",
                    1,
                    259.0,
                    "已取消",
                    "",
                    "2026-11-20",
                    "",
                    1,
                    "客户发货前主动取消，已原路全额退款",
                ),
            ]
            conn.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_name, customer_phone, customer_email,
                    product_name, product_model, quantity, total_amount,
                    status, tracking_no, order_date, delivered_date,
                    warranty_years, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seed_orders,
            )


def _format_user_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "role_label": row["role_label"],
        "department": row["department"],
        "clearance_level": int(row["clearance_level"]),
        "allowed_doc_scopes": json.loads(row["allowed_doc_scopes_json"] or "[]"),
        "allowed_tools": json.loads(row["allowed_tools_json"] or "[]"),
        "bound_customer_name": row["bound_customer_name"] or "",
        "bound_customer_phone": row["bound_customer_phone"] or "",
        "bound_customer_email": row["bound_customer_email"] or "",
        "can_manage_kb": bool(row["can_manage_kb"]),
        "description": row["description"] or "",
    }


def list_users() -> list[dict[str, Any]]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY clearance_level ASC, user_id ASC"
        ).fetchall()
    return [_format_user_row(r) for r in rows]


def get_user_by_id(user_id: str) -> Optional[dict[str, Any]]:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id.strip(),)
        ).fetchone()
    return _format_user_row(row) if row else None


def record_audit_log(
    user_id: str,
    user_name: str,
    role: str,
    action: str,
    decision: str,
    reason: str,
    detail: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO rbac_audit_logs (
                user_id, user_name, role, action, decision, reason, detail_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                user_name,
                role,
                action,
                decision,
                reason,
                json.dumps(detail or {}, ensure_ascii=False),
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM rbac_audit_logs WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "user_name": row["user_name"],
        "role": row["role"],
        "action": row["action"],
        "decision": row["decision"],
        "reason": row["reason"],
        "detail": json.loads(row["detail_json"] or "{}"),
        "created_at": row["created_at"],
    }


def list_audit_logs(limit: int = 30) -> list[dict[str, Any]]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM rbac_audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [
        {
            "id": r["id"],
            "user_id": r["user_id"],
            "user_name": r["user_name"],
            "role": r["role"],
            "action": r["action"],
            "decision": r["decision"],
            "reason": r["reason"],
            "detail": json.loads(r["detail_json"] or "{}"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def list_orders(
    order_id: str = "",
    customer_name: str = "",
    phone: str = "",
    scoped_customer_name: str = "",
) -> list[dict[str, Any]]:
    query = "SELECT * FROM orders WHERE 1=1"
    params: list[Any] = []
    if scoped_customer_name.strip():
        query += " AND customer_name = ?"
        params.append(scoped_customer_name.strip())
    if order_id.strip():
        query += " AND UPPER(order_id) LIKE UPPER(?)"
        params.append(f"%{order_id.strip()}%")
    if customer_name.strip():
        query += " AND customer_name LIKE ?"
        params.append(f"%{customer_name.strip()}%")
    if phone.strip():
        query += " AND customer_phone LIKE ?"
        params.append(f"%{phone.strip()}%")
    query += " ORDER BY order_date DESC"
    with _get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def get_order_by_id(order_id: str) -> Optional[dict[str, Any]]:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)",
            (order_id.strip(),),
        ).fetchone()
    return dict(row) if row else None


SLA_MAP = {
    "P0": "15分钟内首次响应 / 4小时内解决",
    "P1": "1小时内首次响应 / 24小时内解决",
    "P2": "4小时内首次响应 / 48小时内解决",
    "P3": "24小时内首次响应 / 72小时内解决",
}


def create_ticket_record(
    title: str,
    description: str,
    priority: str = "P2",
    category: str = "售后支持",
    order_id: str = "",
    customer_name: str = "",
    customer_email: str = "",
) -> dict[str, Any]:
    prio = priority.strip().upper()
    if prio not in SLA_MAP:
        prio = "P2"
    sla = SLA_MAP[prio]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with _get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        ticket_id = f"TK-{datetime.now().strftime('%Y%m')}-{cnt + 1:04d}"
        conn.execute(
            """
            INSERT INTO tickets (
                ticket_id, order_id, customer_name, customer_email,
                category, priority, sla, title, description, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticket_id,
                order_id.strip(),
                customer_name.strip(),
                customer_email.strip(),
                category.strip() or "售后支持",
                prio,
                sla,
                title.strip(),
                description.strip(),
                "已受理待处理",
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
    return dict(row)


def list_tickets(
    ticket_id: str = "", order_id: str = "", scoped_customer_name: str = ""
) -> list[dict[str, Any]]:
    query = "SELECT * FROM tickets WHERE 1=1"
    params: list[Any] = []
    if scoped_customer_name.strip():
        query += " AND customer_name = ?"
        params.append(scoped_customer_name.strip())
    if ticket_id.strip():
        query += " AND UPPER(ticket_id) LIKE UPPER(?)"
        params.append(f"%{ticket_id.strip()}%")
    if order_id.strip():
        query += " AND UPPER(order_id) LIKE UPPER(?)"
        params.append(f"%{order_id.strip()}%")
    query += " ORDER BY created_at DESC"
    with _get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def update_ticket_status(ticket_id: str, status: str) -> Optional[dict[str, Any]]:
    with _get_conn() as conn:
        conn.execute(
            "UPDATE tickets SET status = ? WHERE ticket_id = ?",
            (status, ticket_id),
        )
        row = conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
    return dict(row) if row else None


def create_email_record(
    to_email: str,
    subject: str,
    body: str,
    related_order_id: str = "",
    related_ticket_id: str = "",
    delivery_mode: str = "local_outbox",
    status: str = "已发送（本地发件箱）",
) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        email_id = f"EM-{datetime.now().strftime('%Y%m')}-{cnt + 1:04d}"
        conn.execute(
            """
            INSERT INTO emails (
                email_id, to_email, subject, body,
                related_order_id, related_ticket_id,
                delivery_mode, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email_id,
                to_email.strip(),
                subject.strip(),
                body.strip(),
                related_order_id.strip(),
                related_ticket_id.strip(),
                delivery_mode,
                status,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM emails WHERE email_id = ?", (email_id,)
        ).fetchone()
    return dict(row)


def list_emails(scoped_email: str = "") -> list[dict[str, Any]]:
    with _get_conn() as conn:
        if scoped_email.strip():
            rows = conn.execute(
                "SELECT * FROM emails WHERE LOWER(to_email) = LOWER(?) ORDER BY created_at DESC",
                (scoped_email.strip(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM emails ORDER BY created_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def upsert_session(
    session_id: str, title: Optional[str] = None, user_id: str = "user_admin"
) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if existing:
            if title:
                conn.execute(
                    "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE session_id = ?",
                    (title[:40], now, session_id),
                )
            else:
                conn.execute(
                    "UPDATE chat_sessions SET updated_at = ? WHERE session_id = ?",
                    (now, session_id),
                )
        else:
            conn.execute(
                "INSERT INTO chat_sessions (session_id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, user_id, (title or "新对话")[:40], now, now),
            )
        row = conn.execute(
            "SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
    return dict(row)


def list_sessions(user_id: Optional[str] = None) -> list[dict[str, Any]]:
    with _get_conn() as conn:
        if user_id:
            rows = conn.execute(
                "SELECT * FROM chat_sessions WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM chat_sessions ORDER BY updated_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def delete_session(session_id: str) -> None:
    with _get_conn() as conn:
        conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM chat_sessions WHERE session_id = ?", (session_id,))


def add_chat_message(
    session_id: str,
    role: str,
    content: str,
    tool_calls: Optional[list[dict[str, Any]]] = None,
    sources: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO chat_messages (
                session_id, role, content, tool_calls_json, sources_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                role,
                content,
                json.dumps(tool_calls or [], ensure_ascii=False),
                json.dumps(sources or [], ensure_ascii=False),
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM chat_messages WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return _format_message_row(row)


def get_session_messages(session_id: str) -> list[dict[str, Any]]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    return [_format_message_row(r) for r in rows]


def _format_message_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "role": row["role"],
        "content": row["content"],
        "tool_calls": json.loads(row["tool_calls_json"] or "[]"),
        "sources": json.loads(row["sources_json"] or "[]"),
        "created_at": row["created_at"],
    }
