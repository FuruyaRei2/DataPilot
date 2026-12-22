"""Keep SQL identifiers intact when segmenting Chinese questions."""

import logging
import re
from functools import lru_cache

import jieba

STOP = set("的 了 是 在 和 请 帮 我 一下 多少 什么 如何 查询 请问 有 吗".split())
WORDS = "销售额 客单价 退款率 成交单价 订单数量 商品销量 订单明细 销售排行榜".split()


@lru_cache(maxsize=1)
def dictionary():
    jieba.setLogLevel(logging.WARNING)
    segmenter = jieba.Tokenizer()
    for word in WORDS:
        segmenter.add_word(word, freq=100000)
    return segmenter


def tokenize(text: str) -> list[str]:
    tokens = []
    for chunk in re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text.lower()):
        words = [chunk] if chunk.isascii() else dictionary().cut(chunk)
        tokens.extend(w for w in words if w not in STOP)
    return tokens


if __name__ == "__main__":
    for q in ("北京地区的客单价是多少？", "orders 表中的 user_id 是什么意思？"):
        print(q, tokenize(q))
