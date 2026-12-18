"""v2 查询改写：把口语化/别名表述扩展成语料里真实存在的标准词。

采用「追加标准词」而不是替换：原词保留，避免改写丢信息——这是查询扩展(query expansion)的常规做法。
只往语料里确实出现过的词上扩，不然扩展出来的 token 也命中不了索引。
"""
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
    # 一个问句可能同时命中多个 alias（「温度控制柜」含「温度控制」「控制柜」，
    # 「是谁修的」含「谁修的」「是谁修」），按词去重避免追加重复标准词；
    # bigram 用 set 本来不敏感，但诊断日志和界面展示要保持干净。
    extra = list(dict.fromkeys(
        word for alias, standard in ALIASES if alias in question
        for word in standard.split()
    ))
    return question + (" " + " ".join(extra) if extra else "")


def changed(question: str) -> bool:
    return rewrite(question) != question
