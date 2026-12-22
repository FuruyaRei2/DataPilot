"""The analytics path has no fallback to the import connection."""

import os
from functools import lru_cache

from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Engine

from datapilot.config import Config

READER = "datapilot_reader"
DATABASE = "datapilot"
TABLES = ("orders", "order_items", "products", "users")


def verify_grants(grants: list[str]) -> None:
    """Reject a misconfigured reader, including extra privileges or roles."""
    expected = {"GRANT USAGE ON *.*"} | {
        f"GRANT SELECT ON {DATABASE}.{table}" for table in TABLES
    }
    granted = set()
    for grant in grants:
        scope, _, target = grant.replace("`", "").partition(" TO ")
        if target != f"{READER}@%":
            raise ValueError("只读账号或授权范围异常")
        granted.add(scope)
    if granted != expected:
        raise ValueError("只读账号应仅持有四张业务表的 SELECT 权限")


@lru_cache(maxsize=1)
def reader_engine() -> Engine:
    password = os.getenv("MYSQL_READER_PASSWORD")
    if not password or Config.MYSQL_DATABASE != DATABASE:
        raise ValueError("请检查 MYSQL_DATABASE 并运行 uv run python scripts/setup_reader.py")

    engine = create_engine(
        URL.create("mysql+pymysql", username=READER, password=password,
                   host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
                   database=DATABASE, query={"charset": "utf8mb4"}),
        pool_size=3, max_overflow=2, pool_pre_ping=True, pool_timeout=5,
        connect_args={"connect_timeout": 5, "read_timeout": 8},
        hide_parameters=True,
    )

    @event.listens_for(engine, "checkout")
    def configure(dbapi_conn, _record, _proxy):
        with dbapi_conn.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute("SET SESSION max_execution_time = 3000")
            cursor.execute("SHOW GRANTS")
            verify_grants([row[0] for row in cursor.fetchall()])

    return engine
