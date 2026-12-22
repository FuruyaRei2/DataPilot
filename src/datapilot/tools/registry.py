from typing import Any

from datapilot.tools.sales import (
    get_total_sales,
    get_sales_by_category,
    get_sales_by_region,
    get_top_products,
)


TOOL_REGISTRY = {
    "get_total_sales": get_total_sales,
    "get_sales_by_category": get_sales_by_category,
    "get_sales_by_region": get_sales_by_region,
    "get_top_products": get_top_products,
}


def execute_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """根据工具名称和参数执行对应的工具函数。"""

    if tool_name not in TOOL_REGISTRY:
        raise ValueError(f"未知工具：{tool_name}")

    if not isinstance(arguments, dict):
        raise TypeError("工具参数必须为字典")

    func = TOOL_REGISTRY[tool_name]

    return func(**arguments)


if __name__ == "__main__":
    print(execute_tool("get_total_sales", {}))

    print(execute_tool(
        "get_sales_by_region",
        {"region": "北京"}
    ))

    print(execute_tool(
        "get_sales_by_category",
        {"category": "手机"}
    ))

    print(execute_tool(
        "get_top_products",
        {"limit": 2}
    ))