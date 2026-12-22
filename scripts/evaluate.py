"""Compare analytics results to independent reference queries on the same DB."""

import argparse
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from time import perf_counter

from openai import APIError
from openai.types.chat import ChatCompletionMessage
from sqlalchemy import text

from datapilot.agent import DataPilotAgent
from datapilot.database.reader import reader_engine
from datapilot.database.schema import reflect_schema
from datapilot.llm import LLMClient


@dataclass(frozen=True)
class Case:
    question: str
    reference: str
    replay: str


# Only the question is given to the live model. The reference is trusted, fixed
# SQL. Replay SQL goes through exactly the same guard as generated SQL.
CASES = (
    Case("全部状态一共有多少笔订单？只返回订单数。",
         "SELECT COUNT(DISTINCT order_id) FROM orders",
         "SELECT COUNT(*) AS n FROM orders"),
    Case("各订单状态占所有订单的百分比？只返回状态、百分比（0到100，保留两位小数），按状态升序。",
         """SELECT status, ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM orders),2)
            FROM orders GROUP BY status ORDER BY status""",
         """SELECT status, ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct
            FROM orders GROUP BY status ORDER BY status"""),
    Case("总销售额是多少？只返回金额，单位元。",
         """SELECT SUM(unit_price*quantity) FROM order_items WHERE order_id IN
            (SELECT order_id FROM orders WHERE status='paid')""",
         """SELECT SUM(i.unit_price*i.quantity) AS sales FROM orders o
            JOIN order_items i ON i.order_id=o.order_id WHERE o.status='paid'"""),
    Case("销售额最高的是哪个地区？只返回地区和销售额（元），只要第一名。",
         """SELECT region, SUM(s) FROM orders JOIN
            (SELECT order_id, SUM(unit_price*quantity) s FROM order_items GROUP BY order_id) t
            USING(order_id) WHERE status='paid' GROUP BY region ORDER BY 2 DESC, 1 LIMIT 1""",
         """SELECT o.region, SUM(i.unit_price*i.quantity) AS sales FROM orders o
            JOIN order_items i ON i.order_id=o.order_id WHERE o.status='paid'
            GROUP BY o.region ORDER BY sales DESC LIMIT 1"""),
    Case("逐月统计销售额。仅返回月份（YYYY-MM）和销售额（元），按月份升序。",
         """SELECT LEFT(CAST(order_time AS CHAR),7) m, SUM(unit_price*quantity)
            FROM order_items JOIN orders USING(order_id) WHERE status='paid' GROUP BY m ORDER BY m""",
         """SELECT DATE_FORMAT(o.order_time,'%Y-%m') AS m, SUM(i.unit_price*i.quantity) AS sales
            FROM orders o JOIN order_items i ON o.order_id=i.order_id WHERE o.status='paid'
            GROUP BY m ORDER BY m"""),
    Case("销售额排名前10的商品是什么？只返回商品名称和销售额（元），按销售额降序。",
         """SELECT p.product_name, t.s FROM products p JOIN
            (SELECT product_id, SUM(unit_price*quantity) s FROM order_items WHERE order_id IN
             (SELECT order_id FROM orders WHERE status='paid') GROUP BY product_id) t
            USING(product_id) ORDER BY t.s DESC, p.product_id LIMIT 10""",
         """SELECT p.product_name, SUM(i.unit_price*i.quantity) AS sales FROM orders o
            JOIN order_items i ON o.order_id=i.order_id JOIN products p ON i.product_id=p.product_id
            WHERE o.status='paid' GROUP BY p.product_id,p.product_name
            ORDER BY sales DESC,p.product_id LIMIT 10"""),
)


