import json
import logging
import os
import secrets
import time
import uuid
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import JSONResponse, StreamingResponse
from pymysql.cursors import DictCursor

from . import agent, hybrid, llm_client, rag, schemas
from .query_rewrite import rewrite
from backend.seed_users import verify_password

# 从项目根目录读 .env，密码不进代码、不进仓库
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

app = FastAPI(title="实验室设备与工单系统", version="0.1.0")

# 结构化日志单独一个 logger：只打纯 JSON 一行，方便按 trace_id 检索
logger = logging.getLogger("ask")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)


def get_conn():
    conn = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DB", "lab_ops"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
    )
    try:
        yield conn
    finally:
        conn.close()


# 统一异常：数据库约束冲突转成 409，不把原始报错抛给前端
@app.exception_handler(pymysql.err.IntegrityError)
async def integrity_error_handler(request, exc):
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": "数据冲突：编码重复或关联的设备/工单不存在"},
    )


@app.get("/health")
def health(conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.execute("SELECT VERSION() AS version")
        return {"db": cur.fetchone()["version"], "status": "ok"}


@app.get("/devices", response_model=list[schemas.DeviceOut])
def list_devices(conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM device ORDER BY device_id")
        return [schemas.DeviceOut.model_validate(r) for r in cur.fetchall()]


@app.post("/devices", response_model=schemas.DeviceOut, status_code=201)
def create_device(payload: schemas.DeviceCreate, conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO device (device_code, name, model, location, status, installed_at) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (payload.device_code, payload.name, payload.model, payload.location,
             payload.status, payload.installed_at),
        )
        device_id = cur.lastrowid
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM device WHERE device_id = %s", (device_id,))
        return schemas.DeviceOut.model_validate(cur.fetchone())


@app.get("/devices/{device_id}", response_model=schemas.DeviceOut)
def get_device(device_id: int, conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM device WHERE device_id = %s", (device_id,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    return schemas.DeviceOut.model_validate(row)


@app.get("/orders", response_model=list[schemas.OrderOut])
def list_orders(
    device_id: int | None = Query(default=None, gt=0),
    order_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    conn=Depends(get_conn),
):
    # 动态拼条件而不是 (%s IS NULL OR ...)：后者会让优化器放弃索引
    clauses, params = [], []
    if device_id is not None:
        clauses.append("device_id = %s")
        params.append(device_id)
    if order_status is not None:
        clauses.append("status = %s")
        params.append(order_status)
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(limit)
    sql = (
        "SELECT order_id, device_id, title, fault_desc, priority, status, reporter, "
        f"created_at, closed_at FROM work_order {where} ORDER BY created_at DESC LIMIT %s"
    )
    with conn.cursor() as cur:
        cur.execute(sql, params)  # 参数化查询，防 SQL 注入
        return [schemas.OrderOut.model_validate(r) for r in cur.fetchall()]


@app.post("/orders", response_model=schemas.OrderOut, status_code=201)
def create_order(payload: schemas.OrderCreate, conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO work_order (device_id, title, fault_desc, priority, status, reporter) "
            "VALUES (%s, %s, %s, %s, 'open', %s)",
            (payload.device_id, payload.title, payload.fault_desc,
             payload.priority, payload.reporter),
        )
        order_id = cur.lastrowid
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM work_order WHERE order_id = %s", (order_id,))
        return schemas.OrderOut.model_validate(cur.fetchone())


@app.patch("/orders/{order_id}/status", response_model=schemas.OrderOut)
def update_order_status(order_id: int, payload: schemas.OrderStatusUpdate, conn=Depends(get_conn)):
    # 状态流转用事务：更新工单 + 关闭时间，要么都成功要么回滚
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM work_order WHERE order_id = %s", (order_id,))
            if cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="工单不存在")
            closed_at = "CURRENT_TIMESTAMP" if payload.status == "closed" else "NULL"
            cur.execute(
                f"UPDATE work_order SET status = %s, closed_at = {closed_at} WHERE order_id = %s",
                (payload.status, order_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM work_order WHERE order_id = %s", (order_id,))
        return schemas.OrderOut.model_validate(cur.fetchone())


def _role_from_header(authorization: str | None) -> str:
    """从 Authorization: Bearer <token> 解析角色；无效/缺失一律 viewer（最小权限）。"""
    if authorization and authorization.startswith("Bearer "):
        session = SESSIONS.get(authorization.split(" ", 1)[1])
        if session:
            return session["role"]
    return "viewer"


# 登录成功后发的令牌存在这里：token -> {username, role}
# 教学版用内存字典，服务重启就没了；生产换成 JWT 或 Redis
SESSIONS: dict[str, dict] = {}


@app.post("/login", response_model=schemas.LoginResponse)
def login(payload: schemas.LoginRequest, conn=Depends(get_conn)):
    """校验用户名密码，成功发一个 token。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT username, password_hash, role FROM users WHERE username = %s",
            (payload.username,),
        )
        row = cur.fetchone()

    # TODO ①：用户不存在，或密码不对 → 401，detail 写「用户名或密码错误」
    # 提示：row 是 None 表示没这个用户；verify_password(payload.password, row["password_hash"]) 验密码
    # 两个条件合并成一个 if，别分开写（防止暴露「用户存在但密码错」）
    if row is None or not verify_password(payload.password,row["password_hash"]):
        raise HTTPException(status_code=401,detail="用户名或密码错误")

    # TODO ②：生成一个随机 token（用 secrets.token_hex(16)），存进 SESSIONS
    # SESSIONS[token] = {"username": ..., "role": ...}
    token=secrets.token_hex(16)
    SESSIONS[token]={"username":row["username"],"role":row["role"]}

    # TODO ③：返回 {"token": token, "username": ..., "role": ...}
    return {"token":token,"username":row["username"],"role":row["role"]}


@app.post("/ask")
def ask_doc(
    payload: schemas.AskRequest,
    version: str = Query(default="v2", description="v1=bigram baseline, v2=重排+术语映射"),
    authorization: str | None = Header(default=None),
):
    """文档问答：检索 Top-K -> 拼带出处上下文 -> 统一 LLM 客户端生成。

    保留 ?version=v1 是为了让前后对比能在界面上现场演示，也方便回归测试：
    评测脚本用同一套 retrieve 函数，接口只是把选择权暴露出来。
    """
    b=uuid.uuid4().hex[:8]
    trace_id = b      # 填空①：用 uuid 生成一个 8 位短单号

    if version not in ("v1", "v2", "v3"):
        raise HTTPException(status_code=422, detail="version 只能是 v1 / v2 / v3")

    # TODO ④：从 authorization 头里解析出 token，查 SESSIONS 得到角色
    # 没带 token / token 不在 SESSIONS 里 → 当作 viewer（最小权限）
    # 提示：authorization 形如 "Bearer b63b70cf..."；"Bearer " 后面那截才是 token
    # role = ...
    role = "viewer"
    if authorization and authorization.startswith("Bearer "):
        token=authorization.split(" ",1)[1]
        session=SESSIONS.get(token)
        if session:
            role=session["role"]

    if version == "v3":
        retrieve = hybrid.hybrid_retrieve   # 混合检索：字面 + 向量 RRF 融合
    else:
        retrieve = rag.retrieve_v2 if version == "v2" else rag.retrieve
    allowed = rag.visible_docs(role)   # 该角色能看的文档集合

    # ===== D3-① 检索段：开始计时 =====
    # 放一个开始时间点，变量名自己定，D3-② 要用
    s_time1=time.perf_counter()
    # TODO ⑤：调用 retrieve 时把 allowed 传进去（检索阶段就过滤）
    hits = retrieve(payload.question, k=3, allowed=allowed)
    e_time1=time.perf_counter()

    # ===== D3-② 检索段：结束计时 =====
    retrieve_ms = round((e_time1-s_time1)*1000,1)
    # 顺手在这里放生成段的开始时间点，D3-③ 要用
    s_time2=time.perf_counter()
    answer = llm_client.chat(rag.build_system(hits), payload.question)
    e_time2=time.perf_counter()

    # ===== D3-③ 生成段：结束计时 =====
    generate_ms = round((e_time2-s_time2)*1000,1)

    # ===== D3-④ 组装一行结构化日志并打出来 =====
    record = {
        "trace_id": trace_id,
        "version": version,
        "retrieve_ms": retrieve_ms,
        "generate_ms": generate_ms,
    }
    # 补上 model / tokens / error_code，再输出一行
    record.update(llm_client.LAST_META)
    logger.info(json.dumps(record,ensure_ascii=False))

    return {
        "version": version,
        "role": role,
        "rewritten_query": rewrite(payload.question) if version == "v2" else None,
        "answer": answer,
        "sources": [
            {"doc": h["doc"], "chunk": h["chunk"], "title": h["title"],
             "source": h.get("source"), "score": h["score"]}
            for h in hits
        ],
        "trace_id": b,    # 填空②：把上面那个变量放进来

    }


@app.post("/agent")
def agent_chat(
    payload: schemas.AgentRequest,
    authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
):
    """Agent 模式：一轮多步工具调用（查/建工单）+ 失败降级 + 状态持久化。"""
    role = _role_from_header(authorization)
    trace_id = uuid.uuid4().hex[:8]
    result = agent.run_agent(
        payload.question, conn, role,
        session_id=payload.session_id, trace_id=trace_id,
    )
    logger.info(json.dumps({"trace_id": trace_id, "endpoint": "/agent",
                            "role": role, "degraded": result["degraded"],
                            "steps": len(result["steps"])}, ensure_ascii=False))
    return result


@app.post("/agent/stream")
def agent_stream(
    payload: schemas.AgentRequest,
    authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
):
    """SSE 版 /agent：工具步骤 + 逐字答案 + 收尾来源，供前端头像聊天窗逐块渲染。"""
    role = _role_from_header(authorization)
    trace_id = uuid.uuid4().hex[:8]
    return StreamingResponse(
        agent.run_agent_stream(payload.question, conn, role,
                               session_id=payload.session_id, trace_id=trace_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/agent/session")
def agent_session(session_id: str, authorization: str | None = Header(default=None)):
    """读回某轮对话状态，验证进程重启后上下文不丢。"""
    role = _role_from_header(authorization)
    state = agent.get_session(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if state.get("role") != role:
        raise HTTPException(status_code=403, detail="无权查看其他角色的会话")
    return state
