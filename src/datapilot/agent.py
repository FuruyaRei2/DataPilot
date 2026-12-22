import argparse
import json
from dataclasses import dataclass, field

from openai import APIError
from sqlalchemy.exc import SQLAlchemyError

from datapilot.database.executor import execute_query
from datapilot.database.schema import Schema, reflect_schema
from datapilot.llm import LLMClient
from datapilot.retrieval.search import MODES, Retriever
from datapilot.tools.sql import SQL_TOOL, sql_prompt


@dataclass
class Turn:
    """本次问答的工具轨迹，供 CLI 和评测读取。"""
    results: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    calls: int = 0
    model_steps: int = 0


class DataPilotAgent:
    max_history_turns = 5
    max_steps = 5
    max_sql_attempts = 3

    def __init__(self, *, csv=False, llm=None, schema: Schema | None = None, verbose=True,
                 retrieval="full", retriever=None):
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

    def clear_memory(self):
        self.messages = [{"role": "system", "content": self.system_prompt}]
        self.turn = Turn()

    def _trim_memory(self):
        indices = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
        if len(indices) > self.max_history_turns:
            self.messages = [self.messages[0], *self.messages[indices[-self.max_history_turns]:]]

    def _execute(self, name, raw_args):
        args = json.loads(raw_args)
        if not isinstance(args, dict):
            raise ValueError("参数须为 JSON 对象")
        if self.csv:
            from datapilot.tools.registry import execute_tool

            return execute_tool(name, args)
        if name != "query_sales" or set(args) != {"sql"}:
            raise ValueError("仅允许 query_sales，参数为 sql")
        return execute_query(args["sql"], self.schema)

    def _retrieve(self, question):
        prior = [m["content"] for m in self.messages if m["role"] == "user"][:-1]
        if prior and (len(question) < 8 or question.startswith(("那", "它", "这", "再"))):
            question = prior[-1] + " " + question
        subset, knowledge, hits = self.retriever.context(question, self.retrieval)
        prompt = sql_prompt(subset, knowledge) if knowledge else self.system_prompt
        self.messages[0] = {"role": "system", "content": prompt}
        if self.verbose:
            print("命中知识：", hits, "选表：", list(subset.columns))

    def run(self, user_input: str) -> str:
        # 失败的请求不应留下未配对的 tool_calls 或挤掉上一轮历史。
        previous = self.messages.copy()
        self.turn = Turn()
        self.messages.append({"role": "user", "content": user_input})
        self._trim_memory()
        try:
            if self.retriever:
                self._retrieve(user_input)
            return self._loop()
        except Exception:
            self.messages = previous
            raise

    def _loop(self) -> str:
        for _ in range(self.max_steps):
            self.turn.model_steps += 1
            msg = self.llm.chat_with_tools(messages=self.messages, tools=self.tools)
            if not msg.tool_calls:
                answer = msg.content or "未获得有效回答。"
                if self.turn.errors and not self.turn.results:
                    answer = "查询未成功，无法确认结果。" + self.turn.errors[-1]
                self.messages.append({"role": "assistant", "content": answer})
                return answer

            self.messages.append({
                "role": "assistant", "content": msg.content,
                "tool_calls": [call.model_dump(include={"id", "type", "function"}) for call in msg.tool_calls],
            })
            failed = False
            for call in msg.tool_calls:
                name = call.function.name
                self.turn.calls += 1
                try:
                    if not self.csv and self.turn.calls > self.max_sql_attempts:
                        raise ValueError("已达到查询次数上限")
                    result = self._execute(name, call.function.arguments)
                    self.turn.results.append(result)
                    if self.verbose:
                        print(f"工具 {name} →", result if self.csv else result["sql"])
                except (ValueError, TypeError) as exc:
                    # 不把连接错误、凭据或数据库堆栈发送给模型。
                    failed = True
                    if self.retriever:
                        self.messages[0] = {"role": "system", "content": self.system_prompt}
                    hint = str(exc)
                    self.turn.errors.append(hint)
                    result = {"error": hint, "action": "请根据表结构及错误提示修正参数后重试"}
                    if self.verbose:
                        print("工具反馈：", hint)
                self.messages.append({
                    "role": "tool", "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
            if not self.csv and failed and self.turn.calls >= self.max_sql_attempts:
                break

        answer = "已达到执行上限，请缩小问题范围。"
        self.messages.append({"role": "assistant", "content": answer})
        return answer


def main():
    parser = argparse.ArgumentParser(description="DataPilot 数据分析助手")
    parser.add_argument("--csv", action="store_true", help="仅使用教学 CSV，默认使用只读 MySQL")
    parser.add_argument("--rag", choices=("full", *MODES), default="full",
                        help="full 保留全量提示词，其他模式按问题检索")
    parser.add_argument("question", nargs="?", help="可选，回答一个问题后退出")
    args = parser.parse_args()
    try:
        agent = DataPilotAgent(csv=args.csv, retrieval=args.rag)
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
