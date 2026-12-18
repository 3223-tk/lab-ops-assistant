"""单案例召回诊断：把 bigram + IDF 的打分明细摊开看，解释 Top-K 为什么这么挑。

用法：
  .venv\\Scripts\\python.exe eval\\inspect_retrieval.py "那个主轴老响的机器是谁修的？" 维修记录.txt
  .venv\\Scripts\\python.exe eval\\inspect_retrieval.py "那个主轴老响的机器是谁修的？" 维修记录.txt --v2
同一 case 加 --v2 就能看到查询扩展、粗排、细排(重排)每一步造成的变化。
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app import rag
from backend.app.query_rewrite import rewrite

argv = [a for a in sys.argv[1:] if a != "--v2"]
v2 = "--v2" in sys.argv
question = argv[0] if argv else "那个主轴老响的机器是谁修的？"
expect = argv[1] if len(argv) > 1 else "维修记录.txt"

q2 = rewrite(question) if v2 else question
tokens = sorted(set(rag._bigrams(q2)))
scores, why = defaultdict(float), defaultdict(list)
for t in tokens:
    for cid in rag.INDEX["inverted"].get(t, []):
        scores[cid] += rag.INDEX["idf"][t]
        why[cid].append((t, round(rag.INDEX["idf"][t], 3)))
coarse = sorted(scores.items(), key=lambda x: -x[1])

print("问题:", question)
if v2 and q2 != question:
    print("查询扩展后:", q2)
print("query bigram (%d 个):" % len(tokens), " ".join(tokens))
print("全库片段 %d 个，粗排命中 %d 个" % (len(rag.INDEX["chunks"]), len(coarse)))
print("\n=== 粗排打分（IDF 累加，Top-6）===")
for rank, (cid, score) in enumerate(coarse[:6], 1):
    c = rag.INDEX["chunks"][cid]
    flag = " <== 正确文档" if c["doc"] == expect else ""
    print("%d. score=%.3f  %s 第%d段  命中 %d 个 token%s"
          % (rank, score, c["doc"], c["chunk"] + 1, len(why[cid]), flag))
    print("   命中:", ", ".join(t for t, _ in why[cid][:14]))
    print("   片段:", c["text"][:76].replace("\n", " ") + "...")

if v2:
    # 复刻 retrieve_v2 的细排公式，把每一项拆开打印，而不是只给一个 final 分
    ntok, max_base = max(len(tokens), 1), coarse[0][1] if coarse else 1
    fine = []
    for cid, base in coarse[:rag.COARSE_K]:
        c = rag.INDEX["chunks"][cid]
        lex = 0.45 * (base / max_base)
        cov = 0.25 * (len(why[cid]) / ntok)
        w = rag.DOC_WEIGHT.get(c["doc"], 0.0)
        fine.append((cid, lex, cov, w, lex + cov + w))
    fine.sort(key=lambda x: -x[4])
    print("\n=== 细排（0.45*词法归一 + 0.25*覆盖率 + 来源权重，Top-6）===")
    for rank, (cid, lex, cov, w, final) in enumerate(fine[:6], 1):
        c = rag.INDEX["chunks"][cid]
        flag = " <== 正确文档" if c["doc"] == expect else ""
        print("%d. final=%.3f (%.3f + %.3f + %+.2f)  %s 第%d段%s"
              % (rank, final, lex, cov, w, c["doc"], c["chunk"] + 1, flag))
    ranked = [(cid, final) for cid, _, _, _, final in fine]
    fine_score = {cid: final for cid, _, _, _, final in fine}
    score_of = lambda cid: fine_score[cid]
else:
    ranked = coarse
    score_of = lambda cid: scores[cid]

pos = next((i for i, (cid, _) in enumerate(ranked, 1)
            if rag.INDEX["chunks"][cid]["doc"] == expect), None)
print("\n正确文档最高排名:", pos, "| 进入 Top-3:", pos is not None and pos <= 3)
if pos:
    cid = ranked[pos - 1][0]
    gap = ranked[2][1] - score_of(cid)
    print("该片段 score=%.3f，Top-3 末位 score=%.3f，差 %.3f%s"
          % (score_of(cid), ranked[2][1], gap,
             "（负数=已高出末位，进 Top-3 稳了）" if gap < 0 else ""))
    print("该片段命中 token:", ", ".join(t for t, _ in why[cid][:14]))
