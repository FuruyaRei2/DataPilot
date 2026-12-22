"""Local MCP stdio interface. It uses the same read-only boundary as the agent."""

from functools import lru_cache

from mcp.server.fastmcp import FastMCP

from datapilot.database.executor import execute_query
from datapilot.database.schema import reflect_schema
from datapilot.retrieval.search import Retriever
from datapilot.tools.sql import METRICS

server = FastMCP("DataPilot", log_level="WARNING")
schema = lru_cache(maxsize=1)(reflect_schema)


@server.tool()
def describe_sales() -> str:
    """返回可查询的脱敏表结构、主外键和业务指标。"""
    return schema().describe() + "\n" + METRICS


@server.tool()
def search_metrics(question: str) -> list[str]:
    """按关键词检索指标和 SQL 示例，不返回数据库记录。"""
    index = Retriever(schema())
    return [index.texts[k] for k in index.rank(question, "bm25")[:3]]


@server.tool()
def query_sales(sql: str) -> dict[str, object]:
    """执行受限的单层 MySQL 聚合 SELECT，最多返回 100 行。"""
    return execute_query(sql, schema())


if __name__ == "__main__":
    server.run(transport="stdio")
