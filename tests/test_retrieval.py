import unittest
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletionMessage

from datapilot.agent import DataPilotAgent
from datapilot.database.schema import Schema
from datapilot.retrieval.bm25 import BM25
from datapilot.retrieval.search import Retriever, rrf
from datapilot.retrieval.tokenizer import tokenize
from scripts.evaluate_retrieval import metrics


class RetrievalTest(unittest.TestCase):
    def test_terms(self):
        terms = tokenize("请问 user_id 的客单价是多少？")
        self.assertEqual(terms, ["user_id", "客单价"])

    def test_sparse(self):
        index = BM25({"a": "销售额", "b": "销售额 品类 城市", "c": "退款率"})
        self.assertEqual(index.rank("销售额"), ["a", "b"])
        self.assertEqual(index.rank("库存"), [])
        self.assertEqual(BM25({}).rank("订单"), [])

    def test_fusion_and_metrics(self):
        self.assertEqual(rrf(["a", "b"], ["c", "b"]), ["b", "a", "c"])
        self.assertEqual(metrics(["a", "b", "c"], {"b", "d"}), (1, 0.5, 0.5))

    def test_context_and_join_path(self):
        names = ["orders", "order_items", "products", "users"]
        schema = Schema({t: {"id": "INT"} for t in names}, {t: ["id"] for t in names},
                        [("order_items.order_id", "orders.id"),
                         ("order_items.product_id", "products.id")])
        index = Retriever(schema)
        self.assertEqual(len(index.docs), 18)
        with patch.object(index, "rank", return_value=["rule_010", "table_products"]):
            subset, snippet, _ = index.context("商品榜", "bm25")
        self.assertEqual(set(subset.columns), set(names[:3]))
        self.assertEqual(len(subset.foreign_keys), 2)
        self.assertIn("商品销售排行榜", snippet)
        self.assertEqual(index.context("xyzzy", "bm25"), (schema, "", []))

    def test_followup_and_reset(self):
        llm = Mock()
        llm.chat_with_tools.return_value = ChatCompletionMessage(role="assistant", content="ok")
        schema = Schema({}, {}, [])
        retriever = Mock()
        retriever.context.return_value = (schema, "模拟知识", ["rule_001"])
        agent = DataPilotAgent(llm=llm, schema=schema, retriever=retriever,
                               retrieval="hybrid", verbose=False)
        agent.run("北京的销售额")
        agent.run("那上海呢")
        retriever.context.assert_called_with("北京的销售额 那上海呢", "hybrid")
        self.assertIn("模拟知识", agent.messages[0]["content"])
        agent.clear_memory()
        self.assertNotIn("模拟知识", agent.messages[0]["content"])
