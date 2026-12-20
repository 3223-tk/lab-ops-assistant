"""真实文档解析：把带 YAML front matter 的 Markdown 抽成 text + metadata。

真实业务里的文档是 PDF/Word 导出，这里用 Markdown 演示同一套思路：
  1) 抽文件开头的元数据（source/author/date）
  2) 抽正文纯文本
  3) 输出统一结构，交给 rag 的切片流程
换 PDF/Word 时只换本文件的解析函数，下游不用动。
"""
import re
from pathlib import Path


def parse_md(path: Path) -> dict:
    """返回 {"text": 正文, "meta": {source, author, date}}。"""
    raw = path.read_text(encoding="utf-8")

    # TODO ①：解析 front matter —— 文件开头两个 --- 之间的 key: value
    # 提示：用正则 ^---\n(.*?)\n--- 匹配，re.S 让 . 匹配换行
    # 然后把每行按 ":" 切开，存成字典
    meta = {}
    m = re.search(r"^---\n(.*?)\n---", raw, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()


    # TODO ②：正文 = 去掉 front matter 之后的部分
    # 提示：如果匹配到了 front matter，正文是 match.end() 之后的字符串
    text = raw
    if m:
        text=raw[m.end():]

    return {"text": text.strip(), "meta": meta}


if __name__ == "__main__":
    p = Path(__file__).resolve().parents[2] / "data" / "docs" / "设备点检周报.md"
    result = parse_md(p)
    print("meta:", result["meta"])
    print("text:", result["text"][:120])
