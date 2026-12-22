"""Sparse retrieval with positive IDF and per-document length normalization."""

import math
from collections import Counter

from datapilot.retrieval.tokenizer import tokenize


class BM25:
    def __init__(self, texts: dict[str, str], k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.counts = {key: Counter(tokenize(text)) for key, text in texts.items()}
        n = len(texts)
        df = Counter(word for counts in self.counts.values() for word in counts)
        self.idf = {w: math.log1p((n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        avg = sum(c.total() for c in self.counts.values()) / max(n, 1)
        self.norm = {key: k1 * (1 - b + b * c.total() / (avg or 1))
                     for key, c in self.counts.items()}

    def rank(self, question: str) -> list[str]:
        words = sorted(set(tokenize(question)))
        scores = {}
        for key, counts in self.counts.items():
            score = sum(self.idf[w] * counts[w] * (self.k1 + 1) / (counts[w] + self.norm[key])
                        for w in words if counts[w])
            if score:
                scores[key] = score
        return sorted(scores, key=lambda key: (-scores[key], key))


if __name__ == "__main__":
    from datapilot.retrieval.loader import load_documents

    docs = load_documents("business_rules.jsonl")
    index = BM25({d["id"]: d["title"] + " " + d["content"] for d in docs})
    print(index.rank("北京地区的客单价是多少？")[:3])
