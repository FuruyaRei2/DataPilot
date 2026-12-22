"""Rank rules, reflected schema and curated query examples in one corpus."""

from collections import Counter
from functools import cached_property

from datapilot.database.schema import Schema
from datapilot.retrieval.bm25 import BM25
from datapilot.retrieval.loader import load_documents

MODES = ("bm25", "dense", "hybrid", "rerank")
LABELS = {
    "orders": "订单 地区 下单时间 订单状态",
    "order_items": "订单明细 成交单价 商品数量",
    "products": "商品 名称 类别 标价",
    "users": "用户 注册城市 注册时间",
}


def corpus(schema):
    docs = load_documents("business_rules.jsonl") + load_documents("examples.jsonl")
    for name, columns in schema.columns.items():
        docs.append(dict(id="table_" + name, type="table", title=LABELS.get(name, name),
                         content=f"{name} " + " ".join(columns)))
    result = {doc["id"]: doc for doc in docs}
    if len(result) != len(docs):
        raise ValueError("知识库文档 ID 重复")
    return result


def rrf(*rankings, k=60):
    scores = Counter()
    for ranking in rankings:
        for position, key in enumerate(ranking, 1):
            scores[key] += 1 / (k + position)
    return sorted(scores, key=lambda key: (-scores[key], key))


class Retriever:
    def __init__(self, schema: Schema):
        self.schema = schema
        self.docs = corpus(schema)
        self.texts = {key: doc["title"] + " " + doc["content"] for key, doc in self.docs.items()}
        self.sparse = BM25(self.texts)

    @cached_property
    def vectors(self):
        from datapilot.retrieval.vector import VectorIndex
        return VectorIndex(self.texts)

    def rank(self, question, mode, depth=10):
        if mode not in MODES:
            raise ValueError(f"未知检索方式 {mode}")
        if not question.strip():
            return []
        if mode == "bm25":
            return self.sparse.rank(question)[:depth]
        dense = self.vectors.rank(question, depth)
        if mode == "dense":
            return dense
        fused = rrf(self.sparse.rank(question)[:depth], dense)[:depth]
        return self.vectors.rerank(question, fused) if mode == "rerank" else fused

    def context(self, question, mode):
        ranked = self.rank(question, mode)
        if not ranked:
            return self.schema, "", []
        rules = [k for k in ranked if self.docs[k]["type"] in ("business", "metric")][:3]
        examples = [k for k in ranked[:5] if self.docs[k]["type"] == "sql"][:1]
        tables = [k for k in ranked[:5] if self.docs[k]["type"] == "table"][:2]
        snippets = [self.texts[key] for key in rules + examples]
        # Link catalog mentions and add the orders/order_items bridge for the star schema.
        evidence = " ".join([question, *snippets])
        names = {k.removeprefix("table_") for k in tables}
        names.update(t for t in self.schema.columns if t in evidence)
        if any(x in evidence for x in ("商品", "类别", "品类")):
            names.add("products")
        if any(x in evidence for x in ("用户", "注册")):
            names.add("users")
        if "products" in names or any(x in evidence for x in ("销售额", "销量", "客单价")):
            names.add("order_items")
        names.add("orders")
        columns = {k: v for k, v in self.schema.columns.items() if k in names}
        keys = {k: self.schema.primary_keys[k] for k in columns}
        edges = [(a, b) for a, b in self.schema.foreign_keys
                 if a.split(".")[0] in columns and b.split(".")[0] in columns]
        return Schema(columns, keys, edges), "\n".join(snippets), rules + examples + tables
