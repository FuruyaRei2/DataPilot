"""Check the seeded MySQL data and print reference totals without modifying it."""

from sqlalchemy import text

from datapilot.database.connection import engine


def validate(conn):
    counts = {
        table: conn.scalar(text(f"SELECT COUNT(*) FROM {table}"))
        for table in ("users", "products", "orders", "order_items")
    }
    print("行数", counts)
    if not all(counts.values()):
        raise ValueError("有空表，请检查数据导入")

    statuses = dict(conn.execute(text(
        "SELECT status, COUNT(*) FROM orders GROUP BY status"
    )).all())
    print("订单状态", statuses)
    missing = conn.scalar(text("""
        SELECT COUNT(*) FROM orders o LEFT JOIN order_items i USING (order_id)
        WHERE i.item_id IS NULL
    """))
    if missing or not statuses.get("paid"):
        raise ValueError(f"缺少明细的订单数 {missing}，或无已支付订单")

    # 用独立的订单子查询核对 JOIN 聚合，避免把明细数当作订单数。
    total = conn.scalar(text("""
        SELECT SUM(unit_price * quantity) FROM order_items
        WHERE order_id IN (SELECT order_id FROM orders WHERE status='paid')
    """))
    print(f"已支付销售额 {total:,.2f} 元")
    for label, column, sort in (
        ("地区", "o.region", "sales DESC"),
        ("月份", "DATE_FORMAT(o.order_time, '%Y-%m')", "dimension"),
    ):
        rows = conn.execute(text(f"""
            SELECT {column} AS dimension, COUNT(DISTINCT o.order_id) AS orders,
                   SUM(i.unit_price * i.quantity) AS sales
            FROM orders o JOIN order_items i ON o.order_id = i.order_id
            WHERE o.status = 'paid'
            GROUP BY dimension ORDER BY {sort}
        """)).all()
        if sum(r.sales for r in rows) != total or sum(r.orders for r in rows) != statuses["paid"]:
            raise ValueError(f"{label}汇总和全表不一致")
        print(label, "已支付订单数 销售额（元）")
        for row in rows:
            print(row.dimension, row.orders, f"{row.sales:,.2f}")


if __name__ == "__main__":
    with engine.connect() as connection:
        validate(connection)