def extended_cases():
    """100 regression cases for the fixed 2026 fixture, including the six base cases."""
    cases = list(CASES)
    for city in ("北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "西安", "重庆"):
        for status, label in (("paid", "已支付"), ("cancelled", "已取消"),
                              ("pending", "待付款"), ("refunded", "已退款")):
            cases.append(Case(
                f"{city}的{label}订单共有多少笔？只返回数量。",
                f"SELECT COUNT(DISTINCT order_id) FROM orders WHERE region='{city}' AND status='{status}'",
                f"SELECT COUNT(*) AS n FROM orders WHERE status='{status}' AND region='{city}'",
            ))
        for metric, expr in (("销售额", "unit_price*quantity"), ("销量（件数）", "quantity"),
                             ("购买人数", "buyers")):
            ref = f"SELECT SUM({expr}) FROM order_items WHERE order_id IN (SELECT order_id FROM orders WHERE region='{city}' AND status='paid')"
            field = f"SUM({expr})"
            if expr == "buyers":
                ref = f"SELECT COUNT(DISTINCT user_id) FROM orders WHERE status='paid' AND region='{city}'"
                field = "COUNT(DISTINCT o.user_id)"
            cases.append(Case(
                f"{city}已支付订单的{metric}是多少？只返回数字。",
                ref,
                f"""SELECT {field} AS value FROM orders o JOIN order_items i ON i.order_id=o.order_id
                    WHERE o.region='{city}' AND o.status='paid'""",
            ))
    for month in range(1, 13):
        start = f"2026-{month:02d}-01"
        end = f"2026-{month+1:02d}-01" if month < 12 else "2027-01-01"
        for metric, field in (("销售额", "SUM(i.unit_price*i.quantity)"),
                              ("已支付订单数", "COUNT(DISTINCT o.order_id)")):
            ref = f"SELECT order_id FROM orders WHERE YEAR(order_time)=2026 AND MONTH(order_time)={month} AND status='paid'"
            reference = (f"SELECT SUM(unit_price*quantity) FROM order_items WHERE order_id IN ({ref})"
                         if metric == "销售额" else f"SELECT COUNT(*) FROM ({ref}) AS selected")
            cases.append(Case(
                f"2026年{month}月的{metric}是多少？只返回数字。",
                reference,
                f"""SELECT {field} AS value FROM orders o JOIN order_items i ON o.order_id=i.order_id
                    WHERE o.status='paid' AND o.order_time>='{start}' AND o.order_time<'{end}'""",
            ))
    return cases


class Replay:
    """Exercise tool calls locally. Inject a missing column to verify recovery."""

    def __init__(self, case):
        self.queries = iter((["SELECT COUNT(no_such_column) FROM orders"] if case is CASES[0] else [])
                            + [case.replay])

    def chat_with_tools(self, messages, tools):
        sql = next(self.queries, None)
        if sql is None:
            return ChatCompletionMessage(role="assistant", content="回放结束")
        return ChatCompletionMessage(role="assistant", tool_calls=[{
            "id": f"call_{len(messages)}", "type": "function",
            "function": {"name": "query_sales", "arguments": json.dumps({"sql": sql})},
        }])


def normalize(rows):
    def scalar(v):
        try:
            return Decimal(str(v))
        except InvalidOperation:
            return v
    return [tuple(scalar(v) for v in row) for row in rows]


def evaluate(live: bool, mode="full", extended=False):
    cases = extended_cases() if extended else CASES
    schema = reflect_schema()
    from datapilot.retrieval.search import Retriever
    retriever = Retriever(schema) if mode != "full" else None
    llm = LLMClient() if live else None
    print("提示词模式", mode)
    print("真实模型执行结果评测" if live else "本地回放（不衡量模型准确率）")
    passed = executed = corrected = 0
    start = perf_counter()
    for i, case in enumerate(cases, 1):
        with reader_engine().connect() as conn:
            expected = normalize(conn.execute(text(case.reference)).all())
        agent = DataPilotAgent(llm=llm or Replay(case), schema=schema, verbose=False,
                               retrieval=mode, retriever=retriever)
        then = perf_counter()
        try:
            agent.run(case.question)
        except APIError as exc:
            print(f"Q{i} API 请求失败 {type(exc).__name__} HTTP {getattr(exc, 'status_code', '-')}")
            if i == 1:
                break
            continue
        turn = agent.turn
        result = turn.results[-1] if turn.results else None
        executed += int(bool(result))
        match = bool(result and not result["truncated"] and
                     normalize(r.values() for r in result["rows"]) == expected)
        passed += int(match)
        corrected += int(match and bool(turn.errors))
        print(f"Q{i} {'PASS' if match else 'FAIL'} {perf_counter()-then:.2f}s "
              f"模型轮数={turn.model_steps} 工具请求={turn.calls} 错误={len(turn.errors)}")
        if not match:
            print("最后一次执行：", result["sql"] if result else "无有效 SQL", turn.errors)
    n = len(cases)
    print(f"执行成功 {executed}/{n} 结果匹配 {passed}/{n} 纠错后匹配 {corrected} "
          f"总耗时 {perf_counter()-start:.2f}s")
    if llm:
        print(f"输入 {llm.prompt_tokens} tokens，输出 {llm.completion_tokens} tokens")
    return passed == n


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="向配置的模型发送表结构、问题及工具结果，消耗 API 额度")
    from datapilot.retrieval.search import MODES
    parser.add_argument("--rag", choices=("full", *MODES), default="full")
    parser.add_argument("--extended", action="store_true", help="扩展至 100 题，配合 --live 会增加费用")
    args = parser.parse_args()
    raise SystemExit(0 if evaluate(args.live, args.rag, args.extended) else 1)
