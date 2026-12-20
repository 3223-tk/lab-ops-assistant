"""A1/A2 · 工具注册表：模型只负责"下指令"，真正连库执行的代码全在这里。

手写版 Function Calling：不用 SDK 的 tools 参数，把工具说明书拼进 system prompt，
让模型回一段 JSON，后端解析后走 run_tool()。零框架依赖、参数怎么校验自己说了算，
面试能逐行讲。两道门：白名单挡没注册的工具名，Pydantic 挡非法参数，都过不了 SQL。
"""
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

# 工具说明书：既给模型看（拼进 prompt），也给后端当白名单用
TOOL_SPECS = [
    {
        "name": "query_orders",
        "description": "按设备编号和状态查询维修工单列表",
        "parameters": {
            "device_code": "设备编号，如 EQ-001，必填",
            "status": "工单状态 open / processing / closed，可不填表示不限",
            "limit": "最多返回几条，1~20，默认 5",
        },
    },
    {
        "name": "create_order",
        "description": "为某台设备新建一张维修工单（入口状态固定 open）",
        "parameters": {
            "device_code": "设备编号，如 EQ-001，必填",
            "title": "工单标题，必填",
            "fault_desc": "故障描述，可不填",
            "priority": "优先级 1~5，默认 2",
            "reporter": "报修人，可不填",
        },
    },
]

# 谁能调哪个工具（A2 权限收口：viewer 只读，不能建单）
TOOL_ROLE = {
    "query_orders": ("viewer", "engineer", "admin"),
    "create_order": ("engineer", "admin"),
}


class QueryOrdersArgs(BaseModel):
    """参数强校验：缺字段、类型错、越界，都在这里被挡住，绝不拼进 SQL。"""
    device_code: str = Field(min_length=1, max_length=32)
    status: Literal["open", "processing", "closed"] | None = None
    limit: int = Field(default=5, ge=1, le=20)


class CreateOrderArgs(BaseModel):
    device_code: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=128)
    fault_desc: str | None = Field(default=None, max_length=255)
    priority: int = Field(default=2, ge=1, le=5)
    reporter: str | None = Field(default=None, max_length=32)


ARG_MODELS = {"query_orders": QueryOrdersArgs, "create_order": CreateOrderArgs}


def build_tool_prompt(role: str = "viewer") -> str:
    """把 TOOL_SPECS 拼成给模型的 system prompt 片段，并按角色砍掉无权工具。"""
    lines = [
        "你可以调用下面的工具查数据或建工单。需要调用时，只输出一行 JSON，不要输出其他文字：",
        '{"tool": "工具名", "arguments": {"参数名": "值"}}',
        "",
    ]
    shown = [s for s in TOOL_SPECS if role in TOOL_ROLE[s["name"]]]
    for spec in shown:
        lines.append(f"- {spec['name']}：{spec['description']}")
        for k, v in spec["parameters"].items():
            lines.append(f"    {k}: {v}")
    lines.append("")
    lines.append('不需要调用工具时，直接输出 {"tool": "none", "arguments": {}}')
    if not shown:
        lines.append("当前角色没有任何可用工具，请直接输出 none。")
    return "\n".join(lines)


def run_tool(name: str, arguments: dict, conn, role: str) -> dict:
    """统一执行入口：白名单 -> 权限 -> 强校验 -> 执行 -> 结构化结果；异常不往外抛。

    conn 是 main.py 的 get_conn() 注入的数据库连接；role 是 /agent 解析出的角色。
    任何失败都返回 {"ok": False, "error": ...}，让模型有话可说（A3 降级的基础）。
    """
    if name not in {s["name"] for s in TOOL_SPECS}:
        return {"ok": False, "error": f"未知工具: {name}"}
    if role not in TOOL_ROLE[name]:
        return {"ok": False, "error": f"权限不足：{role} 不能调用 {name}"}

    try:
        args = ARG_MODELS[name].model_validate(arguments)
    except ValidationError as e:
        return {"ok": False, "error": "参数校验失败", "detail": e.errors()[0]["msg"]}

    try:
        if name == "query_orders":
            return _query_orders(args, conn, role)
        return _create_order(args, conn, role)
    except Exception as exc:  # 断库/超时/约束冲突都在这里兜住，不崩服务
        return {"ok": False, "error": f"工具执行失败: {type(exc).__name__}: {exc}"}


def _query_orders(args: QueryOrdersArgs, conn, role: str) -> dict:
    clauses, params = ["d.device_code = %s"], [args.device_code]
    if args.status is not None:
        clauses.append("o.status = %s")
        params.append(args.status)
    where = "WHERE " + " AND ".join(clauses)
    params.append(args.limit)
    sql = (
        "SELECT o.order_id, d.device_code, o.title, o.status, o.priority, "
        "o.reporter, o.created_at FROM work_order o "
        "JOIN device d ON o.device_id = d.device_id "
        f"{where} ORDER BY o.created_at DESC LIMIT %s"
    )
    with conn.cursor() as cur:
        cur.execute(sql, params)  # 参数化，绝不字符串拼接
        rows = cur.fetchall()
    # 字段控制：viewer 看不到报修人（最小权限，A2 收口的一部分）
    if role == "viewer":
        rows = [{**r, "reporter": "***"} for r in rows]
    return {"ok": True, "tool": "query_orders", "count": len(rows), "orders": rows}


def _create_order(args: CreateOrderArgs, conn, role: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT device_id FROM device WHERE device_code = %s", (args.device_code,))
        row = cur.fetchone()
        if row is None:
            return {"ok": False, "error": "设备不存在，无法建单"}
        device_id = row["device_id"]
        cur.execute(
            "INSERT INTO work_order (device_id, title, fault_desc, priority, status, reporter) "
            "VALUES (%s, %s, %s, %s, 'open', %s)",
            (device_id, args.title, args.fault_desc, args.priority, args.reporter),
        )
        order_id = cur.lastrowid
    conn.commit()
    return {"ok": True, "tool": "create_order", "order_id": order_id,
            "status": "open", "message": "工单已创建，入口状态为 open"}
