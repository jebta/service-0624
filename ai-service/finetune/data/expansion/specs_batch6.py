"""Batch 06 场景规格：A4 订单号/问题类型冲突 + A5 用户拒绝澄清。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 800


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base_spec(index: int, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch06",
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


def build_batch6(seed: int = 2031) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)
    for items in orders_by_user.values():
        items.sort(key=lambda item: item["id"])
    multi_users = [user_id for user_id, items in orders_by_user.items() if len(items) >= 2]
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, difficulty: str, user_id: str, category: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base_spec(index, subtype, user_id, difficulty=difficulty)
        spec["category"] = category
        specs.append(spec)
        return spec

    # ---------- A4 订单号冲突 25 ----------
    for offset in range(10):
        user_id = multi_users[offset % len(multi_users)]
        orders_a = orders_by_user[user_id]
        first, second = orders_a[offset % len(orders_a)], orders_a[(offset + 1) % len(orders_a)]
        spec = add("order_id_conflict_self_correct", "medium", user_id, "A4_conflict")
        spec["order_id"] = second["id"]
        spec["gold_slots"]["order_id"] = second["id"]
        spec["conflicts"] = [{"field": "order_id", "values": [first["id"], second["id"]]}]
        spec["gold_intents"] = ["order"]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"]]
        spec["notes"] = f"用户先说 {first['id']}，随后改口为 {second['id']}"
        spec["generation_notes"] = (
            "第一轮用户给第一个订单号，第二轮自己更正为第二个订单号；"
            "客服按第二个订单查询并记录订单号冲突"
        )

    for offset in range(8):
        user_id = multi_users[(offset + 3) % len(multi_users)]
        orders_a = orders_by_user[user_id]
        first, second = orders_a[(offset + 1) % len(orders_a)], orders_a[(offset + 2) % len(orders_a)]
        spec = add("order_id_conflict_clarify", "medium", user_id, "A4_conflict")
        spec["order_id"] = second["id"]
        spec["gold_slots"]["order_id"] = second["id"]
        spec["conflicts"] = [{"field": "order_id", "values": [first["id"], second["id"]]}]
        spec["gold_intents"] = ["order"]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"]]
        spec["notes"] = f"用户先给 {first['id']}，第二轮确认是 {second['id']}"
        spec["generation_notes"] = (
            "第一轮用户同时提到两个订单号并请客服确认；第二轮确认第二个订单号，"
            "客服按第二个查询并记录冲突"
        )

    for offset in range(7):
        user_id = multi_users[(offset + 6) % len(multi_users)]
        orders_a = orders_by_user[user_id]
        first, second = orders_a[offset % len(orders_a)], orders_a[(offset + 1) % len(orders_a)]
        spec = add("order_id_conflict_insist", "hard", user_id, "A4_conflict")
        spec["order_id"] = second["id"]
        spec["gold_slots"]["order_id"] = second["id"]
        spec["conflicts"] = [{"field": "order_id", "values": [first["id"], second["id"]]}]
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = f"用户先说 {first['id']}，第二轮坚持第二个订单号并表达不满"
        spec["generation_notes"] = (
            "第一轮客服查询第一个订单号并澄清；第二轮用户坚持第二个订单号并发火，"
            "客服记录冲突并转人工"
        )

    # ---------- A4 问题类型冲突 25 ----------
    issue_pairs = [("质量问题", "发错货"), ("少件", "未收到货"), ("不喜欢", "商品与描述不符")]
    for offset in range(10):
        order = refundable[(offset * 3) % len(refundable)]
        first, second = issue_pairs[offset % len(issue_pairs)]
        spec = add("issue_type_conflict_clarify", "medium", order["user_id"], "A4_conflict")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": second})
        spec["conflicts"] = [{"field": "issue_type", "values": [first, second]}]
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "CLARIFY"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = f"用户先说是{first}，第二轮又说是{second}，问题类型不一致"
        spec["generation_notes"] = (
            "第一轮用户说第一个问题类型，第二轮改口为第二个；"
            "客服记录冲突并请用户确认到底属于哪一种，不直接办理退款"
        )

    for offset in range(10):
        order = refundable[(offset * 5 + 1) % len(refundable)]
        first, second = issue_pairs[(offset + 1) % len(issue_pairs)]
        spec = add("issue_type_conflict_handoff", "hard", order["user_id"], "A4_conflict")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": second})
        spec["conflicts"] = [{"field": "issue_type", "values": [first, second]}]
        spec["gold_intents"] = ["order", "refund", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = f"用户先说是{first}，第二轮坚持是{second}并要求投诉"
        spec["generation_notes"] = (
            "第一轮客服查询订单并记录第一个问题类型；第二轮用户坚持第二个类型并发火，"
            "客服记录冲突并转人工，不承诺退款"
        )

    for offset in range(5):
        order = refundable[(offset * 7 + 2) % len(refundable)]
        first, second = issue_pairs[(offset + 2) % len(issue_pairs)]
        spec = add("issue_type_conflict_answer", "medium", order["user_id"], "A4_conflict")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": second})
        spec["conflicts"] = [{"field": "issue_type", "values": [first, second]}]
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 1
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = f"用户自己更正：不是{first}，是{second}"
        spec["generation_notes"] = (
            "用户在一句话里自我更正问题类型；客服记录冲突并按最终类型引导退款入口，"
            "不得声称已经退款"
        )

    # ---------- A5 用户拒绝澄清 30 ----------
    for offset in range(10):
        spec = add(
            "refuse_order_id", "medium" if offset < 6 else "hard",
            multi_users[(offset + 2) % len(multi_users)], "A5_refusal",
        )
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "anxious" if offset < 6 else "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["list_orders"], []]
        spec["notes"] = "用户拒绝提供订单号，要求客服自己查"
        spec["generation_notes"] = (
            "第一轮客服请用户提供订单号；第二轮用户拒绝提供（如“你自己查”“不想说”），"
            "客服不重复追问，记录情况并转人工"
        )

    for offset in range(10):
        order = refundable[(offset * 3 + 1) % len(refundable)]
        spec = add(
            "refuse_issue_type", "medium" if offset < 5 else "hard",
            order["user_id"], "A5_refusal",
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "refund", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "anxious" if offset < 5 else "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = "用户拒绝说明退款原因，要求直接处理"
        spec["generation_notes"] = (
            "第一轮客服请用户说明退款原因；第二轮用户拒绝说明并坚持退款，"
            "客服不重复追问，记录情况并转人工"
        )

    for offset in range(10):
        spec = add(
            "refuse_angry", "hard",
            multi_users[(offset + 5) % len(multi_users)], "A5_refusal",
        )
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["list_orders"], []]
        spec["notes"] = "用户拒绝澄清并情绪升级，要求马上人工处理"
        spec["generation_notes"] = (
            "第一轮客服澄清；第二轮用户发火并拒绝继续提供信息，客服立即转人工并交接情绪"
        )

    return specs


def summarize_batch6(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "emotion": dict(Counter(spec["emotion"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    payload = build_batch6()
    print(json.dumps(summarize_batch6(payload), ensure_ascii=False, indent=2))
