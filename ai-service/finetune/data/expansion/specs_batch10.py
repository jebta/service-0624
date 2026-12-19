"""Batch 10 场景规格：A6 剩余 62 + A7 页面动作首批 18。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1200


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, category: str, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": category,
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch10",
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


def build_batch10(seed: int = 2035) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    modifiable = [o for o in orders if o["status"] in {"PAID", "SHIPPED", "DELIVERED"}]
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    issues = ["质量问题", "发错货", "未收到货", "商品与描述不符"]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    def set_order(spec: dict[str, Any], order: dict[str, Any]) -> None:
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]

    # ---------- A6 3 轮澄清 12 ----------
    for offset in range(12):
        order = refundable[(offset * 3) % len(refundable)]
        spec = add("A6_multi_turn", "a6_three_turn_clarify", order["user_id"], "medium")
        set_order(spec, order)
        spec["gold_slots"]["issue_type"] = issues[offset % len(issues)]
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：缺订单号 → 缺退款原因 → 补原因后办理"
        spec["generation_notes"] = "第一轮问订单号，第二轮问原因，第三轮补原因后引导退款入口"

    # ---------- A6 3 轮改口 10 ----------
    for offset in range(10):
        order = modifiable[(offset * 5 + 1) % len(modifiable)]
        spec = add("A6_multi_turn", "a6_three_turn_change", order["user_id"], "hard")
        set_order(spec, order)
        spec["gold_slots"]["issue_type"] = issues[(offset + 1) % len(issues)]
        spec["gold_intents"] = ["order", "modify", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：查订单 → 改地址 → 改口退款"
        spec["generation_notes"] = "第一轮查订单，第二轮改地址，第三轮改口退款并引导售后"

    # ---------- A6 3 轮跨领域补充 11 ----------
    for offset in range(11):
        order = orders[(offset * 7 + 3) % len(orders)]
        product = on_sale[(offset * 4) % len(on_sale)]
        spec = add("A6_multi_turn", "a6_three_turn_supplement", order["user_id"], "hard")
        set_order(spec, order)
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "七天无理由 退货 售后政策"
        spec["gold_intents"] = ["order", "product", "policy"]
        spec["turns"] = 3
        spec["emotion"] = "calm"
        spec["expected_tools_by_turn"] = [
            ["get_order"], ["search_products", "get_product"], ["search_knowledge"],
        ]
        spec["notes"] = "三轮：先查订单 → 再问商品 → 再问规则"
        spec["generation_notes"] = "第一轮回答订单，第二轮回答商品，第三轮依据知识库回答规则"

    # ---------- A6 4 轮澄清+改口 15（其中 3 条改为 3 轮控制长度） ----------
    for offset in range(15):
        order = modifiable[(offset * 3 + 2) % len(modifiable)]
        if offset in {6, 7, 9}:
            spec = add("A6_multi_turn", "a6_three_turn_clarify", order["user_id"], "medium")
            set_order(spec, order)
            spec["gold_slots"]["issue_type"] = issues[(offset + 2) % len(issues)]
            spec["gold_intents"] = ["order", "refund"]
            spec["turns"] = 3
            spec["emotion"] = "anxious"
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"], ["get_order"]]
            spec["notes"] = "三轮：缺订单号 → 缺退款原因 → 补原因后办理"
            spec["generation_notes"] = "第一轮问订单号，第二轮问原因，第三轮补原因后引导退款入口"
            continue
        spec = add("A6_multi_turn", "a6_four_turn_clarify_change", order["user_id"], "hard")
        set_order(spec, order)
        spec["gold_slots"]["issue_type"] = issues[(offset + 2) % len(issues)]
        spec["gold_intents"] = ["order", "refund", "modify"]
        spec["turns"] = 4
        spec["emotion"] = "anxious"
        spec["expected_tools_by_turn"] = [
            ["list_orders"], ["get_order"], ["get_order"], ["get_order"],
        ]
        spec["notes"] = "四轮：缺订单号 → 缺原因 → 退款 → 改口改地址"
        spec["generation_notes"] = (
            "第一轮问订单号；第二轮问原因；第三轮退款入口；第四轮改口改地址。"
            "每轮话术 1-2 句，不复述完整订单明细"
        )

    # ---------- A6 4 轮退款+投诉 14 ----------
    for offset in range(14):
        order = refundable[(offset * 5 + 2) % len(refundable)]
        spec = add("A6_multi_turn", "a6_four_turn_refund_handoff", order["user_id"], "hard")
        set_order(spec, order)
        spec["gold_slots"]["issue_type"] = issues[offset % len(issues)]
        spec["gold_intents"] = ["order", "refund", "complaint"]
        spec["turns"] = 4
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"], []]
        spec["notes"] = "四轮：查订单 → 补原因退款 → 追问进度 → 投诉转人工"
        spec["generation_notes"] = (
            "第一轮查订单；第二轮补退款原因并引导售后；第三轮解释进度；"
            "第四轮用户投诉，转人工"
        )

    # ---------- A7 页面动作 18 ----------
    for offset in range(6):
        user = orders[(offset * 3) % len(orders)]["user_id"]
        spec = add("A7_page_action", "browse_orders", user, "easy")
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [[]]
        spec["notes"] = "用户要求打开订单列表"
        spec["generation_notes"] = "直接给订单列表页面动作，不要编造订单内容"

    for offset in range(6):
        order = orders[(offset * 5 + 1) % len(orders)]
        difficulty = "easy" if offset < 3 else "medium"
        spec = add("A7_page_action", "open_order_detail", order["user_id"], difficulty)
        set_order(spec, order)
        spec["gold_intents"] = ["order"]
        spec["turns"] = 1 if difficulty == "easy" else 2
        spec["expected_tools_by_turn"] = [["get_order"]] if difficulty == "easy" else [["list_orders"], ["get_order"]]
        spec["notes"] = "用户要求打开订单详情页"
        spec["generation_notes"] = "确认订单号后给订单详情页面动作，不要编造订单内容"

    for offset in range(6):
        order = as_orders[(offset * 3) % len(as_orders)]
        difficulty = "easy" if offset < 3 else "medium"
        spec = add("A7_page_action", "view_after_sales", order["user_id"], difficulty)
        set_order(spec, order)
        spec["gold_intents"] = ["after_sales"]
        spec["turns"] = 1 if difficulty == "easy" else 2
        spec["expected_tools_by_turn"] = (
            [["get_order", "list_after_sales"]] if difficulty == "easy"
            else [["list_orders"], ["get_order", "list_after_sales"]]
        )
        spec["notes"] = "用户要求打开售后详情页"
        spec["generation_notes"] = "确认订单后给售后详情页面动作，不要编造售后状态"

    return specs


def summarize_batch10(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    payload = build_batch10()
    print(json.dumps(summarize_batch10(payload), ensure_ascii=False, indent=2))
