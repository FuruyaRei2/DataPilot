"""Compile a small, read-only subset of MySQL for sales analytics."""

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.optimizer.qualify import qualify

from datapilot.database.schema import Schema

MAX_ROWS = 100
# Positive list: statements, file operations, variables, arbitrary functions,
# hints, locks, nested SELECTs and set operations are deliberately unsupported.
ALLOWED = frozenset("""
    select from table tablealias identifier column alias distinct star literal
    join where group having order ordered limit paren null boolean
    eq neq gt gte lt lte between is in like not and or
    add sub mul div neg count sum avg max min round coalesce nullif case if
    year quarter month day date timetostr tsordstodate tsordstotimestamp window
""".split())


class QueryError(ValueError):
    """A safe, actionable hint that can be returned to the generator."""


def _check_shape(tree: exp.Expression, schema: Schema) -> None:
    if not isinstance(tree, exp.Select) or not tree.args.get("from_"):
        raise QueryError("只允许一条含 FROM 的 SELECT")
    if any(v and k not in {"expressions", "distinct", "from_", "joins", "where",
                           "group", "having", "order", "limit"} for k, v in tree.args.items()):
        raise QueryError("不支持该 SELECT 修饰符")
    if not any(isinstance(n, exp.AggFunc) for col in tree.selects for n in col.walk()):
        raise QueryError("请返回聚合指标，不返回原始明细")
    for node in tree.walk():
        if node.key not in ALLOWED or node.comments or (node is not tree and isinstance(node, exp.Select)):
            raise QueryError("仅允许单层聚合查询及基础统计和日期函数")
        if isinstance(node, exp.Identifier) and not re.fullmatch(r"[\w]+", node.name):
            raise QueryError("标识符仅允许字母、数字、汉字及下划线")
        if isinstance(node, exp.Table) and (
            node.db or node.catalog or node.name not in schema.columns
        ):
            raise QueryError("请只用提供的业务表，不加库名前缀")
        if isinstance(node, exp.Column) and (node.db or node.catalog):
            raise QueryError("字段不能带库名")
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            raise QueryError("星号只能用于 COUNT(*)")


def _check_joins(tree: exp.Select, schema: Schema) -> None:
    root = tree.args["from_"].this
    if not isinstance(root, exp.Table):
        raise QueryError("FROM 必须引用业务表")
    tables = {root.alias_or_name: root.name}
    edges = {frozenset(pair) for pair in schema.foreign_keys}
    for join in tree.args.get("joins", []):
        table, on = join.this, join.args.get("on")
        if (not isinstance(table, exp.Table) or table.name in tables.values()
                or table.alias_or_name in tables or join.kind not in ("", "INNER")
                or join.side not in ("", "LEFT") or not isinstance(on, exp.EQ)):
            raise QueryError("仅支持不同表之间显式外键等值 JOIN 或 LEFT JOIN")
        tables[table.alias_or_name] = table.name
        columns = (on.left, on.right)
        if not all(isinstance(c, exp.Column) and c.table in tables for c in columns):
            raise QueryError("ON 两侧须写成 表别名.字段")
        pair = frozenset(f"{tables[c.table]}.{c.name}" for c in columns)
        if table.alias_or_name not in {c.table for c in columns} or pair not in edges:
            raise QueryError("JOIN 条件必须沿已提供的外键关联新表")


def compile_query(sql: str, schema: Schema) -> str:
    """Validate, resolve columns, and emit a bounded query from the AST only."""
    if not isinstance(sql, str) or len(sql) > 4096:
        raise QueryError("SQL 必须为 4096 字符以内的字符串")
    sql = sql.strip().removesuffix(";")
    if any(token in sql for token in (";", "--", "#", "/*", "*/", "\\", "\x00", "@")):
        raise QueryError("不允许多语句、注释、转义或变量")
    try:
        statements = sqlglot.parse(sql, read="mysql")
        if len(statements) != 1 or statements[0] is None:
            raise QueryError("需要一条查询")
        tree = statements[0]
        _check_shape(tree, schema)
        _check_joins(tree, schema)
        limit = tree.args.get("limit")
        if limit is not None:
            size = limit.expression
            if not isinstance(size, exp.Literal) or not size.is_int or not 1 <= int(size.this) <= MAX_ROWS:
                raise QueryError(f"LIMIT 必须是 1 到 {MAX_ROWS} 的整数")
        else:
            tree = tree.limit(MAX_ROWS + 1)  # extra row detects truncation
        tree = qualify(tree, dialect="mysql", schema=schema.columns)
        _check_shape(tree, schema)
        if len(set(tree.named_selects)) != len(tree.selects):
            raise QueryError("请使用互不重复的结果列别名")
        return tree.sql(dialect="mysql", unsupported_level=ErrorLevel.RAISE)
    except (SqlglotError, RecursionError, OverflowError) as exc:
        raise QueryError("检查 MySQL 语法、字段名和字段所属表，消除歧义") from exc
