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

if __name__ == "__main__":
    categories = ["手机", "汽车", "电脑", "冰箱"]
    for i in categories:
        try:
            result = get_sales_by_category(i)
            print(result)
        except ValueError as e:
            print(f"查询失败：{e}")

        print("程序继续运行")