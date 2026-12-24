import json
import smtplib
from datetime import datetime
from email.header import Header
from email.mime.text import MIMEText
from typing import Any

from langchain_core.tools import tool

from agent import rag, rbac, store
from config import SMTP_FROM, SMTP_HOST, SMTP_PASS, SMTP_PORT, SMTP_USER


@tool
def search_knowledge_base(query: str) -> str:
    """检索企业私有知识库（Chroma 向量数据库，自动按当前登录用户 RBAC 权限元数据前置过滤）。
    适用场景：查询《员工手册》（仅内部权限）、《产品说明书》（公开文档）、《售后 SOP》（仅内部权限）。
    参数 query 应为清晰简洁的中文检索词或问句。
    """
    user = rbac.get_current_user()
    result = rag.retrieve(query, k=4, user=user)
    hits = result["hits"]
    restricted_filtered = result["restricted_hit_filtered"]

    if restricted_filtered and (not hits or hits[0]["score"] < 0.45):
        return json.dumps(
            {
                "found": False,
                "rbac_filtered": True,
                "allowed_doc_scopes": user["allowed_doc_scopes"],
                "clearance_level": user["clearance_level"],
                "message": (
                    f"RBAC 检索过滤提示：当前账号「{user['display_name']}」（安全等级 L{user['clearance_level']}，"
                    f"文档权限域：{user['allowed_doc_scopes']}）无权访问相关的企业内部机密文档"
                    "（如《员工手册》《内部售后 SOP》），未授权文档已在 Chroma 向量检索阶段被前置过滤。"
                ),
                "sources": [],
            },
            ensure_ascii=False,
        )

    if not hits:
        return json.dumps(
            {
                "found": False,
                "rbac_filtered": restricted_filtered,
                "allowed_doc_scopes": user["allowed_doc_scopes"],
                "message": "在当前账号有权访问的知识库范围内未检索到相关内容。",
                "sources": [],
            },
            ensure_ascii=False,
        )

    return json.dumps(
        {
            "found": True,
            "query": query,
            "rbac_filtered": restricted_filtered,
            "allowed_doc_scopes": user["allowed_doc_scopes"],
            "clearance_level": user["clearance_level"],
            "note": (
                "提示：存在更高密级的内部文档与该问题相关，已按当前账号 RBAC 权限在检索层过滤屏蔽。"
                if restricted_filtered
                else ""
            ),
            "sources": hits,
        },
        ensure_ascii=False,
    )


@tool
def query_order(
    order_id: str = "", customer_name: str = "", phone: str = ""
) -> str:
    """查订单 API：根据订单号、客户姓名或手机号查询订单状态、物流单号、签收时间与售后资格。
    普通客户角色仅可查询本人名下订单，内部主管可查询全量订单。
    """
    user = rbac.get_current_user()
    scoped_name = user.get("bound_customer_name", "")

    orders = store.list_orders(
        order_id=order_id,
        customer_name=customer_name,
        phone=phone,
        scoped_customer_name=scoped_name,
    )
    if not orders:
        return json.dumps(
            {
                "found": False,
                "message": (
                    f"在当前账号（{user['display_name']}）权限范围内未查询到匹配订单。"
                ),
                "orders": [],
            },
            ensure_ascii=False,
        )

    today = datetime.now().date()
    enriched: list[dict[str, Any]] = []
    for o in orders:
        item = dict(o)
        if o.get("delivered_date"):
            try:
                d_date = datetime.strptime(o["delivered_date"], "%Y-%m-%d").date()
                days = (today - d_date).days
                item["days_since_delivery"] = days
                item["eligible_7day_return"] = days <= 7
                item["eligible_15day_replace"] = days <= 15
                item["in_warranty"] = days <= o.get("warranty_years", 2) * 365
            except ValueError:
                pass
        enriched.append(item)

    return json.dumps(
        {
            "found": True,
            "count": len(enriched),
            "rbac_scope": f"仅本人({scoped_name})" if scoped_name else "全量订单",
            "orders": enriched,
        },
        ensure_ascii=False,
    )


