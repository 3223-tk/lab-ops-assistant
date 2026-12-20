"""向量召回：智谱 embedding-3 + 手写余弦相似度 + JSON 持久化。

零依赖方案：不装向量库，28 个片段的向量存 data/embeddings.json。
embedding 调用集中在 embed() 一处，失败要能降级（返回空向量，让上层退回 BM25）。
"""
import json
import math
import os
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
EMB_URL = "https://open.bigmodel.cn/api/paas/v4/embeddings"
EMB_MODEL = "embedding-3"
EMB_PATH = ROOT / "data" / "embeddings.json"

load_dotenv(ROOT / ".env")
KEY = os.getenv("ZHIPU_API_KEY")


def embed(texts: list[str]) -> list[list[float]]:
    """调智谱 embedding API，返回向量列表。失败返回空列表（上层可降级）。"""
    body = json.dumps({"model": EMB_MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        EMB_URL, data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        return [item["embedding"] for item in sorted(data["data"], key=lambda x: x["index"])]
    except Exception as e:
        print("embedding failed:", e)
        return []


def cosine(a: list[float], b: list[float]) -> float:
    """手写余弦相似度，不装 numpy。"""
    # TODO ①：算余弦相似度 = 点积 / (|a| * |b|)
    # 点积 = sum(x*y for x,y in zip(a,b))
    # 模长 = sqrt(sum(x*x for x in a))
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb)



def build_vector_index(chunks: list[dict]) -> dict:
    """给每个 chunk 算向量，存 {id: vector}。

    跳过无信息量的片段：文件标题段（chunk=0 且文本很短）和纯标题行（以 # 开头）。
    这些段跟所有问题都有中等相似度，会挤掉真正有答案的片段。
    """
    def useful(c):
        t = c["text"].strip()
        return not (c["chunk"] == 0 and len(t) < 30) and not t.startswith("#")

    kept = [c for c in chunks if useful(c)]
    texts = [c["text"] for c in kept]
    vectors = embed(texts)          # 一次批量调用
    if not vectors or len(vectors) != len(kept):
        print("embedding 失败或数量不匹配，跳过向量索引")
        return {}
    index = {str(c["id"]): v for c, v in zip(kept, vectors)}
    EMB_PATH.write_text(json.dumps(index), encoding="utf-8")
    print("向量索引已写入，片段数:", len(index), "(跳过", len(chunks) - len(kept), "个标题段)")
    return index


def load_vector_index() -> dict:
    if EMB_PATH.exists():
        return json.loads(EMB_PATH.read_text(encoding="utf-8"))
    return {}


def vector_retrieve(query: str, chunks: list[dict], k: int = 3,
                    vec_index: dict | None = None) -> list[dict]:
    """向量路召回：query 算向量 -> 与所有片段算余弦 -> Top-K。"""
    if vec_index is None:
        vec_index = load_vector_index()
    if not vec_index:
        return []
    qv = embed([query])
    if not qv:
        return []                    # 降级：embedding 失败，返回空
    scored = []
    for c in chunks:
        vid = str(c["id"])
        if vid not in vec_index:
            continue
        sim = cosine(qv[0], vec_index[vid])   # TODO ②：这里要用你算好的余弦函数
        scored.append((c, sim))
    scored.sort(key=lambda x: -x[1])
    return [dict(c, score=round(sim, 3)) for c, sim in scored[:k]]
