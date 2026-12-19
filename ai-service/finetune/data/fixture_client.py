"""基于 fixture 的电商服务客户端。

返回结构与线上 `ecommerce-service` 保持一致（已用真实 `agent_tool_calls` 结果比对）：
`{"success": bool, "code": str, "message": str, "data": ...}`。

数据生成和离线评测都走这里，保证训练样本里的工具结果彼此自洽，且不依赖线上服务。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parent / "fixture"

STATUS_MAP = {
    "PENDING_PAYMENT": "pending_payment",
    "PAID": "pending_shipment",
    "SHIPPED": "shipped",
    "DELIVERED": "delivered",
    "COMPLETED": "completed",
    "CANCELLED": "cancelled",
}

LOGISTICS_STATUS_MAP = {
    "IN_TRANSIT": "in_transit",
    "DELIVERED": "delivered",
}


def _ok(data: Any, message: str, code: str = "OK") -> dict[str, Any]:
    return {"success": True, "code": code, "message": message, "data": data}


def _fail(message: str) -> dict[str, Any]:
    return {"success": False, "code": "TOOL_CALL_FAILED", "message": message, "data": None}


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _order_payload(order: dict[str, Any]) -> dict[str, Any]:
    """把 fixture 订单转换为线上接口的字段形态。"""
    return {
        "id": order["id"],
        "user_id": order["user_id"],
        "status": STATUS_MAP.get(order["status"], order["status"].lower()),
        "status_label": order["status_label"],
        "total_amount": order["total_amount"],
        "address": order["address"],
        "created_at": order["created_at"],
        "items": order["items"],
    }


def _match_score(query: str, product: dict[str, Any]) -> int:
    """用最长公共子串粗粒度计算商品匹配度，够用且不依赖分词。"""
    text = f"{product['name']} {product['category']} {product['description']}"
    best = 0
    for start in range(len(query)):
        length = 0
        while start + length < len(query) and query[start:start + length + 1] in text:
            length += 1
        best = max(best, length)
    return best


class FixtureEcommerceClient:
    """读取本地合成世界，模拟 EcommerceClient 的只读接口。"""

    def __init__(self, user_id: str):
        self.user_id = user_id
        self.products = _load("products.json")
        self.orders = _load("orders.json")
        self.logistics = _load("logistics.json")
        self.after_sales = _load("after_sales.json")

    def get(self, resource_path: str, query_params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = query_params or {}
        path = resource_path.split("?")[0].rstrip("/")

        if path == "/products":
            query = str(params.get("query", "")).strip()
            matched = [product for product in self.products if _match_score(query, product) >= 2]
            matched.sort(key=lambda product: _match_score(query, product), reverse=True)
            if not matched:
                return _ok([], "未找到匹配商品")
            return _ok(matched[:5], f"找到 {len(matched)} 个商品")

        if path.startswith("/products/"):
            product_id = path.rsplit("/", 1)[-1]
            product = next((item for item in self.products if item["id"] == product_id), None)
            if product is None:
                return _fail(f"商品 {product_id} 不存在")
            return _ok(product, "商品查询成功")

        if path == "/orders":
            orders = [order for order in self.orders if order["user_id"] == self.user_id]
            orders.sort(key=lambda order: order["created_at"], reverse=True)
            if not orders:
                return _ok([], "暂无订单")
            return _ok([_order_payload(order) for order in orders], f"找到 {len(orders)} 个订单")

        if path.startswith("/orders/"):
            remainder = path[len("/orders/"):]
            if remainder.endswith("/logistics"):
                order_id = remainder[: -len("/logistics")]
                return self._logistics(order_id)

            order = next(
                (item for item in self.orders if item["id"] == remainder and item["user_id"] == self.user_id),
                None,
            )
            if order is None:
                return _fail(f"订单 {remainder} 不存在")
            return _ok(_order_payload(order), "订单查询成功")

        if path == "/after-sales":
            order_id = params.get("order_id")
            records = [item for item in self.after_sales if item["user_id"] == self.user_id]
            if order_id:
                records = [item for item in records if item["order_id"] == order_id]
            if not records:
                return _ok([], "找到 0 条售后记录")
            return _ok(records, f"找到 {len(records)} 条售后记录")

        return _fail(f"不支持的 fixture 路径：{resource_path}")

    def _logistics(self, order_id: str) -> dict[str, Any]:
        record = next((item for item in self.logistics if item["order_id"] == order_id), None)
        if record is None:
            return _fail(f"订单 {order_id} 暂无物流信息")
        events = record["traces"]
        return _ok(
            {
                "order_id": order_id,
                "company": record["carrier"],
                "tracking_number": record["tracking_no"],
                "status": LOGISTICS_STATUS_MAP.get(record["status"], record["status"].lower()),
                "latest_event": events[-1]["description"] if events else "",
                "events": events,
            },
            "物流查询成功",
        )

    async def get_json(self, resource_path: str, query_params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.get(resource_path, query_params)