@tool
def create_ticket(
    title: str,
    description: str,
    priority: str = "P2",
    category: str = "售后支持",
    order_id: str = "",
    customer_name: str = "",
    customer_email: str = "",
) -> str:
    """提交工单工具（仅内部客服主管角色可调用）：在售后工单系统中创建正式工单并返回工单号与 SLA 时效。
    priority 取值规范（请严格遵循售后 SOP）：
    - P0：企业生产环境宕机、批量设备离线（>=10台）、重大客诉（15分钟响应）
    - P1：15天内新品硬件故障换新、物流破损/丢件、客户要求投诉升级（1小时响应）
    - P2：7天无理由退货、单台设备保内返修、一般排查（4小时响应）
    - P3：电子发票重开/修改抬头、常规咨询与建议（24小时响应）
    """
    user = rbac.get_current_user()
    if "create_ticket" not in user.get("allowed_tools", []):
        return json.dumps(
            {
                "rbac_denied": True,
                "code": 403,
                "error": f"当前账号「{user['display_name']}」无权调用 create_ticket。",
            },
            ensure_ascii=False,
        )

    if order_id:
        order = store.get_order_by_id(order_id)
        if order:
            if not customer_name:
                customer_name = order["customer_name"]
            if not customer_email:
                customer_email = order["customer_email"]

    ticket = store.create_ticket_record(
        title=title,
        description=description,
        priority=priority,
        category=category,
        order_id=order_id,
        customer_name=customer_name,
        customer_email=customer_email,
    )
    return json.dumps(
        {"success": True, "message": "工单创建成功", "ticket": ticket},
        ensure_ascii=False,
    )


@tool
def query_ticket(ticket_id: str = "", order_id: str = "") -> str:
    """查询售后工单进度：根据工单号（如 TK-202611-0001）或订单号查询已有工单状态。"""
    user = rbac.get_current_user()
    scoped_name = user.get("bound_customer_name", "")

    tickets = store.list_tickets(
        ticket_id=ticket_id,
        order_id=order_id,
        scoped_customer_name=scoped_name,
    )
    if not tickets:
        return json.dumps(
            {
                "found": False,
                "message": "在当前账号权限范围内未查询到相关工单记录。",
                "tickets": [],
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {"found": True, "count": len(tickets), "tickets": tickets},
        ensure_ascii=False,
    )


@tool
def send_email(
    to_email: str,
    subject: str,
    body: str,
    related_order_id: str = "",
    related_ticket_id: str = "",
) -> str:
    """发邮件工具（仅内部客服主管角色可调用）：向客户或内部团队发送正式通知邮件。
    请遵循售后 SOP 规范：主题建议包含 `[星云售后]` 前缀以及订单号或工单号。
    """
    user = rbac.get_current_user()
    if "send_email" not in user.get("allowed_tools", []):
        return json.dumps(
            {
                "rbac_denied": True,
                "code": 403,
                "error": f"当前账号「{user['display_name']}」无权调用 send_email。",
            },
            ensure_ascii=False,
        )

    delivery_mode = "local_outbox"
    status = "已发送（本地发件箱）"

    if SMTP_HOST and SMTP_USER and SMTP_PASS:
        try:
            msg = MIMEText(body, "plain", "utf-8")
            msg["From"] = SMTP_FROM or SMTP_USER
            msg["To"] = to_email
            msg["Subject"] = Header(subject, "utf-8")
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10) as server:
                server.login(SMTP_USER, SMTP_PASS)
                server.sendmail(SMTP_FROM or SMTP_USER, [to_email], msg.as_string())
            delivery_mode = "smtp"
            status = "已通过 SMTP 真实发送"
        except Exception as exc:
            delivery_mode = "local_outbox_fallback"
            status = f"SMTP失败已转存本地发件箱（{exc}）"

    record = store.create_email_record(
        to_email=to_email,
        subject=subject,
        body=body,
        related_order_id=related_order_id,
        related_ticket_id=related_ticket_id,
        delivery_mode=delivery_mode,
        status=status,
    )
    return json.dumps(
        {"success": True, "message": status, "email": record},
        ensure_ascii=False,
    )


ALL_TOOLS = [
    search_knowledge_base,
    query_order,
    create_ticket,
    query_ticket,
    send_email,
]

TOOLS_BY_NAME = {t.name: t for t in ALL_TOOLS}
