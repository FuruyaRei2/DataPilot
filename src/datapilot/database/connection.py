from sqlalchemy import URL, create_engine, text

from datapilot.config import Config


# 创建数据库连接地址
DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=Config.MYSQL_USER,
    password=Config.MYSQL_PASSWORD,
    host=Config.MYSQL_HOST,
    port=Config.MYSQL_PORT,
    database=Config.MYSQL_DATABASE,
    query={"charset": "utf8mb4"},
)


# 创建数据库引擎
engine = create_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True,
    echo=False,
)


def test_connection() -> None:
    """测试数据库连接并获取数据库基本信息。"""

    with engine.connect() as conn:

        version = conn.execute(
            text("SELECT VERSION()")
        ).scalar_one()

        database = conn.execute(
            text("SELECT DATABASE()")
        ).scalar_one()

        tables = conn.execute(
            text("SHOW TABLES")
        ).scalars().all()

        print("数据库连接成功！")
        print(f"MySQL 版本：{version}")
        print(f"当前数据库：{database}")
        print(f"数据表数量：{len(tables)}")

        print("\n数据库中的表：")

        for table in tables:
            print(f"- {table}")


if __name__ == "__main__":
    test_connection()