import random
from datetime import datetime, timedelta
from decimal import Decimal

from faker import Faker
from sqlalchemy import text

from datapilot.database.connection import engine


# ==============================
# 基础配置
# ==============================

SEED = 42

random.seed(SEED)

fake = Faker("zh_CN")
fake.seed_instance(SEED)

USER_COUNT = 1000
ORDER_COUNT = 20000

START_DATE = datetime(2026, 1, 1)
END_DATE = datetime(2027, 1, 1)

CITIES = [
    "北京",
    "上海",
    "广州",
    "深圳",
    "杭州",
    "成都",
    "武汉",
    "南京",
    "西安",
    "重庆",
]

CITY_WEIGHTS = [
    20, 18, 12, 12, 10,
    8, 6, 5, 5, 4
]

# 商品类别及价格范围
PRODUCT_CATEGORIES = {
    "手机": (1500, 9000),
    "电脑": (3500, 15000),
    "耳机": (100, 2000),
    "平板": (1500, 7000),
    "键盘": (100, 1000),
    "鼠标": (50, 800),
    "显示器": (500, 5000),
    "智能手表": (300, 3500),
    "音响": (200, 3000),
    "充电器": (30, 300),
}

ORDER_STATUSES = [
    "paid",
    "cancelled",
    "refunded",
    "pending",
]

STATUS_WEIGHTS = [82, 8, 7, 3]


# ==============================
# 生成用户数据
# ==============================

def generate_users() -> list[dict]:
    """生成模拟用户。"""

    users = []

    for user_id in range(1, USER_COUNT + 1):

        city = random.choices(
            CITIES,
            weights=CITY_WEIGHTS,
            k=1,
        )[0]

        users.append({
            "user_id": user_id,
            "username": fake.name(),
            "city": city,
            "created_at": START_DATE - timedelta(
                days=random.randint(1, 365)
            ),
        })

    return users


# ==============================
# 生成商品数据
# ==============================

def generate_products() -> list[dict]:
    """生成100个模拟商品。"""

    products = []

    product_id = 1

    for category, price_range in PRODUCT_CATEGORIES.items():

        min_price, max_price = price_range

        for i in range(1, 11):

            price = random.randint(min_price, max_price)

            products.append({
                "product_id": product_id,
                "product_name": f"{category}-{i:02d}",
                "category": category,
                "price": Decimal(price),
                "created_at": START_DATE - timedelta(days=30),
            })

            product_id += 1

    return products


# ==============================
# 生成订单时间
# ==============================

def generate_order_time() -> datetime:
    """生成订单时间，模拟促销期间的订单增长。"""

    probability = random.random()

    if probability < 0.08:
        # 双十一促销
        start = datetime(2026, 11, 9)
        seconds = random.randrange(5 * 86400)

    elif probability < 0.13:
        # 618促销
        start = datetime(2026, 6, 16)
        seconds = random.randrange(5 * 86400)

    else:
        # 全年普通订单
        start = START_DATE
        seconds = random.randrange(
            int((END_DATE - START_DATE).total_seconds())
        )

    return start + timedelta(seconds=seconds)


# ==============================
# 生成订单及订单明细
# ==============================

def generate_orders(
    users: list[dict],
    products: list[dict],
) -> tuple[list[dict], list[dict]]:
    """生成订单和对应的商品明细。"""

    orders = []
    order_items = []

    item_id = 1

    # 每种商品的受欢迎程度不同
    product_weights = [
        random.randint(1, 10)
        for _ in products
    ]

    for order_id in range(1, ORDER_COUNT + 1):

        user = random.choice(users)

        order_time = generate_order_time()

        status = random.choices(
            ORDER_STATUSES,
            weights=STATUS_WEIGHTS,
            k=1,
        )[0]

        orders.append({
            "order_id": order_id,
            "user_id": user["user_id"],
            "order_time": order_time,
            "region": user["city"],
            "status": status,
        })

        # 每个订单购买1至3种商品
        item_count = random.randint(1, 3)

        selected_products = {}

        while len(selected_products) < item_count:

            product = random.choices(
                products,
                weights=product_weights,
                k=1,
            )[0]

            selected_products[product["product_id"]] = product

        for product in selected_products.values():

            quantity = random.choices(
                [1, 2, 3],
                weights=[75, 20, 5],
                k=1,
            )[0]

            discount = Decimal(
                random.choice(["1.00", "0.95", "0.90", "0.85"])
            )

            unit_price = (
                product["price"] * discount
            ).quantize(Decimal("0.01"))

            order_items.append({
                "item_id": item_id,
                "order_id": order_id,
                "product_id": product["product_id"],
                "quantity": quantity,
                "unit_price": unit_price,
            })

            item_id += 1

    return orders, order_items


# ==============================
# 批量写入数据库
# ==============================

def insert_data():
    """生成并写入模拟数据。"""

    print("正在生成用户数据...")
    users = generate_users()

    print("正在生成商品数据...")
    products = generate_products()

    print("正在生成订单数据...")
    orders, order_items = generate_orders(users, products)

    print("数据生成完成，准备写入数据库...")

    with engine.begin() as conn:

        # 防止重复导入
        for table in ("users", "products", "orders", "order_items"):

            count = conn.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()

            if count > 0:
                raise ValueError(
                    f"{table} 表已有数据，已停止导入，避免重复写入。"
                )

        # 插入用户
        conn.execute(
            text("""
                INSERT INTO users
                    (user_id, username, city, created_at)
                VALUES
                    (:user_id, :username, :city, :created_at)
            """),
            users,
        )

        print(f"已写入 {len(users)} 条用户数据")

        # 插入商品
        conn.execute(
            text("""
                INSERT INTO products
                    (product_id, product_name, category,
                     price, created_at)
                VALUES
                    (:product_id, :product_name, :category,
                     :price, :created_at)
            """),
            products,
        )

        print(f"已写入 {len(products)} 条商品数据")

        # 插入订单
        conn.execute(
            text("""
                INSERT INTO orders
                    (order_id, user_id, order_time, region, status)
                VALUES
                    (:order_id, :user_id, :order_time,
                     :region, :status)
            """),
            orders,
        )

        print(f"已写入 {len(orders)} 条订单数据")

        # 插入订单明细
        conn.execute(
            text("""
                INSERT INTO order_items
                    (item_id, order_id, product_id,
                     quantity, unit_price)
                VALUES
                    (:item_id, :order_id, :product_id,
                     :quantity, :unit_price)
            """),
            order_items,
        )

        print(f"已写入 {len(order_items)} 条订单明细")

    print("全部数据已成功提交至 MySQL！")


if __name__ == "__main__":
    insert_data()