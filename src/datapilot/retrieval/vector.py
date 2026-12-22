"""Local quantized BGE encoders. No query text leaves the process."""

from functools import lru_cache

import numpy as np
from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer

from datapilot.retrieval.loader import PROJECT_ROOT


class Encoder:
    def __init__(self, name):
        import onnxruntime as ort

        folder = PROJECT_ROOT / ".rag/models" / name
        if not all((folder / f).is_file() for f in ("tokenizer.json", "model.onnx")):
            raise ValueError("请先执行 uv run python scripts/download_models.py")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        self.session = ort.InferenceSession(str(folder / "model.onnx"), opts,
                                            providers=["CPUExecutionProvider"])
        self.pad = 1 if name == "rerank" else 0

    def infer(self, inputs):
        encoded = self.tokenizer.encode_batch(inputs)
        length = min(512, max(len(e.ids) for e in encoded))

        def matrix(field, padding):
            return np.array([(getattr(e, field)[:length] + [padding] * length)[:length]
                             for e in encoded], dtype=np.int64)

        feed = {"input_ids": matrix("ids", self.pad), "attention_mask": matrix("attention_mask", 0)}
        if len(self.session.get_inputs()) == 3:
            feed["token_type_ids"] = matrix("type_ids", 0)
        return self.session.run(None, feed)[0]


@lru_cache(maxsize=2)
def encoder(name):
    return Encoder(name)


class VectorIndex:
    def __init__(self, texts):
        self.client = QdrantClient(":memory:")
        self.texts = texts
        self.ids = list(texts)
        # Qdrant normalizes CLS vectors for cosine search.
        for start in range(0, len(texts), 16):
            keys = self.ids[start:start + 16]
            vectors = encoder("bge").infer([texts[key] for key in keys])[:, 0]
            if start == 0:
                params = models.VectorParams(size=vectors.shape[1], distance=models.Distance.COSINE)
                self.client.create_collection("knowledge", vectors_config=params)
            self.client.upsert("knowledge", points=[
                models.PointStruct(id=start + i, vector=v.tolist(), payload={"doc_id": key})
                for i, (key, v) in enumerate(zip(keys, vectors, strict=True))
            ])

    def rank(self, query, limit):
        prompt = "为这个句子生成表示以用于检索相关文章：" + query
        vector = encoder("bge").infer([prompt])[0, 0]
        hits = self.client.query_points("knowledge", query=vector.tolist(), limit=limit).points
        return [hit.payload["doc_id"] for hit in hits]

    def rerank(self, query, candidates):
        if not candidates:
            return []
        logits = encoder("rerank").infer([(query[:200], self.texts[k]) for k in candidates])
        return [candidates[i] for i in np.argsort(-logits[:, 0], kind="stable")]
