import unittest

from datapilot.database.guard import QueryError, compile_query
from datapilot.database.reader import TABLES, verify_grants
from datapilot.database.schema import Schema

SCHEMA = Schema({
    "orders": {"order_id": "BIGINT", "status": "VARCHAR", "region": "VARCHAR"},
    "order_items": {"order_id": "BIGINT", "unit_price": "DECIMAL", "quantity": "INT"},
}, {}, [("order_items.order_id", "orders.order_id")])


class GuardTest(unittest.TestCase):
    def test_aggregate(self):
        sql = compile_query("""
            SELECT o.region, SUM(i.unit_price * i.quantity) AS sales
            FROM orders o JOIN order_items i ON o.order_id=i.order_id
            WHERE o.status='paid' GROUP BY o.region ORDER BY sales DESC LIMIT 5;
        """, SCHEMA)
        self.assertTrue(sql.endswith("LIMIT 5"))
        self.assertTrue(compile_query("SELECT COUNT(*) FROM orders", SCHEMA).endswith("LIMIT 101"))

    def test_rejected(self):
        for sql in [
            "", "DELETE FROM orders", "SELECT * FROM orders",
            "SELECT COUNT(*) FROM orders; SELECT 1",
            "SELECT COUNT(*) FROM other.orders", "SELECT COUNT(*) FROM mysql.user",
            "SELECT COUNT(*) FROM orders FOR UPDATE", "SELECT COUNT(*) FROM orders LIMIT 200",
            "SELECT COUNT(*) FROM orders /* comment */", "SELECT COUNT(*) FROM orders WHERE SLEEP(1)",
            "SELECT COUNT(*) FROM orders JOIN order_items ON 1=1",
            "SELECT COUNT(*) FROM orders o JOIN order_items i ON o.order_id=i.quantity",
            "SELECT COUNT(*) FROM orders, order_items",
            "SELECT COUNT(missing) FROM orders", "SELECT SUM(o.missing) FROM orders o",
            "SELECT COUNT(*) FROM orders UNION SELECT COUNT(*) FROM orders",
            "SELECT COUNT(*) FROM orders WHERE order_id IN (SELECT order_id FROM orders)",
            "SELECT COUNT(*) INTO OUTFILE 'report' FROM orders",
            "SELECT COUNT(*), @var FROM orders", "SELECT LOAD_FILE('x'),COUNT(*) FROM orders",
        ]:
            with self.subTest(sql=sql), self.assertRaises(QueryError):
                compile_query(sql, SCHEMA)

    def test_grants(self):
        grants = ["GRANT USAGE ON *.* TO datapilot_reader@%"] + [
            f"GRANT SELECT ON datapilot.{t} TO datapilot_reader@%" for t in TABLES
        ]
        verify_grants(grants)
        for invalid in (grants[:-1], grants + ["GRANT INSERT ON datapilot.orders TO datapilot_reader@%"]):
            with self.assertRaises(ValueError):
                verify_grants(invalid)
