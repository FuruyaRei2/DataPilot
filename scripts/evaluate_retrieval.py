"""Evaluate knowledge retrieval locally against manually labelled documents."""

import argparse
from time import perf_counter

from datapilot.database.guard import compile_query
from datapilot.database.schema import reflect_schema
from datapilot.retrieval.loader import load_documents
from datapilot.retrieval.search import MODES, Retriever


def metrics(ranking, gold):
    hits = [i for i, key in enumerate(ranking[:3], 1) if key in gold]
    return (float(bool(hits)), len(hits) / len(gold), 1 / hits[0] if hits else 0.0)


def evaluate(index, cases, mode, details):
    total = [0.0] * 3
    start = perf_counter()
    for case in cases:
        question, gold = case["question"], set(case["gold"])
        if not gold or not gold.issubset(index.docs):
            raise ValueError(f"无效标注：{question}")
        top = index.rank(question, mode)[:3]
        scores = metrics(top, gold)
        total = [a + b for a, b in zip(total, scores, strict=True)]
        if details:
            print(question, top, "漏检", sorted(gold.difference(top)))
    ms = (perf_counter() - start) * 1000 / len(cases)
    print(f"{mode:8s}", *(f"{v/len(cases):.3f}" for v in total), f"{ms:.1f}ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    schema = reflect_schema()
    index = Retriever(schema)
    for doc in index.docs.values():
        if doc["type"] == "sql":
            compile_query(doc["content"], schema)
    cases = load_documents("retrieval_cases.jsonl")
    print(f"{len(cases)} questions / {len(index.docs)} documents")
    print("mode     Hit@3 Recall@3 MRR@3 mean")
    for mode in MODES:
        index.rank("预热", mode)
        evaluate(index, cases, mode, args.details)
