"""Run only validated SQL, retaining monetary precision in JSON output."""

from datetime import date
from decimal import Decimal

from sqlalchemy.exc import DBAPIError

from datapilot.database.guard import MAX_ROWS, QueryError, compile_query
from datapilot.database.reader import reader_engine
from datapilot.database.schema import Schema


def json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def execute_query(sql: str, schema: Schema) -> dict:
    compiled = compile_query(sql, schema)
    try:
        with reader_engine().connect() as conn:
            # Avoid DBAPI %-interpolation of DATE_FORMAT and LIKE patterns.
            with conn.exec_driver_sql(compiled, execution_options={"no_parameters": True}) as result:
                rows = result.mappings().fetchmany(MAX_ROWS + 1)
    except DBAPIError as exc:
        code = exc.orig.args[0]
        hints = {
            1054: "未知字段，请检查表结构和别名",
            1055: "非聚合列需加入 GROUP BY",
            1064: "MySQL 语法错误",
            1140: "不能同时选择聚合值和未分组字段",
            3024: "查询超时，请简化查询或缩小日期范围",
        }
        if code in hints:
            raise QueryError(hints[code]) from exc
        raise
    return {
        "sql": compiled,
        "rows": [{key: json_value(value) for key, value in row.items()} for row in rows[:MAX_ROWS]],
        "truncated": len(rows) > MAX_ROWS,
    }
