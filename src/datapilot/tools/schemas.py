import json


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_total_sales",
            "description": "查询所有订单的总销售额，单位为元。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_sales_by_region",
            "description": "根据地区名称查询该地区的总销售额，单位为元。",
            "parameters": {
                "type": "object",
                "properties": {
                    "region": {
                        "type": "string",
                        "description": "地区名称，例如北京、上海、广州、深圳。"
                    }
                },
                "required": ["region"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_sales_by_category",
            "description": "根据商品类别查询该类别的总销售额，单位为元。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "商品类别，例如手机、电脑、耳机、平板。"
                    }
                },
                "required": ["category"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_products",
            "description": "查询销售额最高的前N个商品，按销售额降序排列，默认返回前3名。",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "需要返回的商品数量，默认为3。",
                        "minimum": 1,
                        "default": 3
                    }
                },
                "required": []
            }
        }
    }
]


if __name__ == "__main__":
    print(json.dumps(TOOLS, ensure_ascii=False, indent=4))