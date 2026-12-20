"""手写 RAG v1：切片 -> 中文 bigram 倒排索引 -> IDF 打分召回 Top-K -> 拼带出处上下文。

不依赖 LangChain / 向量库，几百个片段用内存索引足够；
v2 再在此处接入向量召回 + 混合检索 + 重排，用同一份评测集做对比。
"""
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from .query_rewrite import rewrite
from .doc_parser import parse_md

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "data" / "docs"
INDEX_PATH = ROOT / "data" / "index.json"

CHUNK_SIZE = 200
OVERLAP = 50


def _bigrams(text: str) -> list[str]:
    s = re.sub(r"\s+", "", text)
    return [s[i:i + 2] for i in range(len(s) - 1)]


def _split(text: str) -> list[str]:
    """先按空行分段，超长段再滑窗切，overlap 避免切断句子。"""
    out = []
    for para in re.split(r"\n\s*\n", text.strip()):
        para = para.strip()
        if not para:
            continue
        if len(para) <= CHUNK_SIZE:
            out.append(para)
        else:
            step = CHUNK_SIZE - OVERLAP
            for i in range(0, len(para), step):
                out.append(para[i:i + CHUNK_SIZE])
                if i + CHUNK_SIZE >= len(para):
                    break
    return out


def _docs_signature() -> list:
    """语料文件指纹：新增/修改文档时让旧索引自动失效，避免手工删缓存。"""
    return [[p.name, p.stat().st_mtime_ns, p.stat().st_size]
            for p in sorted(list(DOCS_DIR.glob("*.txt")) + list(DOCS_DIR.glob("*.md")))]


def build_index() -> dict:
    chunks, inverted = [], defaultdict(list)
    paths = sorted(list(DOCS_DIR.glob("*.txt")) + list(DOCS_DIR.glob("*.md")))
    for path in paths:
        # TODO ③：.md 走 parse_md 拿 text+meta，.txt 直接读原文
        # 提示：if path.suffix == ".md": parsed = parse_md(path); text = ...; source = ...
        #       else: text = path.read_text(...); source = None
        # 然后 chunks.append 里多塞一个 "source": source 字段
        if path.suffix == ".md":
            parsed = parse_md(path)
            text = parsed["text"]
            source = parsed["meta"].get("source")
        else:
            text = path.read_text(encoding="utf-8")
            source = None

        for n, chunk_text in enumerate(_split(text)):
            cid = len(chunks)
            chunks.append({
                "id": cid, "doc": path.name, "chunk": n,
                "title": path.stem, "text": chunk_text,
                "source": source,
            })
            for token in set(_bigrams(chunk_text)):
                inverted[token].append(cid)
    idf = {t: math.log(1 + len(chunks) / (1 + len(posting)))
           for t, posting in inverted.items()}
    index = {
        "signature": _docs_signature(),
        "chunks": chunks, "inverted": inverted, "idf": idf,
    }
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return index


def load_index() -> dict:
    if INDEX_PATH.exists():
        idx = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        if idx.get("signature") == _docs_signature():
            return idx
    return build_index()


INDEX = load_index()


# 文档密级：角色能看到的最高级别
DOC_LEVEL = {
    "设备台账.txt": "public",
    "点检规范.txt": "public",
    "点检培训材料.txt": "public",
    "维修记录.txt": "internal",
    "其他车间维修摘录.txt": "internal",
    "设备点检周报.md": "internal",
    "事故调查报告.txt": "confidential",
}
ROLE_LEVEL = {"viewer": "public", "engineer": "internal", "admin": "confidential"}
_LEVEL_RANK = {"public": 0, "internal": 1, "confidential": 2}


def visible_docs(role: str) -> set[str]:
    """返回该角色能看到的文档文件名集合。"""
    max_rank = _LEVEL_RANK[ROLE_LEVEL[role]]
    return {name for name, level in DOC_LEVEL.items()
            if _LEVEL_RANK[level] <= max_rank}


def retrieve(query: str, k: int = 3, allowed: set[str] | None = None) -> list[dict]:
    """返回按 IDF 打分排序的 Top-K 片段。

    allowed 是允许访问的文档名集合；None 表示不过滤（评测脚本用）。
    TODO：在打分循环里跳过不在 allowed 里的文档——这就是"检索阶段过滤"。
    """

    scores = defaultdict(float)
    for token in set(_bigrams(query)):
        for cid in INDEX["inverted"].get(token, []):
            if allowed is not None and INDEX["chunks"][cid]["doc"] not in allowed:
                continue
            # TODO ①：allowed 不是 None 且这个 chunk 的 doc 不在 allowed 里 → skip
            # 提示：INDEX["chunks"][cid]["doc"] 是文档名
            scores[cid] += INDEX["idf"].get(token, 1.0)
    ranked = sorted(scores.items(), key=lambda x: -x[1])[:k]
    return [dict(INDEX["chunks"][cid], score=round(score, 3)) for cid, score in ranked]


# 来源权威度：语料里自己写明「其他车间归档资料，非本实验室台账」「通用说明，不含具体设备参数」，
# 因此粗排同分时给这两类来源降权。这是 metadata boosting，不是给答案文档硬加分。
DOC_WEIGHT = {
    "维修记录.txt": 0.30,
    "设备台账.txt": 0.30,
    "点检规范.txt": 0.30,
    "其他车间维修摘录.txt": -0.60,
    "点检培训材料.txt": -0.45,
}
COARSE_K = 50


def retrieve_v2(query: str, k: int = 3, allowed: set[str] | None = None) -> list[dict]:
    """v2 检索：查询扩展 -> 粗召回 Top-50 -> 细排(词法归一化 + 覆盖率 + 来源权重) -> Top-K。

    粗排的 IDF 对「都命中同一组 token」的片段完全无区分度（同分并列按文件顺序排），
    细排就是用来把这批片段拉开差距的。向量召回留到最后一步单独上。
    """
    q2 = rewrite(query)
    tokens = set(_bigrams(q2))
    scores, why = defaultdict(float), defaultdict(set)
    for t in tokens:
        for cid in INDEX["inverted"].get(t, []):
            # TODO ②：和 retrieve 一样，跳过没权限的文档
            if allowed is not None and INDEX["chunks"][cid]["doc"] not in allowed:
                continue
            scores[cid] += INDEX["idf"][t]
            why[cid].add(t)
    coarse = sorted(scores.items(), key=lambda x: -x[1])[:COARSE_K]
    if not coarse:
        return []
    max_base = coarse[0][1]
    ntok = max(len(tokens), 1)
    reranked = []
    for cid, base in coarse:
        c = INDEX["chunks"][cid]
        final = (0.45 * (base / max_base)
                 + 0.25 * (len(why[cid]) / ntok)
                 + DOC_WEIGHT.get(c["doc"], 0.0))
        reranked.append((cid, final))
    reranked.sort(key=lambda x: -x[1])
    return [dict(INDEX["chunks"][cid], score=round(final, 3))
            for cid, final in reranked[:k]]


def build_system(hits: list[dict]) -> str:
    if not hits:
        blocks = "（没有检索到相关片段）"
    else:
        blocks = "\n\n".join(
            f"[{i + 1}] {h['title']} · 第{h['chunk'] + 1}段\n{h['text']}"
            for i, h in enumerate(hits)
        )
    return (
        "你是设备与维修资料助手。只根据【资料】回答问题；"
        "资料里没有的内容就明确说「资料中没有」；"
        "回答必须标注依据的片段编号，例如 [1]。\n【资料】\n" + blocks
    )
