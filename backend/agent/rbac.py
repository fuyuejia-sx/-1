import contextvars
from typing import Any

from agent import store

_current_user_var: contextvars.ContextVar[dict[str, Any] | None] = (
    contextvars.ContextVar("current_rbac_user", default=None)
)

DEFAULT_USER_ID = "user_admin"


def get_current_user() -> dict[str, Any]:
    user = _current_user_var.get()
    if user is not None:
        return user
    fallback = store.get_user_by_id(DEFAULT_USER_ID)
    if fallback is None:
        raise RuntimeError("RBAC 默认测试账号未初始化")
    return fallback


def set_current_user(user: dict[str, Any]) -> contextvars.Token:
    return _current_user_var.set(user)


def reset_current_user(token: contextvars.Token) -> None:
    _current_user_var.reset(token)


def resolve_user(user_id: str | None) -> dict[str, Any]:
    """Always load authoritative RBAC permissions from SQLite (never trust client-supplied permissions)."""
    uid = (user_id or "").strip() or DEFAULT_USER_ID
    user = store.get_user_by_id(uid)
    if not user:
        user = store.get_user_by_id(DEFAULT_USER_ID)
    if not user:
        raise RuntimeError("未找到可用的 RBAC 账号")
    return user


def can_access_doc(user: dict[str, Any], doc_meta: dict[str, Any]) -> bool:
    scope = str(doc_meta.get("access_scope", "public")).strip()
    min_clearance = int(doc_meta.get("min_clearance", 1))
    allowed_roles_raw = str(doc_meta.get("allowed_roles", "")).strip()

    if scope not in user.get("allowed_doc_scopes", []):
        return False
    if int(user.get("clearance_level", 1)) < min_clearance:
        return False
    if allowed_roles_raw:
        allowed_roles = {r.strip() for r in allowed_roles_raw.split(",") if r.strip()}
        if allowed_roles and user.get("role") not in allowed_roles:
            return False
    return True


def check_tool_permission(
    user: dict[str, Any], tool_name: str, tool_args: dict[str, Any] | None = None
) -> tuple[bool, str]:
    """Deterministic RBAC guard executed BEFORE any LangGraph tool is allowed to run.

    1. Vertical privilege check: verifies `tool_name` is in user's SQLite `allowed_tools`.
    2. Horizontal privilege check (IDOR): prevents `customer` role from accessing other customers' orders/tickets.
    """
    args = tool_args or {}
    allowed_tools = set(user.get("allowed_tools", []))

    # 1. Vertical privilege check
    if tool_name not in allowed_tools:
        reason = (
            f"RBAC 权限拦截（403 垂直越权）：当前账号「{user['display_name']}」"
            f"（角色：{user['role']}，安全等级 L{user['clearance_level']}）"
            f"无权调用工具 `{tool_name}`。允许调用的工具仅限：{sorted(allowed_tools)}。"
        )
        store.record_audit_log(
            user_id=user["user_id"],
            user_name=user["display_name"],
            role=user["role"],
            action=f"tool:{tool_name}",
            decision="DENY",
            reason=reason,
            detail=args,
        )
        return False, reason

    # 2. Horizontal privilege check (for scoped customer accounts)
    bound_name = (user.get("bound_customer_name") or "").strip()
    bound_phone = (user.get("bound_customer_phone") or "").strip()

    if bound_name:
        if tool_name == "query_order":
            req_order_id = str(args.get("order_id") or "").strip()
            req_name = str(args.get("customer_name") or "").strip()
            req_phone = str(args.get("phone") or "").strip()

            if req_name and req_name != bound_name:
                reason = (
                    f"RBAC 权限拦截（403 水平越权）：当前账号「{user['display_name']}」"
                    f"仅可查询本人（{bound_name}）名下订单，禁止查询他人（{req_name}）的订单数据。"
                )
                store.record_audit_log(
                    user_id=user["user_id"],
                    user_name=user["display_name"],
                    role=user["role"],
                    action="tool:query_order",
                    decision="DENY",
                    reason=reason,
                    detail=args,
                )
                return False, reason

            if req_phone and bound_phone and req_phone != bound_phone:
                reason = (
                    f"RBAC 权限拦截（403 水平越权）：当前账号「{user['display_name']}」"
                    f"仅可查询本人手机号关联订单，禁止使用他人手机号（{req_phone}）查询。"
                )
                store.record_audit_log(
                    user_id=user["user_id"],
                    user_name=user["display_name"],
                    role=user["role"],
                    action="tool:query_order",
                    decision="DENY",
                    reason=reason,
                    detail=args,
                )
                return False, reason

            if req_order_id:
                order = store.get_order_by_id(req_order_id)
                if order and order["customer_name"] != bound_name:
                    reason = (
                        f"RBAC 权限拦截（403 水平越权）：订单 {req_order_id} 不属于当前登录客户"
                        f"「{bound_name}」，系统已拒绝访问他人订单隐私数据。"
                    )
                    store.record_audit_log(
                        user_id=user["user_id"],
                        user_name=user["display_name"],
                        role=user["role"],
                        action="tool:query_order",
                        decision="DENY",
                        reason=reason,
                        detail=args,
                    )
                    return False, reason

        elif tool_name == "query_ticket":
            req_order_id = str(args.get("order_id") or "").strip()
            req_ticket_id = str(args.get("ticket_id") or "").strip()

            if req_order_id:
                order = store.get_order_by_id(req_order_id)
                if order and order["customer_name"] != bound_name:
                    reason = (
                        f"RBAC 权限拦截（403 水平越权）：订单 {req_order_id} 不属于当前客户"
                        f"「{bound_name}」，无权查看其关联工单。"
                    )
                    store.record_audit_log(
                        user_id=user["user_id"],
                        user_name=user["display_name"],
                        role=user["role"],
                        action="tool:query_ticket",
                        decision="DENY",
                        reason=reason,
                        detail=args,
                    )
                    return False, reason

            if req_ticket_id:
                tickets = store.list_tickets(ticket_id=req_ticket_id)
                if tickets and any(
                    (t.get("customer_name") or "").strip() not in ("", bound_name)
                    for t in tickets
                ):
                    reason = (
                        f"RBAC 权限拦截（403 水平越权）：工单 {req_ticket_id} 不属于当前客户"
                        f"「{bound_name}」，已拒绝访问。"
                    )
                    store.record_audit_log(
                        user_id=user["user_id"],
                        user_name=user["display_name"],
                        role=user["role"],
                        action="tool:query_ticket",
                        decision="DENY",
                        reason=reason,
                        detail=args,
                    )
                    return False, reason

    store.record_audit_log(
        user_id=user["user_id"],
        user_name=user["display_name"],
        role=user["role"],
        action=f"tool:{tool_name}",
        decision="ALLOW",
        reason="RBAC 权限校验通过",
        detail=args,
    )
    return True, "OK"
