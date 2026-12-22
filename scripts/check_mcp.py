"""End-to-end stdio contract check, no model call needed."""
import asyncio

from datapilot.database.guard import QueryError
from datapilot.mcp_client import call, query


def main():
    schema = asyncio.run(call("describe_sales", {}))
    assert "order_items" in schema.content[0].text
    hits = asyncio.run(call("search_metrics", {"question": "退款率"}))
    assert "退款率" in hits.content[0].text
    result = query("SELECT COUNT(*) AS n FROM orders")
    print("MCP 订单数", result["rows"][0]["n"])
    try:
        query("SELECT * FROM orders")
    except QueryError:
        print("原始明细查询已拦截")
    else:
        raise AssertionError("未拒绝明细查询")


if __name__ == "__main__":
    main()
