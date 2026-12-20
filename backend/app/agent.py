"""A2/A3 · Agent 编排：模型下指令 → 后端执行工具 → 结果回灌 → 生成答案。

一轮多步：最多 MAX_STEPS 轮，每轮让模型选一个工具，执行后把结果塞回下一轮；
模型说 none 或到上限就收尾生成答案。任何一步失败都走明确降级话术，不崩服务。
状态落 data/agent_sessions.json，进程重启后同一 session_id 能读回上下文。
"""
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import llm_client, rag, tools

STATE_FILE = Path(__file__).resolve().parents[2] / "data" / "agent_sessions.json"
MAX_STEPS = 3

# 降级话术：让失败可见、可追溯，而不是抛 500 或空着
DEGRADE_LLM = "抱歉，模型服务暂时不可用（{reason}），本次查询已记录，凭 trace_id 可追溯。"
DEGRADE_TOOL = "工具「{name}」没跑通：{error}。我已记下这一步，你可以换个说法或稍后重试。"


def _load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    # default=str：工具结果里有 datetime（created_at），不转字符串 json 会抛 TypeError
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)  # 原子替换，避免半截文件


def parse_tool_call(text: str) -> dict:
    """从模型输出里抠出工具调用；抠不到就当 none（降级，不抛异常）。

    真实模型不总按格式来，兼容三种：
      ① 标准 {"tool": "...", "arguments": {...}}
      ② 工具名单独一行 + 裸参数 {"device_code": ...}   ← glm-flash 实际就这么回
      ③ 带 ```json 围栏 / 前后废话（正则抠第一个 {...}）
    """
    NONE = {"tool": "none", "arguments": {}}
    if not text:
        return NONE
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return NONE
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return NONE
    if not isinstance(obj, dict):
        return NONE
    # ① 标准包装
    if "tool" in obj:
        args = obj.get("arguments", {})
        return {"tool": str(obj["tool"]), "arguments": args if isinstance(args, dict) else {}}
    # ② 工具名在 JSON 之外：从 JSON 前面的文字里找注册过的工具名
    prefix = text[:m.start()]
    for name in tools.TOOL_ROLE:
        if re.search(rf"\b{re.escape(name)}\b", prefix):
            return {"tool": name, "arguments": obj}
    return NONE


def _llm_failed(text: str) -> bool:
    """llm_client 失败时返回固定话术或写了 error_code，这里统一识别。"""
    return bool(llm_client.LAST_META.get("error_code")) or text.startswith(
        ("HTTP ", "两个模型都暂时限流")
    )


def run_agent(question: str, conn, role: str, session_id: str | None = None,
              trace_id: str | None = None) -> dict:
    session_id = session_id or uuid.uuid4().hex[:8]
    trace_id = trace_id or uuid.uuid4().hex[:8]
    state = _load_state()
    record = state.get(session_id) or {
        "session_id": session_id, "question": question, "role": role,
        "steps": [], "created_at": datetime.now(timezone.utc).isoformat(),
    }
    record["trace_id"] = trace_id
    record["updated_at"] = datetime.now(timezone.utc).isoformat()

    # 文档检索（按角色过滤），作为答案的背景资料
    allowed = rag.visible_docs(role)
    hits = rag.retrieve_v2(question, k=3, allowed=allowed)
    doc_context = rag.build_system(hits)

    tool_system = tools.build_tool_prompt(role)
    results = []
    degraded = False
    for step in range(1, MAX_STEPS + 1):
        history = json.dumps(results, ensure_ascii=False, default=str)
        plan_user = f"问题：{question}\n已完成的工具步骤：{history}\n只输出一行工具调用 JSON。"
        plan = llm_client.chat(tool_system, plan_user)
        if _llm_failed(plan):
            degraded = True
            results.append({"step": step, "tool": "none", "error": "规划阶段模型不可用",
                            "message": DEGRADE_LLM.format(reason=llm_client.LAST_META.get("error_code") or "限流")})
            _save_state({**state, session_id: record})
            break

        call = parse_tool_call(plan)
        if call["tool"] == "none":
            break

        result = tools.run_tool(call["tool"], call["arguments"], conn, role)
        step_rec = {"step": step, "tool": call["tool"], "arguments": call["arguments"],
                    "result": result, "at": datetime.now(timezone.utc).isoformat()}
        if not result.get("ok"):
            degraded = True
            step_rec["message"] = DEGRADE_TOOL.format(name=call["tool"], error=result.get("error"))
        results.append(step_rec)
        record["steps"] = results
        _save_state({**state, session_id: record})  # 每步落盘，重启不丢

    # 收尾：把文档背景 + 工具结果交给模型生成自然语言答案
    answer_system = (
        "你是车间设备助手。只根据下面的资料和工具结果回答，资料没有就说「资料中没有」，不要编造。"
        "回答简洁，先给结论再给依据。\n\n" + doc_context
    )
    answer_user = f"问题：{question}\n工具执行记录：{json.dumps(results, ensure_ascii=False, default=str)}"
    answer = llm_client.chat(answer_system, answer_user)
    if _llm_failed(answer):
        degraded = True
        answer = DEGRADE_LLM.format(reason=llm_client.LAST_META.get("error_code") or "限流")

    record["steps"] = results
    record["answer"] = answer
    record["degraded"] = degraded
    _save_state({**state, session_id: record})

    return {
        "trace_id": trace_id,
        "session_id": session_id,
        "role": role,
        "answer": answer,
        "degraded": degraded,
        "steps": results,
        "sources": [{"doc": h["doc"], "chunk": h["chunk"], "title": h["title"], "score": h["score"]}
                    for h in hits],
    }


