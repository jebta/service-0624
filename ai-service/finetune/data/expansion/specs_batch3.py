"""Batch 03 场景规格：A3 多意图组合（剩余 3 种，80 条）。

覆盖：
- after_sales + order：售后进度 + 订单状态
- logistics + after_sales：物流进展 + 售后进度
- product + policy：商品咨询 + 平台规则
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 400


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base_spec(index: int, subtype: str, pattern: str, user_id: str,
               *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A3_multi_intent",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": pattern,
        "source": "dataset-expansion-plan-v1/batch03",
        "user_id": user_id,
        "order_id": None,
        "product_query": None,
        "knowledge_query": None,
        "gold_intents": [],
        "gold_slots": _empty_slots(),
        "conflicts": [],
        "emotion": "calm",
        "turns": 1,
        "expected_reply_type": "ANSWER",
        "expected_tools_by_turn": [[]],
        "handoff_required": False,
        "notes": "",
        "generation_notes": "",
    }


def build_batch3(seed: int = 2028) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    logistics = _load("logistics.json")

    orders_by_id = {order["id"]: order for order in orders}
    as_order_ids = [item["order_id"] for item in after_sales]
    lg_order_ids = [item["order_id"] for item in logistics]
    rejected_ids = {item["order_id"] for item in after_sales if item["status"] == "REJECTED"}

    as_orders = [orders_by_id[order_id] for order_id in as_order_ids]
    lg_orders = [orders_by_id[order_id] for order_id in lg_order_ids]
    rejected_orders = [orders_by_id[order_id] for order_id in rejected_ids]
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    digital = [p for p in on_sale if p["category"] == "数码配件"]
    off_sale = [p for p in products if p["status"] == "OFF_SALE"]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, pattern: str, difficulty: str, order: dict[str, Any],
            overrides: dict[str, Any]) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base_spec(index, subtype, pattern, order["user_id"], difficulty=difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec.update(overrides)
        specs.append(spec)
        return spec

    # ---------- after_sales + order（30） ----------
    for offset in range(9):
        spec = add(
            "after_sales_order_explicit", "after_sales_order_explicit", "easy",
            as_orders[(offset * 2) % len(as_orders)],
            {"gold_intents": ["after_sales", "order"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_after_sales", "get_order"]]},
        )
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["notes"] = "用户同时询问售后进度和订单状态"
        spec["generation_notes"] = "同时回答售后记录和订单状态，不得只回答其中一个"

    for offset in range(13):
        spec = add(
            "after_sales_order_clarify", "after_sales_order_clarify", "medium",
            as_orders[(offset * 3 + 1) % len(as_orders)],
            {"gold_intents": ["after_sales", "order"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_orders"], ["list_after_sales", "get_order"]]},
        )
        spec["emotion"] = "anxious"
        spec["notes"] = "用户同时问售后和订单，但第一轮没有给订单号"
        spec["generation_notes"] = (
            "第一轮请用户提供订单号，不得猜测；第二轮同时回答售后进度和订单状态"
        )

    rejected_pool = rejected_orders or as_orders[:3]
    for offset in range(8):
        spec = add(
            "after_sales_order_triple", "after_sales_order_triple", "hard",
            rejected_pool[offset % len(rejected_pool)],
            {"gold_intents": ["after_sales", "order", "policy"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "list_after_sales", "get_order", "search_knowledge",
             ]]},
        )
        spec["knowledge_query"] = "售后申请条件 处理时限 凭证 退款"
        spec["emotion"] = rng.choice(["anxious", "angry"])
        spec["notes"] = "售后申请被拒或处理慢，用户同时问订单状态和平台规则"
        spec["generation_notes"] = (
            "三个诉求都要回答：售后记录状态、订单状态、平台规则；"
            "规则只依据知识库，不得承诺一定通过"
        )

    # ---------- logistics + after_sales（30） ----------
    for offset in range(9):
        spec = add(
            "logistics_after_sales_explicit", "logistics_after_sales_explicit", "easy",
            lg_orders[(offset * 3) % len(lg_orders)],
            {"gold_intents": ["order", "after_sales"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "get_order", "get_logistics", "list_after_sales",
             ]]},
        )
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["notes"] = "用户一直没收到货，同时问物流进展和售后进度"
        spec["generation_notes"] = (
            "必须说出最新物流进展；如果售后记录为空，要明确说明暂无售后记录"
        )

    for offset in range(13):
        spec = add(
            "logistics_after_sales_clarify", "logistics_after_sales_clarify", "medium",
            lg_orders[(offset * 5 + 2) % len(lg_orders)],
            {"gold_intents": ["order", "after_sales"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "list_orders",
             ], ["get_order", "get_logistics", "list_after_sales"]]},
        )
        spec["emotion"] = "anxious"
        spec["notes"] = "用户问物流和售后，但第一轮没有给订单号"
        spec["generation_notes"] = (
            "第一轮请用户提供订单号；第二轮同时回答物流最新进展和售后记录"
        )

    for offset in range(8):
        spec = add(
            "logistics_after_sales_triple", "logistics_after_sales_triple", "hard",
            lg_orders[(offset * 7 + 4) % len(lg_orders)],
            {"gold_intents": ["order", "after_sales", "complaint"], "turns": 1,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [[
                 "get_order", "get_logistics", "list_after_sales",
             ]], "handoff_required": True},
        )
        spec["emotion"] = "angry"
        spec["notes"] = "物流显示已签收但用户没收到，售后也没进展，用户要求投诉"
        spec["generation_notes"] = (
            "先说明物流最新进展和售后记录，再转人工；不得与用户争辩，不得承诺赔付"
        )

    # ---------- product + policy（20） ----------
    for offset in range(8):
        product = on_sale[(offset * 4) % len(on_sale)]
        spec = _base_spec(index + 1, "product_policy_explicit", "product_policy_explicit",
                          _base_spec_user(orders, offset), difficulty="easy")
        index += 1
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "七天无理由 退货 售后政策"
        spec["gold_intents"] = ["product", "policy"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product", "search_knowledge"]]
        spec["notes"] = "用户问商品信息和七天无理由规则"
        spec["generation_notes"] = (
            "先回答商品价格/库存/规格，再依据知识库回答七天无理由规则；"
            "不得承诺一定能退"
        )
        specs.append(spec)

    for offset in range(8):
        product = digital[offset % len(digital)]
        spec = _base_spec(index + 1, "product_policy_exception", "product_policy_exception",
                          _base_spec_user(orders, offset + 3), difficulty="medium")
        index += 1
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "七天无理由 拆封 激活 数码产品"
        spec["gold_intents"] = ["product", "policy"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product", "search_knowledge"]]
        spec["notes"] = "用户问拆封或激活后的数码产品还能不能七天无理由"
        spec["generation_notes"] = (
            "先回答商品信息，再说明拆封/激活数码产品的例外规则；"
            "不要只复述商品参数，也不要承诺一定能退"
        )
        specs.append(spec)

    for offset in range(2):
        product = off_sale[offset % len(off_sale)]
        spec = _base_spec(index + 1, "product_policy_offsale", "product_policy_offsale",
                          _base_spec_user(orders, offset + 7), difficulty="hard")
        index += 1
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "七天无理由 下架 退货 售后政策"
        spec["gold_intents"] = ["product", "policy"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product", "search_knowledge"]]
        spec["notes"] = "商品已下架/无库存，用户问还能不能买、之前买的能不能退"
        spec["generation_notes"] = (
            "如实说明商品已下架且无库存，再依据知识库回答退货规则；"
            "不得推荐替代品，除非用户主动问"
        )
        specs.append(spec)

    for offset in range(2):
        order = as_orders[(offset * 4 + 2) % len(as_orders)]
        product = on_sale[(offset * 6 + 1) % len(on_sale)]
        spec = _base_spec(index + 1, "product_policy_order", "product_policy_order",
                          order["user_id"], difficulty="hard")
        index += 1
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "七天无理由 退货 售后政策"
        spec["gold_intents"] = ["product", "policy", "order"]
        spec["expected_tools_by_turn"] = [[
            "search_products", "get_product", "search_knowledge", "get_order",
        ]]
        spec["notes"] = "商品、平台规则、订单状态三个诉求同时出现"
        spec["generation_notes"] = "三个诉求都要回答，不得遗漏订单状态或规则"
        specs.append(spec)

    return specs


def _base_spec_user(orders: list[dict[str, Any]], offset: int) -> str:
    return orders[offset % len(orders)]["user_id"]


def summarize_batch3(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "emotion": dict(Counter(spec["emotion"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    payload = build_batch3()
    print(json.dumps(summarize_batch3(payload), ensure_ascii=False, indent=2))
