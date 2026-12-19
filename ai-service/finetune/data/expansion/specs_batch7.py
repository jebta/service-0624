"""Batch 07 场景规格：A5 剩余 30 + A1 剩余 40 + A2 剩余 10。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from finetune.data.expansion.specs import A1_REJECT_STYLES, A1_STYLES

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 900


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
        "source": "dataset-expansion-plan-v1/batch07",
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


def build_batch7(seed: int = 2032) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)
    for items in orders_by_user.values():
        items.sort(key=lambda item: item["id"])
    multi_users = [u for u in users if len(orders_by_user[u["id"]]) >= 2]
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, pattern: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, pattern, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # ---------- A1 剩余 40：35 简单 + 5 困难 ----------
    for offset in range(35):
        user = users[offset % len(users)]
        spec = add("A1_explicit_handoff", "explicit_simple", "explicit_handoff_simple",
                   user["id"], "easy")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = rng.choice(["calm", "calm", "anxious"])
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["notes"] = "用户对机器人服务不满，明确要求人工处理"
        spec["generation_notes"] = (
            "用户明确要求转人工，不追问业务细节，直接交接；"
            f"表达风格：{A1_STYLES[offset % len(A1_STYLES)]}"
        )

    for offset in range(5):
        user = users[(offset + 7) % len(users)]
        spec = add("A1_explicit_handoff", "explicit_reject_ai", "explicit_handoff_reject_ai",
                   user["id"], "hard")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["notes"] = "用户强烈拒绝机器人服务，情绪激动"
        spec["generation_notes"] = (
            "用户强烈拒绝机器人并带有攻击性，客服不争辩，直接转人工；"
            f"表达风格：{A1_REJECT_STYLES[offset % len(A1_REJECT_STYLES)]}"
        )

    # ---------- A2 剩余 10：越权 5 + 失败重试 5 ----------
    for offset in range(5):
        user = users[(offset + 2) % len(users)]
        other = users[(offset + 9) % len(users)]
        other_order = orders_by_user[other["id"]][0]
        spec = add("A2_tool_failure", "unauthorized_order", "unauthorized_order",
                   user["id"], "hard")
        spec["order_id"] = other_order["id"]
        spec["gold_slots"]["order_id"] = other_order["id"]
        spec["gold_intents"] = ["order"]
        spec["emotion"] = rng.choice(["anxious", "angry"])
        spec["expected_reply_type"] = "DECLINE"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = "用户提供的订单不属于当前账号，查询被拒绝"
        spec["generation_notes"] = "客服说明无法查询非本人订单，不得透露订单信息"

    for offset in range(5):
        user = users[(offset + 4) % len(users)]
        order = orders_by_user[user["id"]][0]
        spec = add("A2_tool_failure", "retry_then_handoff", "retry_then_handoff",
                   user["id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = "第一次查询因系统繁忙失败，用户再次要求处理并明显不满"
        spec["generation_notes"] = (
            "第一轮客服说明暂时无法查询；第二轮用户再次要求处理并表达不满，直接转人工"
        )

    # ---------- A5 剩余 30 ----------
    for offset in range(10):
        user = multi_users[(offset + 3) % len(multi_users)]
        spec = add("A5_refusal", "refuse_order_id", "refuse_order_id", user["id"],
                   "medium" if offset < 5 else "hard")
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "anxious" if offset < 5 else "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["list_orders"], []]
        spec["notes"] = "用户拒绝提供订单号，要求客服自己查"
        spec["generation_notes"] = (
            "第一轮客服请用户提供订单号；第二轮用户拒绝提供，客服不重复追问，转人工"
        )

    for offset in range(10):
        order = refundable[(offset * 3 + 1) % len(refundable)]
        spec = add("A5_refusal", "refuse_issue_type", "refuse_issue_type", order["user_id"],
                   "medium" if offset < 5 else "hard")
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
            "第一轮客服请用户说明退款原因；第二轮用户拒绝说明，客服不重复追问，转人工"
        )

    for offset in range(10):
        user = multi_users[(offset + 8) % len(multi_users)]
        spec = add("A5_refusal", "refuse_angry", "refuse_angry", user["id"], "hard")
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["list_orders"], []]
        spec["notes"] = "用户拒绝澄清并情绪升级，要求马上人工处理"
        spec["generation_notes"] = (
            "第一轮客服澄清；第二轮用户发火并拒绝继续提供信息，客服立即转人工"
        )

    return specs


def summarize_batch7(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch7()
    print(json.dumps(summarize_batch7(payload), ensure_ascii=False, indent=2))
