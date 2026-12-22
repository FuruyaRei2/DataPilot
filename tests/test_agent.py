import json
import unittest
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletionMessage

from datapilot.agent import DataPilotAgent
from datapilot.database.guard import QueryError
from datapilot.database.schema import Schema


def request(sql, index=1):
    return ChatCompletionMessage(role="assistant", tool_calls=[{
        "type": "function", "id": f"c{index}",
        "function": {"name": "query_sales", "arguments": json.dumps({"sql": sql})},
    }])


def answer():
    return ChatCompletionMessage(role="assistant", content="一共 20 笔。")


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.llm = Mock()
        self.agent = DataPilotAgent(llm=self.llm, schema=Schema({}, {}, []), verbose=False)

    @patch("datapilot.agent.execute_query")
    def test_correction_and_memory(self, run):
        run.side_effect = [QueryError("字段错误"), QueryError("关联错误"),
                           {"rows": [{"n": 20}], "truncated": False, "sql": "corrected"}]
        self.llm.chat_with_tools.side_effect = [
            request("bad"), request("bad2", 2), request("fixed", 3), answer(), answer()
        ]
        self.assertEqual(self.agent.run("订单数"), "一共 20 笔。")
        self.assertEqual(self.agent.turn.calls, 3)
        self.assertEqual(self.agent.turn.path, [
            "decide", "tools", "recover", "decide", "tools", "recover",
            "decide", "tools", "decide", "finish",
        ])
        feedback = self.agent.messages[3]
        self.assertEqual(feedback["tool_call_id"], "c1")
        self.assertIn("字段错误", feedback["content"])
        self.agent.max_history_turns = 1
        self.agent.run("下一个问题")
        self.assertEqual([m["role"] for m in self.agent.messages], ["system", "user", "assistant"])
        self.agent.clear_memory()
        self.assertEqual(len(self.agent.messages), 1)

    @patch("datapilot.agent.execute_query", side_effect=QueryError("请修正"))
    def test_bounded_failure(self, run):
        self.llm.chat_with_tools.return_value = request("bad")
        self.assertIn("上限", self.agent.run("订单数"))
        self.assertEqual(run.call_count, 3)
        self.assertFalse(self.agent.turn.results)

    def test_failed_request_rolls_back_history(self):
        self.llm.chat_with_tools.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            self.agent.run("失败")
        self.assertEqual(len(self.agent.messages), 1)

    def test_no_cross_source_tools(self):
        with self.assertRaises(ValueError):
            self.agent._execute("get_total_sales", "{}")
        csv = DataPilotAgent(llm=self.llm, csv=True)
        with self.assertRaises(ValueError):
            csv._execute("query_sales", '{"sql": "SELECT 1"}')
        self.assertEqual(csv._execute("get_total_sales", "{}"), 93080.0)
