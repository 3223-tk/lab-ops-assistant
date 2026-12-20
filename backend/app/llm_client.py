"""统一 LLM 客户端：全项目只有这一处发请求，集中处理限流与降级。"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
MODELS = ["glm-4-flash-250414", "glm-4.7-flash"]
KEY = os.getenv("ZHIPU_API_KEY")
_last_call = 0.0

# 最近一次调用的元信息，供 /ask 写结构化日志（不进响应体）
LAST_META = {"model": None, "tokens": None, "error_code": None}


def chat(system: str, user: str) -> str:
    global _last_call
    gap = time.time() - _last_call
    if gap < 2.0:
        time.sleep(2.0 - gap)
    _last_call = time.time()
    LAST_META.update({"model": None, "tokens": None, "error_code": None})

    body = {
        "model": MODELS[0],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    for model in MODELS:
        body["model"] = model
        for attempt in range(2):
            req = urllib.request.Request(
                URL,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY},
            )
            try:
                res = json.load(urllib.request.urlopen(req, timeout=30))
                # 记录这次调用的模型与 Token 用量（usage 是智谱响应里的标准字段）
                LAST_META.update({
                    "model": body["model"],
                    "tokens": res.get("usage", {}).get("total_tokens"),
                    "error_code": None,
                })
                return res["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", errors="replace")
                if e.code not in (429, 500, 502, 503):
                    LAST_META["error_code"] = str(e.code)
                    return "HTTP " + str(e.code) + " " + raw
                try:
                    code = json.loads(raw)["error"]["code"]
                except Exception:
                    code = ""
                LAST_META["error_code"] = code
                # 1305 平台过载换模型；1302 账号超限降频；其余指数退避
                if code == "1305":
                    break
                if code == "1302":
                    time.sleep(12)
                else:
                    time.sleep(2 ** (attempt + 1))
    return "两个模型都暂时限流，稍后再试"


def chat_stream(system: str, user: str):
    """流式版：逐块 yield 文本片段，供 SSE 逐字输出；失败 yield 降级话术。

    智谱 OpenAI 兼容接口在 body 里加 stream=True 后返回 SSE，每行 data: {...}，
    delta.content 是增量文字，data: [DONE] 结束。限流口径与 chat() 一致。
    """
    global _last_call
    gap = time.time() - _last_call
    if gap < 2.0:
        time.sleep(2.0 - gap)
    _last_call = time.time()
    LAST_META.update({"model": None, "tokens": None, "error_code": None})

    body = {
        "model": MODELS[0],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": True,
    }
    for model in MODELS:
        body["model"] = model
        req = urllib.request.Request(
            URL,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                for raw in res:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        obj = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    delta = obj.get("choices", [{}])[0].get("delta", {})
                    piece = delta.get("content")
                    if piece:
                        LAST_META.update({"model": model, "error_code": None})
                        yield piece
            return
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            code = ""
            try:
                code = json.loads(raw)["error"]["code"]
            except Exception:
                pass
            LAST_META["error_code"] = code or str(e.code)
            if code == "1305":  # 平台过载换模型
                break
            if code == "1302":
                time.sleep(12)
            else:
                time.sleep(2)
        except Exception as e:
            LAST_META["error_code"] = type(e).__name__
            break
    yield "抱歉，模型服务暂时不可用（" + str(LAST_META.get("error_code")) + "），请稍后再试。"
