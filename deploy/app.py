"""线上检索式演示版：只做 RAG 检索 + 带出处回答，不调用大模型、不依赖数据库。

与本地开发版的区别：
- 本地版：MySQL + 智谱 GLM 生成答案（功能完整，需要密钥）
- 线上版：同一套检索逻辑，直接展示召回的原文片段与出处（零密钥、可移植）

两者共用同一份语料和同一套检索算法，因此线上版展示的就是项目核心能力。
"""
import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "data" / "docs"
INDEX_PATH = ROOT / "data" / "index.json"

CHUNK_SIZE = 200
OVERLAP = 50
DOC_WEIGHT = {
    "维修记录.txt": 0.30,
    "设备台账.txt": 0.30,
    "点检规范.txt": 0.30,
    "其他车间维修摘录.txt": -0.60,
    "点检培训材料.txt": -0.45,
}
COARSE_K = 50

ALIASES = [
    ("温度控制柜", "温控箱 温控异常"),
    ("温度控制", "温控"),
    ("控制柜", "温控箱"),
    ("老响", "异响"),
    ("有响声", "异响"),
    ("响得厉害", "异响"),
    ("谁修的", "处理人"),
    ("是谁修", "处理人"),
    ("机器", "设备"),
    ("关掉", "关闭"),
    ("才能关", "关闭"),
]


def rewrite(question: str) -> str:
    extra = list(dict.fromkeys(
        word for alias, standard in ALIASES if alias in question
        for word in standard.split()
    ))
    return question + (" " + " ".join(extra) if extra else "")


def _bigrams(text: str) -> list[str]:
    s = re.sub(r"\s+", "", text)
    return [s[i:i + 2] for i in range(len(s) - 1)]


def _split(text: str) -> list[str]:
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


def _signature() -> list:
    return [[p.name, p.stat().st_size] for p in sorted(DOCS_DIR.glob("*.txt"))]


def build_index() -> dict:
    chunks, inverted = [], defaultdict(list)
    for path in sorted(DOCS_DIR.glob("*.txt")):
        for n, text in enumerate(_split(path.read_text(encoding="utf-8"))):
            cid = len(chunks)
            chunks.append({"id": cid, "doc": path.name, "chunk": n,
                           "title": path.stem, "text": text})
            for token in set(_bigrams(text)):
                inverted[token].append(cid)
    idf = {t: math.log(1 + len(chunks) / (1 + len(posting)))
           for t, posting in inverted.items()}
    return {"signature": _signature(), "chunks": chunks,
            "inverted": inverted, "idf": idf}


INDEX = build_index()


def retrieve(query: str, k: int = 3) -> list[dict]:
    scores = defaultdict(float)
    for token in set(_bigrams(query)):
        for cid in INDEX["inverted"].get(token, []):
            scores[cid] += INDEX["idf"].get(token, 1.0)
    ranked = sorted(scores.items(), key=lambda x: -x[1])[:k]
    return [dict(INDEX["chunks"][cid], score=round(score, 3))
            for cid, score in ranked]


def retrieve_v2(query: str, k: int = 3) -> list[dict]:
    q2 = rewrite(query)
    tokens = set(_bigrams(q2))
    scores, why = defaultdict(float), defaultdict(set)
    for t in tokens:
        for cid in INDEX["inverted"].get(t, []):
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


def make_answer(question: str, hits: list[dict]) -> str:
    if not hits:
        return "资料中没有找到与这个问题相关的内容。"
    lines = ["从资料中检索到以下相关片段（按相关度排序）：", ""]
    for i, h in enumerate(hits):
        lines.append(f"[{i + 1}] {h['title']} · 第{h['chunk'] + 1}段")
        lines.append(h["text"])
        lines.append("")
    lines.append("说明：本演示版直接展示召回的原文片段与出处，不调用大模型生成。")
    return "\n".join(lines)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=200)


app = FastAPI(title="Lab Ops Assistant · 检索式问答演示")


@app.get("/health")
def health():
    return {"status": "ok", "mode": "retrieval-only", "docs": len({c["doc"] for c in INDEX["chunks"]})}


@app.post("/ask")
def ask(payload: AskRequest, version: str = Query(default="v2")):
    if version not in ("v1", "v2"):
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="version 只能是 v1 或 v2")
    hits = retrieve_v2(payload.question) if version == "v2" else retrieve(payload.question)
    return {
        "version": version,
        "rewritten_query": rewrite(payload.question) if version == "v2" else None,
        "answer": make_answer(payload.question, hits),
        "sources": [{"doc": h["doc"], "chunk": h["chunk"],
                     "title": h["title"], "score": h["score"], "text": h["text"]}
                    for h in hits],
    }


PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lab Ops Assistant · 检索式问答演示</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f5f7fa;color:#1f2937;line-height:1.7}
.wrap{max-width:820px;margin:0 auto;padding:32px 20px 60px}
header h1{font-size:24px;font-weight:600;color:#111827}
header p{color:#6b7280;margin-top:6px;font-size:14px}
.badge{display:inline-block;background:#e0f2fe;color:#0369a1;font-size:12px;padding:3px 10px;border-radius:20px;margin-bottom:10px}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:22px;margin-top:20px;box-shadow:0 1px 3px rgba(0,0,0,.04)}
.row{display:flex;gap:10px;flex-wrap:wrap}
input[type=text]{flex:1;min-width:240px;padding:12px 14px;border:1px solid #d1d5db;border-radius:9px;font-size:15px;outline:none}
input[type=text]:focus{border-color:#2563eb;box-shadow:0 0 0 3px rgba(37,99,235,.12)}
button{padding:12px 20px;background:#2563eb;color:#fff;border:none;border-radius:9px;font-size:15px;cursor:pointer}
button:hover{background:#1d4ed8}
button:disabled{background:#9ca3af;cursor:not-allowed}
.vers{display:flex;align-items:center;gap:8px;margin-top:14px;font-size:13px;color:#6b7280}
.vers button{padding:6px 14px;background:#f3f4f6;color:#374151;font-size:13px}
.vers button.on{background:#2563eb;color:#fff}
.samples{margin-top:14px;display:flex;gap:8px;flex-wrap:wrap}
.samples span{font-size:12px;color:#9ca3af;align-self:center}
.chip{font-size:12px;padding:5px 11px;background:#f9fafb;border:1px solid #e5e7eb;border-radius:16px;cursor:pointer;color:#374151}
.chip:hover{border-color:#2563eb;color:#2563eb}
#result{margin-top:22px;display:none}
.answer{white-space:pre-wrap;font-size:14px;background:#f9fafb;border-radius:10px;padding:16px;color:#374151}
.src{margin-top:14px;border-top:1px solid #e5e7eb;padding-top:14px}
.src h3{font-size:13px;color:#6b7280;margin-bottom:10px}
.item{border:1px solid #e5e7eb;border-radius:9px;padding:12px 14px;margin-bottom:9px;background:#fff}
.meta{font-size:12px;color:#6b7280;margin-bottom:5px}
.meta b{color:#2563eb;font-weight:600}
.score{float:right;background:#fef3c7;color:#92400e;padding:1px 8px;border-radius:10px;font-size:11px}
.txt{font-size:13px;color:#374151}
.rewrite{font-size:13px;color:#7c3aed;background:#f5f3ff;padding:8px 12px;border-radius:8px;margin-bottom:12px}
.err{color:#b91c1c;font-size:14px}
footer{margin-top:30px;font-size:12px;color:#9ca3af;text-align:center;line-height:1.9}
</style>
</head>
<body>
<div class="wrap">
<header>
  <span class="badge">检索式演示 · 零密钥</span>
  <h1>Lab Ops Assistant · 设备维修知识库问答</h1>
  <p>输入问题，从设备台账、维修记录、点检规范中检索答案并标注出处。底层为手写中文 bigram 倒排 + IDF，v2 增加查询改写与重排。</p>
</header>

<div class="card">
  <div class="row">
    <input type="text" id="q" placeholder="例如：那个主轴老响的机器是谁修的？" onkeydown="if(event.key==='Enter')ask()">
    <button id="btn" onclick="ask()">提问</button>
  </div>
  <div class="vers">
    <span>检索版本：</span>
    <button id="v2" class="on" onclick="setVer('v2')">v2（改写+重排）</button>
    <button id="v1" onclick="setVer('v1')">v1（baseline）</button>
  </div>
  <div class="samples">
    <span>试试：</span>
    <span class="chip" onclick="fill('那个主轴老响的机器是谁修的？')">主轴异响谁修的</span>
    <span class="chip" onclick="fill('B-207 温控异常的报警代码是什么？')">温控报警代码</span>
    <span class="chip" onclick="fill('主轴异响属于什么异常，要怎么处置？')">异响处置规范</span>
    <span class="chip" onclick="fill('EQ-003 的点检周期是多久？')">点检周期</span>
    <span class="chip" onclick="fill('公司年终奖什么时候发？')">资料里没有的问题</span>
  </div>
</div>

<div id="result" class="card">
  <div id="rewrite"></div>
  <div class="answer" id="answer"></div>
  <div class="src">
    <h3>引用来源</h3>
    <div id="sources"></div>
  </div>
</div>

<footer>
  本项目为 Python 后端 + 手写 RAG 的实习作品。线上版为检索式演示，本地版含 MySQL 业务系统与智谱大模型生成。<br>
  源码：github.com/3223-tk/lab-ops-assistant
</footer>
</div>

<script>
var version='v2';
function setVer(v){version=v;document.getElementById('v1').className=v==='v1'?'on':'';document.getElementById('v2').className=v==='v2'?'on':'';}
function fill(t){document.getElementById('q').value=t;ask();}
function esc(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML;}
async function ask(){
  var q=document.getElementById('q').value.trim();
  if(!q){return;}
  var btn=document.getElementById('btn');btn.disabled=true;btn.textContent='检索中…';
  try{
    var r=await fetch('/ask?version='+version,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});
    var d=await r.json();
    document.getElementById('result').style.display='block';
    document.getElementById('rewrite').innerHTML=d.rewritten_query?'<div class="rewrite">检索词扩展：'+esc(d.rewritten_query)+'</div>':'';
    document.getElementById('answer').textContent=d.answer;
    var html='';
    (d.sources||[]).forEach(function(s,i){
      html+='<div class="item"><div class="meta"><b>['+(i+1)+'] '+esc(s.title)+'</b> · 第'+(s.chunk+1)+'段 <span class="score">score '+s.score+'</span></div><div class="txt">'+esc(s.text)+'</div></div>';
    });
    document.getElementById('sources').innerHTML=html||'<div class="txt">资料中没有找到相关片段。</div>';
  }catch(e){
    document.getElementById('result').style.display='block';
    document.getElementById('answer').innerHTML='<div class="err">请求失败，请稍后重试。</div>';
  }finally{btn.disabled=false;btn.textContent='提问';}
}
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
