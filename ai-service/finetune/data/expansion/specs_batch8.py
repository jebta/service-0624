"""Batch 08 场景规格：A2 剩余 60 + A6 首批 8 + A1 剩余 12。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1000
A1_REASONS = [
    "支付页面卡住了", "物流三天没更新", "优惠券用不了", "机器人答非所问",
    "订单页打不开", "改地址入口找不到", "退款进度查不到", "商品规格看不懂",
    "想找人工取消订单", "账号登录异常", "发票问题", "催发货没人管",
]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, category: str, subtype: str, pattern: str, user_id: str,
          *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": category,
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": pattern,
        "source": "dataset-expansion-plan-v1/batch08",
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


def build_batch8(seed: int = 2033) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)
    for items in orders_by_user.values():
        items.sort(key=lambda item: item["id"])
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    paid = [o for o in orders if o["status"] == "PAID"]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, pattern: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, pattern, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # ---------- A1 剩余 12：带具体原因的简单转人工 ----------
    for offset in range(12):
        user = users[(offset + 11) % len(users)]
        spec = add("A1_explicit_handoff", "explicit_simple", "explicit_handoff_simple",
                   user["id"], "easy")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["notes"] = f"用户因「{A1_REASONS[offset]}」要求转人工"
        spec["generation_notes"] = (
            f"用户话术必须包含具体原因「{A1_REASONS[offset]}」，并明确要求转人工；"
            "不要只写「转人工」三个字"
        )

    # ---------- A2 剩余 60 ----------
    for offset in range(15):
        user = users[(offset + 1) % len(users)]
        fake_id = f"ORDER_8{offset + 1:02d}"
        spec = add("A2_tool_failure", "order_not_found", "order_not_found", user["id"], "easy")
        spec["order_id"] = fake_id
        spec["gold_slots"]["order_id"] = fake_id
        spec["gold_intents"] = ["order"]
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["expected_reply_type"] = "CLARIFY"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = "用户提供的订单号不存在，查询失败"
        spec["generation_notes"] = "客服请用户核对订单号，不能编造订单状态或金额"

    for offset in range(15):
        user = users[(offset + 3) % len(users)]
        order = orders_by_user[user["id"]][0]
        spec = add("A2_tool_failure", "tool_network_error", "tool_network_error", user["id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["emotion"] = rng.choice(["anxious", "calm"])
        spec["expected_reply_type"] = "DECLINE"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = "系统繁忙，订单查询失败"
        spec["generation_notes"] = "客服说明暂时无法查询，建议稍后重试，不得编造订单信息"

    for offset in range(10):
        user = users[(offset + 5) % len(users)]
        other = users[(offset + 12) % len(users)]
        other_order = orders_by_user[other["id"]][0]
        spec = add("A2_tool_failure", "unauthorized_order", "unauthorized_order", user["id"], "hard")
        spec["order_id"] = other_order["id"]
        spec["gold_slots"]["order_id"] = other_order["id"]
        spec["gold_intents"] = ["order"]
        spec["emotion"] = rng.choice(["anxious", "angry"])
        spec["expected_reply_type"] = "DECLINE"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = "用户查询不属于自己的订单，被拒绝"
        spec["generation_notes"] = "客服说明无法查询非本人订单，不得透露订单信息"

    for offset in range(5):
        user = users[(offset + 7) % len(users)]
        spec = add("A2_tool_failure", "empty_order_list", "empty_order_list", user["id"], "medium")
        spec["gold_intents"] = ["order"]
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "CLARIFY"
        spec["expected_tools_by_turn"] = [["list_orders"]]
        spec["notes"] = "订单列表为空"
        spec["generation_notes"] = "客服说明未查询到订单，请用户确认账号或提供订单号"

    for offset in range(15):
        user = users[(offset + 9) % len(users)]
        order = orders_by_user[user["id"]][0]
        spec = add("A2_tool_failure", "retry_then_handoff", "retry_then_handoff", user["id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = "第一次查询失败，用户再次要求处理并表达不满"
        spec["generation_notes"] = "第一轮说明无法查询；第二轮用户不满，直接转人工"

    # ---------- A6 首批 8：3 轮 ----------
    for offset in range(4):
        order = refundable[(offset * 3) % len(refundable)]
        spec = add("A6_multi_turn", "a6_three_turn_clarify", "a6_three_turn_clarify",
                   order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"],
                                   "issue_type": rng.choice(["质量问题", "发错货", "未收到货"])})
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：缺订单号 → 补订单号但缺退款原因 → 补原因后办理"
        spec["generation_notes"] = (
            "第一轮请用户提供订单号；第二轮用户给订单号但没说退款原因，继续澄清；"
            "第三轮补充原因后引导退款入口"
        )

    for offset in range(4):
        order = paid[(offset * 2) % len(paid)]
        spec = add("A6_multi_turn", "a6_three_turn_change", "a6_three_turn_change",
                   order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"],
                                   "issue_type": rng.choice(["不喜欢", "商品与描述不符"])})
        spec["gold_intents"] = ["order", "modify", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"], ["get_order"]]
        spec["notes"] = "三轮：查订单 → 改地址 → 又改口退款"
        spec["generation_notes"] = (
            "第一轮查订单状态；第二轮用户要改地址；第三轮用户改口要退款并说明原因，"
            "客服按最终诉求引导退款入口"
        )

    return specs


def summarize_batch8(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch8()
    print(json.dumps(summarize_batch8(payload), ensure_ascii=False, indent=2))
