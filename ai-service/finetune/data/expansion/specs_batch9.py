"""Batch 09 场景规格：A6 3–4 轮状态管理（80 条）。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1100


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A6_multi_turn",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch09",
        "user_id": user_id,
        "order_id": None,
        "product_query": None,
        "knowledge_query": None,
        "gold_intents": [],
        "gold_slots": _empty_slots(),
        "conflicts": [],
        "emotion": "calm",
        "turns": 3,
        "expected_reply_type": "ANSWER",
        "expected_tools_by_turn": [[]],
        "handoff_required": False,
        "notes": "",
        "generation_notes": "",
    }


def build_batch9(seed: int = 2034) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    modifiable = [o for o in orders if o["status"] in {"PAID", "SHIPPED", "DELIVERED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, order: dict[str, Any], difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, subtype, order["user_id"], difficulty=difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_slots"]["issue_type"] = rng.choice(["质量问题", "发错货", "未收到货", "商品与描述不符"])
        specs.append(spec)
        return spec

    # 3 轮：缺订单号 → 缺原因 → 办理（20）
    for offset in range(20):
        spec = add("a6_three_turn_clarify", refundable[(offset * 3) % len(refundable)], "medium")
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：缺订单号 → 补订单号但缺退款原因 → 补原因后办理"
        spec["generation_notes"] = (
            "第一轮请用户提供订单号；第二轮用户给订单号但没说原因，继续澄清；"
            "第三轮补充原因后引导退款入口"
        )

    # 3 轮：查订单 → 改地址 → 改口退款（15）
    for offset in range(15):
        spec = add("a6_three_turn_change", modifiable[(offset * 5 + 1) % len(modifiable)], "hard")
        spec["gold_intents"] = ["order", "modify", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：查订单 → 改地址 → 又改口退款"
        spec["generation_notes"] = (
            "第一轮查订单状态；第二轮用户要改地址；第三轮改口要退款并说明原因，"
            "客服按最终诉求引导退款入口"
        )

    # 3 轮：查询失败 → 重试成功 → 退款（15）
    for offset in range(15):
        spec = add("a6_three_turn_failure", orders[(offset * 7 + 2) % len(orders)], "hard")
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：首次查询失败 → 用户重试成功 → 申请退款"
        spec["generation_notes"] = (
            "第一轮客服说明暂时无法查询；第二轮重试成功并回答订单状态；"
            "第三轮用户申请退款并说明原因，引导退款入口"
        )

    # 4 轮：两次澄清 → 退款 → 改地址（15，其中 3 条改为 3 轮以控制长度）
    for offset in range(15):
        order = modifiable[(offset * 3 + 2) % len(modifiable)]
        if offset in {6, 7, 9}:
            spec = add("a6_three_turn_clarify", order, "medium")
            spec["gold_intents"] = ["order", "refund"]
            spec["turns"] = 3
            spec["emotion"] = "anxious"
            spec["expected_reply_type"] = "ANSWER"
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"], ["get_order"]]
            spec["notes"] = "三轮：缺订单号 → 补订单号但缺退款原因 → 补原因后办理"
            spec["generation_notes"] = (
                "第一轮请用户提供订单号；第二轮用户给订单号但没说原因，继续澄清；"
                "第三轮补充原因后引导退款入口"
            )
            continue
        spec = add("a6_four_turn_clarify_change", order, "hard")
        spec["gold_intents"] = ["order", "refund", "modify"]
        spec["turns"] = 4
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [
            ["list_orders"], ["get_order"], ["get_order"], ["get_order"],
        ]
        spec["notes"] = "四轮：缺订单号 → 缺原因 → 退款 → 又改口改地址"
        spec["generation_notes"] = (
            "第一轮问订单号；第二轮问退款原因；第三轮办理退款入口；"
            "第四轮用户改口要改地址，客服切换到改地址入口。"
            "每轮话术控制在 1-2 句，不要重复复述订单金额、地址和商品明细"
        )

    # 4 轮：失败 → 重试 → 退款 → 投诉转人工（15）
    for offset in range(15):
        spec = add("a6_four_turn_failure_handoff",
                   orders[(offset * 11 + 4) % len(orders)], "hard")
        spec["gold_intents"] = ["order", "refund", "complaint"]
        spec["turns"] = 4
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"], []]
        spec["notes"] = "四轮：失败 → 重试成功 → 退款 → 用户投诉转人工"
        spec["generation_notes"] = (
            "第一轮说明查询失败；第二轮重试并回答订单；第三轮引导退款入口；"
            "第四轮用户坚持投诉，客服转人工并交接"
        )

    return specs


def summarize_batch9(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    payload = build_batch9()
    print(json.dumps(summarize_batch9(payload), ensure_ascii=False, indent=2))
