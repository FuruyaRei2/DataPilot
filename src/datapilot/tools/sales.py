from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_PATH = PROJECT_ROOT / "data" / "orders.csv"


def load_orders() -> pd.DataFrame:
    """读取订单数据。"""
    df = pd.read_csv(DATA_PATH)
    return df

def _calculate_sales(orders: pd.DataFrame) -> float:
    """计算传入订单数据的总销售额。"""

    sales = orders["price"] * orders["quantity"]

    return float(sales.sum())

def get_total_sales() -> float:
    """计算所有订单的总销售额。"""

    orders = load_orders()

    return _calculate_sales(orders)

def get_sales_by_category(category: str) -> float:
    """根据商品类别查询销售额，单位为元。"""

    orders = load_orders()

    filtered_orders = orders[orders["category"] == category]

    if filtered_orders.empty:
            raise ValueError(f"未找到产品为 {category} 的订单数据")
    

    return _calculate_sales(filtered_orders)


def get_sales_by_region(region: str) -> float:
    """根据地区查询销售额，单位为元。"""

    orders = load_orders()

    filtered_orders = orders[orders["region"] == region]

    if filtered_orders.empty:
        raise ValueError(f"未找到地区为 {region} 的订单数据")

    return _calculate_sales(filtered_orders)

def get_top_products(limit: int = 3) -> dict[str, float]:
    """查询销售额最高的前 limit 个商品。"""

    if type(limit) is not int or limit <= 0:
        raise ValueError("limit 必须为正整数")

    orders = load_orders()

    orders["sales"] = orders["price"] * orders["quantity"]

    product_sales = orders.groupby("product")["sales"].sum()

    sorted_sales = product_sales.sort_values(ascending=False)

    top_products = sorted_sales.head(limit)

    return top_products.astype(float).to_dict()

if __name__ == "__main__":
    print(get_top_products())
    print(get_top_products(2))
    print(get_top_products(1))