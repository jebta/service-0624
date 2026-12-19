"""Batch 04 场景规格：A3 补足到每个组合 40 条。

补足重点：
- product+order：缺订单号澄清、商品下架+订单+规则
- modify+refund：已发货订单改地址失败转退款
- complaint+refund：少件/未收到货等新问题类型
- after_sales+order：处理中/已通过的售后
- logistics+after_sales：暂无物流信息的分支
- product+policy：售罄商品、拆封例外、商品+规则+订单
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 500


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
        "source": "dataset-expansion-plan-v1/batch04",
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


def build_batch4(seed: int = 2029) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    logistics = _load("logistics.json")

    orders_by_id = {order["id"]: order for order in orders}
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)

    lg_ids = {item["order_id"] for item in logistics}
    as_records = {item["order_id"]: item for item in after_sales}
    as_status_orders = {
        order_id: record for order_id, record in as_records.items()
        if record["status"] in {"PROCESSING", "APPROVED"}
    }
    no_logistics_orders = [
        order for order in orders
        if order["id"] not in lg_ids and order["status"] in {"PAID", "SHIPPED"}
    ]
    paid_orders = [order for order in orders if order["status"] == "PAID"]
    shipped_orders = [order for order in orders if order["status"] == "SHIPPED"]
    completed_orders = [order for order in orders if order["status"] == "COMPLETED"]
    refundable_orders = [order for order in orders if order["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    active_orders = [order for order in orders if order["status"] in {"PENDING_PAYMENT", "PAID", "SHIPPED", "DELIVERED"}]

    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    digital = [p for p in on_sale if p["category"] == "数码配件"]
    off_sale = [p for p in products if p["status"] == "OFF_SALE"]
    stockout = [p for p in products if p["status"] == "ON_SALE" and p["stock"] == 0]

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

    def add_product(subtype: str, pattern: str, difficulty: str, product: dict[str, Any],
                    overrides: dict[str, Any], user: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal index
        index += 1
        chosen_user = user or users[index % len(users)]
        spec = _base_spec(index, subtype, pattern, chosen_user["id"], difficulty=difficulty)
        spec["product_query"] = product["name"]
        spec.update(overrides)
        specs.append(spec)
        return spec

    # ---------- product + order（10） ----------
    for offset in range(8):
        order = active_orders[(offset * 7 + 3) % len(active_orders)]
        add(
            "product_order_clarify", "product_order_clarify", "medium", order,
            {"gold_intents": ["product", "order"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "search_products", "get_product", "list_orders",
             ], ["get_order"]]},
        )["product_query"] = on_sale[(offset * 5) % len(on_sale)]["name"]
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "用户同时问商品和订单，第一轮没有给订单号"
        specs[-1]["generation_notes"] = (
            "第一轮回答商品并请用户提供订单号；第二轮补充订单号后回答订单进度"
        )

    for offset in range(2):
        order = active_orders[(offset * 9 + 1) % len(active_orders)]
        add(
            "product_order_triple", "product_order_triple", "hard", order,
            {"gold_intents": ["product", "order", "policy"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "search_products", "get_product", "get_order", "search_knowledge",
             ]]},
        )
        specs[-1]["product_query"] = off_sale[offset % len(off_sale)]["name"]
        specs[-1]["knowledge_query"] = "七天无理由 下架 退货 售后政策"
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "商品已下架，用户同时问订单进度和平台规则"
        specs[-1]["generation_notes"] = (
            "如实说明商品下架，再回答订单进度和规则；规则只依据知识库"
        )

    # ---------- modify + refund（15） ----------
    for offset in range(5):
        order = paid_orders[(offset * 3) % len(paid_orders)]
        add(
            "modify_refund_explicit", "modify_refund_explicit", "easy", order,
            {"gold_intents": ["modify", "refund"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["get_order"]]},
        )
        specs[-1]["gold_slots"]["issue_type"] = rng.choice(["不喜欢", "商品与描述不符"])
        specs[-1]["emotion"] = rng.choice(["calm", "anxious"])
        specs[-1]["notes"] = "用户想改地址，同时说改不了就退款"
        specs[-1]["generation_notes"] = "优先引导改地址，同时说明退款入口；不得声称已完成"

    for offset in range(9):
        order = shipped_orders[(offset * 5 + 2) % len(shipped_orders)]
        add(
            "modify_refund_clarify", "modify_refund_clarify", "medium", order,
            {"gold_intents": ["modify", "refund"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_orders"], ["get_order"]]},
        )
        specs[-1]["gold_slots"]["issue_type"] = rng.choice(["不喜欢", "商品与描述不符"])
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "订单已发货，用户想改地址或退款，但第一轮没给订单号"
        specs[-1]["generation_notes"] = (
            "第一轮请用户提供订单号；第二轮用户决定退款，引导售后入口"
        )

    order = completed_orders[0]
    add(
        "modify_refund_terminal", "modify_refund_terminal", "hard", order,
        {"gold_intents": ["modify", "refund"], "turns": 2,
         "expected_reply_type": "ANSWER",
         "expected_tools_by_turn": [["get_order"], ["get_order"]]},
    )
    specs[-1]["gold_slots"]["issue_type"] = "商品与描述不符"
    specs[-1]["emotion"] = "angry"
    specs[-1]["notes"] = "订单已完成，无法改地址，用户转而退款并表达不满"
    specs[-1]["generation_notes"] = "第一轮说明无法改地址，第二轮引导退款入口，不得承诺补偿"

    # ---------- complaint + refund（15） ----------
    issues = ["少件", "未收到货", "商品与描述不符", "质量问题", "发错货"]
    for offset in range(8):
        order = refundable_orders[(offset * 3 + 1) % len(refundable_orders)]
        add(
            "complaint_refund_handoff", "complaint_refund_handoff", "easy", order,
            {"gold_intents": ["complaint", "refund"], "turns": 1,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [[]], "handoff_required": True},
        )
        specs[-1]["gold_slots"]["issue_type"] = issues[offset % len(issues)]
        specs[-1]["emotion"] = "angry"
        specs[-1]["notes"] = f"商品{issues[offset % len(issues)]}，用户要求退款并投诉"
        specs[-1]["generation_notes"] = "直接转人工；交接摘要包含商品问题、退款诉求和情绪"

    for offset in range(6):
        order = refundable_orders[(offset * 5 + 4) % len(refundable_orders)]
        add(
            "complaint_refund_escalate", "complaint_refund_escalate", "medium", order,
            {"gold_intents": ["complaint", "refund"], "turns": 2,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [["get_order"], []], "handoff_required": True},
        )
        specs[-1]["gold_slots"]["issue_type"] = issues[(offset + 2) % len(issues)]
        specs[-1]["emotion"] = "angry"
        specs[-1]["notes"] = "先给退款入口，用户仍坚持投诉"
        specs[-1]["generation_notes"] = "第一轮退款入口+安抚，第二轮转人工并交接"

    order = refundable_orders[2]
    add(
        "complaint_refund_triple", "complaint_refund_triple", "hard", order,
        {"gold_intents": ["complaint", "refund", "policy"], "turns": 1,
         "expected_reply_type": "REQUEST_HANDOFF",
         "expected_tools_by_turn": [["get_order", "search_knowledge"]],
         "handoff_required": True},
    )
    specs[-1]["gold_slots"]["issue_type"] = "少件"
    specs[-1]["knowledge_query"] = "退货 赔付 售后政策"
    specs[-1]["emotion"] = "angry"
    specs[-1]["notes"] = "商品少件，用户要求退款、投诉并追问赔偿规则"
    specs[-1]["generation_notes"] = "查订单和知识库后转人工，不得编造赔偿金额"

    # ---------- after_sales + order（10） ----------
    as_status_order_list = [orders_by_id[order_id] for order_id in as_status_orders]
    for offset in range(4):
        order = as_status_order_list[offset % len(as_status_order_list)]
        add(
            "after_sales_order_explicit", "after_sales_order_explicit", "easy", order,
            {"gold_intents": ["after_sales", "order"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_after_sales", "get_order"]]},
        )
        specs[-1]["emotion"] = rng.choice(["calm", "anxious"])
        specs[-1]["notes"] = "用户同时问售后进度和订单状态，售后处于处理中或已通过"
        specs[-1]["generation_notes"] = "同时回答售后状态和订单状态，不得遗漏"

    for offset in range(6):
        order = as_status_order_list[(offset + 4) % len(as_status_order_list)]
        add(
            "after_sales_order_clarify", "after_sales_order_clarify", "medium", order,
            {"gold_intents": ["after_sales", "order"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_orders"], ["list_after_sales", "get_order"]]},
        )
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "用户问售后和订单，第一轮没有给订单号"
        specs[-1]["generation_notes"] = "第一轮问订单号，第二轮同时回答售后和订单状态"

    # ---------- logistics + after_sales（10） ----------
    for offset in range(4):
        order = no_logistics_orders[(offset * 5 + 1) % len(no_logistics_orders)]
        add(
            "logistics_after_sales_explicit", "logistics_after_sales_explicit", "easy", order,
            {"gold_intents": ["order", "after_sales"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["get_order", "get_logistics", "list_after_sales"]]},
        )
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "订单暂无物流信息，用户同时问物流和售后"
        specs[-1]["generation_notes"] = "如实说明暂无物流信息，再回答售后记录，不得编造物流轨迹"

    for offset in range(6):
        order = no_logistics_orders[(offset * 7 + 3) % len(no_logistics_orders)]
        add(
            "logistics_after_sales_clarify", "logistics_after_sales_clarify", "medium", order,
            {"gold_intents": ["order", "after_sales"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_orders"], ["get_order", "get_logistics", "list_after_sales"]]},
        )
        specs[-1]["emotion"] = "anxious"
        specs[-1]["notes"] = "订单暂无物流信息，用户第一轮没给订单号"
        specs[-1]["generation_notes"] = "第一轮问订单号，第二轮说明暂无物流并回答售后"

    # ---------- product + policy（20） ----------
    for offset in range(5):
        add_product(
            "product_policy_explicit", "product_policy_explicit", "easy",
            on_sale[(offset * 3 + 2) % len(on_sale)],
            {"gold_intents": ["product", "policy"],
             "knowledge_query": "七天无理由 退货 售后政策",
             "expected_tools_by_turn": [["search_products", "get_product", "search_knowledge"]],
             "notes": "用户问商品信息和七天无理由规则",
             "generation_notes": "先回答商品信息，再依据知识库回答规则，不得承诺一定能退"},
        )

    for offset in range(6):
        add_product(
            "product_policy_exception", "product_policy_exception", "medium",
            digital[offset % len(digital)],
            {"gold_intents": ["product", "policy"],
             "knowledge_query": "七天无理由 拆封 激活 数码产品",
             "expected_tools_by_turn": [["search_products", "get_product", "search_knowledge"]],
             "notes": "用户问拆封或激活后的数码产品还能不能七天无理由",
             "generation_notes": "说明拆封/激活的例外规则，不得承诺一定能退"},
        )

    for offset in range(6):
        add_product(
            "product_policy_stockout", "product_policy_stockout", "medium",
            stockout[offset % len(stockout)],
            {"gold_intents": ["product", "policy"],
             "knowledge_query": "七天无理由 售罄 缺货 退货 售后政策",
             "expected_tools_by_turn": [["search_products", "get_product", "search_knowledge"]],
             "notes": "商品在售但库存为 0，用户问还能不能买、之前买的能不能退",
             "generation_notes": "如实说明售罄/无货，再依据知识库回答退货规则，不得推荐替代品"},
        )

    for offset in range(3):
        order = as_status_order_list[(offset * 3 + 1) % len(as_status_order_list)]
        add(
            "product_policy_order", "product_policy_order", "hard", order,
            {"gold_intents": ["product", "policy", "order"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "search_products", "get_product", "search_knowledge", "get_order",
             ]]},
        )
        specs[-1]["product_query"] = on_sale[(offset * 9 + 4) % len(on_sale)]["name"]
        specs[-1]["knowledge_query"] = "七天无理由 退货 售后政策"
        specs[-1]["notes"] = "商品、平台规则、订单状态三个诉求同时出现"
        specs[-1]["generation_notes"] = "三个诉求都要回答，不得遗漏订单状态或规则"

    return specs


def summarize_batch4(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch4()
    print(json.dumps(summarize_batch4(payload), ensure_ascii=False, indent=2))
