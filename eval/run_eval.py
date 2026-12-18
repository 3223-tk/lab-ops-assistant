"""RAG 评测：典型样例看召回与忠实度，异常样例看拒答率；按 easy/hard 分组。

指标说明：
  Recall@1     首位片段是否来自正确文档（最严格的检索层指标）
  Recall@K     正确文档是否进入 Top-K（检索层）
  关键词命中    答案是否包含关键事实，作为忠实度的简化近似（生成层）
  拒答率       资料里没有的问题里正确回答「资料中没有」的比例（幻觉治理）
分组意义：easy 是字面能直接匹配的题，hard 是口语化/措辞不一致/干扰项/诱导性提问，
         用来暴露 baseline 短板，并让 v2 的前后对比有说服力。

用法：
  python eval/run_eval.py           # v1 baseline -> eval/report.json
  python eval/run_eval.py --v2      # v2 重排+术语映射 -> eval/report_v2.json
同一份 cases.json、同一个 K、同一套指标，只是换 retrieve 实现，保证可比。
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app import llm_client, rag
from backend.app.query_rewrite import rewrite

parser = argparse.ArgumentParser()
parser.add_argument("--v2", action="store_true", help="使用 retrieve_v2（重排 + 术语映射）")
args = parser.parse_args()

VERSION = "v2_rerank_query_rewrite" if args.v2 else "v1_bigram_baseline"
REPORT = ROOT / "eval" / ("report_v2.json" if args.v2 else "report.json")
retrieve = rag.retrieve_v2 if args.v2 else rag.retrieve

K = 3
cases = json.loads((ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))
rows = []

for c in cases:
    hits = retrieve(c["question"], k=K)
    docs = [h["doc"] for h in hits]
    recall_ok = (c["expect_doc"] in docs) if c["expect_doc"] else None
    recall1_ok = (docs[0] == c["expect_doc"]) if c["expect_doc"] else None
    answer = llm_client.chat(rag.build_system(hits), c["question"])
    kw_ok = all(k in answer for k in c["keywords"])
    refuse_ok = ("资料中没有" in answer) if c["type"] == "abnormal" else None
    rows.append({
        "id": c["id"], "type": c["type"], "difficulty": c.get("difficulty", "easy"),
        "question": c["question"],
        "rewritten_query": rewrite(c["question"]) if args.v2 else None,
        "recall_ok": recall_ok, "recall_at_1_ok": recall1_ok,
        "kw_ok": kw_ok, "refuse_ok": refuse_ok, "top_docs": docs, "answer": answer,
    })
    print(f"[{c['id']}][{rows[-1]['difficulty']}] {c['question']}")
    print(f"     召回 {docs} | recall@1={recall1_ok} recall@{K}={recall_ok} "
          f"kw_ok={kw_ok} refuse_ok={refuse_ok}")
    print(f"     答案 {answer[:120]}")


def metrics(subset):
    typical = [r for r in subset if r["type"] == "typical"]
    abnormal = [r for r in subset if r["type"] == "abnormal"]
    avg = lambda items, key: round(sum(r[key] for r in items) / len(items), 3) if items else None
    return {
        "cases": len(subset),
        "recall_at_1": avg(typical, "recall_at_1_ok"),
        "recall_at_k": avg(typical, "recall_ok"),
        "keyword_hit": avg(typical, "kw_ok"),
        "refusal_rate": avg(abnormal, "refuse_ok"),
    }


overall = metrics(rows)
summary = {
    "version": VERSION,
    "k": K,
    **overall,
    "by_difficulty": {
        "easy": metrics([r for r in rows if r["difficulty"] == "easy"]),
        "hard": metrics([r for r in rows if r["difficulty"] == "hard"]),
    },
    "cases": rows,
}
REPORT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n=== {VERSION} ===")
for label, m in [("easy", summary["by_difficulty"]["easy"]),
                 ("hard", summary["by_difficulty"]["hard"]),
                 ("overall", overall)]:
    print(f"[{label}] n={m['cases']} Recall@1={m['recall_at_1']} Recall@{K}={m['recall_at_k']} "
          f"关键词命中={m['keyword_hit']} 拒答率={m['refusal_rate']}")
print(f"明细已写入 {REPORT.relative_to(ROOT)}")

# 两版报告都在时，顺手打印前后对比，避免手抄数字
other = ROOT / "eval" / ("report.json" if args.v2 else "report_v2.json")
if other.exists():
    old = json.loads(other.read_text(encoding="utf-8"))
    print(f"\n=== 前后对比：{old['version']} -> {VERSION} ===")
    keys = ["recall_at_1", "recall_at_k", "keyword_hit", "refusal_rate"]
    for label, a, b in [("easy", old["by_difficulty"]["easy"], summary["by_difficulty"]["easy"]),
                        ("hard", old["by_difficulty"]["hard"], summary["by_difficulty"]["hard"]),
                        ("overall", old, summary)]:
        parts = []
        for k in keys:
            x, y = a[k], b[k]
            if x is None or y is None:
                continue
            parts.append(f"{k} {x}->{y} ({y - x:+.3f})")
        print(f"[{label}] " + " | ".join(parts))