def get_session(session_id: str) -> dict | None:
    """供 /agent/session 读取：验证重启后上下文还在。"""
    return _load_state().get(session_id)


def run_agent_stream(question: str, conn, role: str, session_id: str | None = None,
                     trace_id: str | None = None):
    """SSE 生成器：工具步骤一条事件、答案逐字一条事件、收尾一条 done。

    前端据此先画「调用了 query_orders ✓」步骤条，再把答案逐字吐出。
    每一步落盘、降级口径与 run_agent 完全一致，只是把结果改成流式推。
    """
    def evt(name: str, data: dict) -> str:
        return "event: " + name + "\ndata: " + json.dumps(data, ensure_ascii=False, default=str) + "\n\n"

    session_id = session_id or uuid.uuid4().hex[:8]
    trace_id = trace_id or uuid.uuid4().hex[:8]
    state = _load_state()
    record = state.get(session_id) or {
        "session_id": session_id, "question": question, "role": role,
        "steps": [], "created_at": datetime.now(timezone.utc).isoformat(),
    }
    record["trace_id"] = trace_id
    record["updated_at"] = datetime.now(timezone.utc).isoformat()

    yield evt("start", {"trace_id": trace_id, "session_id": session_id, "role": role})

    allowed = rag.visible_docs(role)
    hits = rag.retrieve_v2(question, k=3, allowed=allowed)
    doc_context = rag.build_system(hits)

    tool_system = tools.build_tool_prompt(role)
    results = []
    degraded = False
    for step in range(1, MAX_STEPS + 1):
        history = json.dumps(results, ensure_ascii=False, default=str)
        plan_user = f"问题：{question}\n已完成的工具步骤：{history}\n只输出一行工具调用 JSON。"
        plan = llm_client.chat(tool_system, plan_user)
        if _llm_failed(plan):
            degraded = True
            msg = DEGRADE_LLM.format(reason=llm_client.LAST_META.get("error_code") or "限流")
            results.append({"step": step, "tool": "none", "error": "规划阶段模型不可用", "message": msg})
            yield evt("step", {"step": step, "tool": "none", "ok": False, "message": msg})
            break

        call = parse_tool_call(plan)
        if call["tool"] == "none":
            break

        result = tools.run_tool(call["tool"], call["arguments"], conn, role)
        step_rec = {"step": step, "tool": call["tool"], "arguments": call["arguments"],
                    "result": result, "at": datetime.now(timezone.utc).isoformat()}
        if not result.get("ok"):
            degraded = True
            step_rec["message"] = DEGRADE_TOOL.format(name=call["tool"], error=result.get("error"))
        results.append(step_rec)
        record["steps"] = results
        _save_state({**state, session_id: record})
        yield evt("step", {"step": step, "tool": call["tool"], "ok": result.get("ok"),
                           "message": step_rec.get("message")})

    answer_system = (
        "你是车间设备助手。只根据下面的资料和工具结果回答，资料没有就说「资料中没有」，不要编造。"
        "回答简洁，先给结论再给依据。\n\n" + doc_context
    )
    answer_user = f"问题：{question}\n工具执行记录：{json.dumps(results, ensure_ascii=False, default=str)}"
    full = []
    for piece in llm_client.chat_stream(answer_system, answer_user):
        full.append(piece)
        yield evt("token", {"text": piece})

    answer = "".join(full)
    if _llm_failed(answer):
        degraded = True
        answer = DEGRADE_LLM.format(reason=llm_client.LAST_META.get("error_code") or "限流")
        yield evt("token", {"text": answer})

    record["steps"] = results
    record["answer"] = answer
    record["degraded"] = degraded
    _save_state({**state, session_id: record})
    yield evt("done", {
        "trace_id": trace_id, "session_id": session_id, "role": role,
        "degraded": degraded,
        "sources": [{"doc": h["doc"], "chunk": h["chunk"], "title": h["title"], "score": h["score"]}
                    for h in hits],
    })
