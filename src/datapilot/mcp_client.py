"""Optional tool transport for the synchronous CLI."""

import asyncio
import os
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from datapilot.config import Config
from datapilot.database.guard import QueryError



async def call(name, arguments):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "datapilot.mcp_server"],
        env={"MYSQL_HOST": Config.MYSQL_HOST, "MYSQL_PORT": str(Config.MYSQL_PORT),
             "MYSQL_DATABASE": Config.MYSQL_DATABASE or "",
             "MYSQL_READER_PASSWORD": os.getenv("MYSQL_READER_PASSWORD", ""),
             "PYTHON_DOTENV_DISABLED": "1"},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        result = await session.call_tool(name, arguments)
    if result.isError:
        raise QueryError("MCP 查询失败，请检查聚合语法、表和字段")
    return result


def query(sql):
    result = asyncio.run(call("query_sales", {"sql": sql}))
    return result.structuredContent or json.loads(result.content[0].text)
