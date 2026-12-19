"""Batch 12 场景规格：A8 金额槽位（80 条）。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1400


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A8_amount",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch12",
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


def build_batch12(seed: int = 2037) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    amount_counts: dict[tuple[str, float], int] = {}
    for order in refundable:
        key = (order["user_id"], order["total_amount"])
        amount_counts[key] = amount_counts.get(key, 0) + 1
    unique_amount_orders = [
        order for order in refundable
        if amount_counts[(order["user_id"], order["total_amount"])] == 1
    ]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, order: dict[str, Any], difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, subtype, order["user_id"], difficulty=difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        specs.append(spec)
        return spec

    for offset in range(22):
        order = unique_amount_orders[(offset * 3) % len(unique_amount_orders)]
        amount = str(int(order["total_amount"]))
        spec = add("amount_order_lookup", order, "medium")
        spec["gold_slots"]["amount"] = amount
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["list_orders"]]
        spec["emotion"] = "anxious"
        spec["notes"] = f"用户按金额 {amount} 元找订单"
        spec["generation_notes"] = (
            f"用户话术必须说出金额 {amount} 元，客服通过订单列表定位并回答；"
            "不得编造其他订单"
        )

    for offset in range(29):
        order = refundable[(offset * 5 + 1) % len(refundable)]
        amount = str(int(order["total_amount"]))
        spec = add("amount_refund", order, "medium")
        spec["gold_slots"].update(
            {"amount": amount, "issue_type": rng.choice(["不喜欢", "商品与描述不符", "质量问题"])}
        )
        spec["gold_intents"] = ["order", "refund"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["emotion"] = "anxious"
        spec["notes"] = f"用户要求退款金额 {amount} 元"
        spec["generation_notes"] = (
            f"用户话术必须包含退款金额 {amount} 元和退款原因；"
            "客服引导售后入口，不得声称已经退款"
        )

    for offset in range(29):
        order = refundable[(offset * 7 + 2) % len(refundable)]
        amount = str(int(order["total_amount"]))
        spec = add("amount_query", order, "easy")
        spec["gold_slots"]["amount"] = amount
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["emotion"] = "calm"
        spec["notes"] = f"用户询问订单金额 {amount} 元"
        spec["generation_notes"] = (
            f"用户话术必须包含订单号和金额 {amount} 元；客服按工具结果回答订单金额"
        )

    return specs


def summarize_batch12(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
    }


if __name__ == "__main__":
    payload = build_batch12()
    print(json.dumps(summarize_batch12(payload), ensure_ascii=False, indent=2))
