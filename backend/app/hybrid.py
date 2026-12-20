"""混合检索：字面路(bigram) + 向量路(embedding) 用 RRF 按名次融合。

RRF 只比名次不比分数——BM25 分数和余弦相似度尺子不同，直接相加没意义。
"""
from collections import defaultdict

from . import rag, vector_store as vs

RRF_K = 60          # 常数，抑制第 1 名的压倒性权重
CANDIDATE_K = 50    # 每路先取 Top-50 候选
LITERAL_WEIGHT = 2.0   # 字面路权重：30 题里 29 题是字面可解，向量路主要救零重叠题
VECTOR_WEIGHT = 1.0


def hybrid_retrieve(query: str, k: int = 3, allowed: set[str] | None = None) -> list[dict]:
    """两路召回 -> RRF 融合 -> Top-K。allowed 用于 RBAC 文档过滤。"""
    chunks = rag.INDEX["chunks"]

    # 第一路：字面（bigram），传 allowed 做权限过滤
    literal = rag.retrieve_v2(query, k=CANDIDATE_K, allowed=allowed)
    # 第二路：向量（余弦）
    vector = vs.vector_retrieve(query, chunks, k=CANDIDATE_K)
    # 向量路结果也要按 allowed 过滤（它不知道权限）
    if allowed is not None:
        vector = [h for h in vector if h["doc"] in allowed]

    # RRF 融合：两路各按名次给分，字面路权重更高（大部分题靠字面）
    rrf_scores = defaultdict(float)
    for hits, weight in ((literal, LITERAL_WEIGHT), (vector, VECTOR_WEIGHT)):
        for rank, h in enumerate(hits, start=1):
            key = (h["doc"], h["chunk"])
            rrf_scores[key] += weight / (RRF_K + rank)


    # TODO ②：把融合后的分数映射回 chunk 内容，按分数降序取 Top-K
    # 提示：建立 (doc,chunk) -> hit 的映射，排序后组装返回
    hit_map = {(h["doc"], h["chunk"]): h for h in literal + vector}
    merged = [
        dict(hit_map[key], score=round(score, 4))
        for key, score in sorted(rrf_scores.items(), key=lambda x: -x[1])
    ]


    return merged[:k]
