import argparse
import json

from openai import APIError
from sqlalchemy.exc import SQLAlchemyError

from datapilot.database.executor import execute_query
from datapilot.database.schema import Schema, reflect_schema
from datapilot.llm import LLMClient
from datapilot.retrieval.search import MODES, Retriever
from datapilot.tools.sql import SQL_TOOL, sql_prompt
from datapilot.workflow import Turn, build_graph


class DataPilotAgent:
    max_history_turns = 5
    max_steps = 5
    max_sql_attempts = 3

    def __init__(self, *, csv=False, llm=None, schema: Schema | None = None, verbose=True,
                 retrieval="full", retriever=None, mcp=False):
        if csv and mcp:
            raise ValueError("MCP 查询仅支持 MySQL")
        self.mcp = mcp
        if csv and retrieval != "full":
            raise ValueError("CSV 模式不能同时使用检索")
        self.retrieval = retrieval
        self.retriever = None
        self.csv = csv
        self.verbose = verbose
        self.llm = llm or LLMClient()
        if csv:
            from datapilot.tools.schemas import TOOLS

            self.tools = TOOLS
            self.system_prompt = (
                "你是 DataPilot，使用 CSV 样例。结合历史理解追问。销售数据只使用"
                "工具或历史工具结果，金额单位为元。工具无法回答时请说明。"
            )
        else:
            self.schema = schema or reflect_schema()
            self.tools = [SQL_TOOL]
            self.system_prompt = sql_prompt(self.schema)
            if retrieval != "full":
                self.retriever = retriever or Retriever(self.schema)
        self.clear_memory()
        self.graph = build_graph(self)

    def clear_memory(self):
        self.messages = [{"role": "system", "content": self.system_prompt}]
        self.turn = Turn()

    def _execute(self, name, raw_args):
        args = json.loads(raw_args)
        if not isinstance(args, dict):
            raise ValueError("参数须为 JSON 对象")
        if self.csv:
            from datapilot.tools.registry import execute_tool

            return execute_tool(name, args)
        if name != "query_sales" or set(args) != {"sql"}:
            raise ValueError("仅允许 query_sales，参数为 sql")
        if self.mcp:
            from datapilot.mcp_client import query

            return query(args["sql"])
        return execute_query(args["sql"], self.schema)

    def retrieve(self, messages):
        question = messages[-1]["content"]
        prior = [m["content"] for m in messages if m["role"] == "user"][:-1]
        if prior and (len(question) < 8 or question.startswith(("那", "它", "这", "再"))):
            question = prior[-1] + " " + question
        subset, knowledge, hits = self.retriever.context(question, self.retrieval)
        prompt = sql_prompt(subset, knowledge) if knowledge else self.system_prompt
        if self.verbose:
            print("命中知识：", hits, "选表：", list(subset.columns))

        return prompt, hits

    def run(self, user_input: str) -> str:
        messages = self.messages + [{"role": "user", "content": user_input}]
        indices = [i for i, m in enumerate(messages) if m["role"] == "user"]
        if len(indices) > self.max_history_turns:
            messages = [messages[0], *messages[indices[-self.max_history_turns]:]]
        result = self.graph.invoke(
            {"messages": messages, "turn": Turn(), "answer": "", "failed": False},
            {"recursion_limit": 3 * self.max_steps + 4},
        )
        self.messages, self.turn = result["messages"], result["turn"]
        return result["answer"]


def main():
    parser = argparse.ArgumentParser(description="DataPilot 数据分析助手")
    parser.add_argument("--mcp", action="store_true", help="通过本机 MCP stdio 执行查询")
    parser.add_argument("--csv", action="store_true", help="仅使用教学 CSV，默认使用只读 MySQL")
    parser.add_argument("--rag", choices=("full", *MODES), default="full",
                        help="full 保留全量提示词，其他模式按问题检索")
    parser.add_argument("question", nargs="?", help="可选，回答一个问题后退出")
    args = parser.parse_args()
    try:
        agent = DataPilotAgent(csv=args.csv, retrieval=args.rag, mcp=args.mcp)
        print("数据源：", "CSV" if args.csv else "MySQL / datapilot_reader")
        if args.question:
            print(agent.run(args.question))
            return
        print("输入 clear 清空记忆，exit 退出")
        while True:
            question = input("\n用户：").strip()
            if question.lower() == "exit":
                break
            if question.lower() == "clear":
                agent.clear_memory()
                print("对话记忆已清空")
            elif question:
                print("\nAgent：", agent.run(question))
    except (EOFError, KeyboardInterrupt):
        print()
    except (APIError, SQLAlchemyError, ValueError) as exc:
        raise SystemExit(f"{type(exc).__name__}：请检查模型配置、数据库连接和只读账号。") from None


if __name__ == "__main__":
    main()
