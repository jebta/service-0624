"""Batch 02 场景规格：A3 多意图组合（3 种组合，80 条）。

覆盖：
- product + order：商品咨询 + 订单进度
- modify + refund：改地址 / 改不了转退款
- complaint + refund：商品问题退款 + 投诉
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 200
PRODUCT_ISSUES = ["质量问题", "发错货", "商品与描述不符"]
REFUND_ISSUES = ["不喜欢", "商品与描述不符", "质量问题"]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base_spec(index: int, subtype: str, pattern: str, user: dict[str, Any],
               *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A3_multi_intent",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": pattern,
        "source": "dataset-expansion-plan-v1/batch02",
        "user_id": user["id"],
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


def _eligible_users(users: list[dict[str, Any]], orders_by_user: dict[str, list[dict[str, Any]]],
                    statuses: set[str]) -> list[dict[str, Any]]:
    return [user for user in users if any(o["status"] in statuses for o in orders_by_user[user["id"]])]


def _order_for(user: dict[str, Any], orders_by_user: dict[str, list[dict[str, Any]]],
               statuses: set[str]) -> dict[str, Any]:
    candidates = [o for o in orders_by_user[user["id"]] if o["status"] in statuses]
    return candidates[0]


def build_batch2(seed: int = 2027) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)
    for items in orders_by_user.values():
        items.sort(key=lambda item: item["id"])

    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    active = {"PENDING_PAYMENT", "PAID", "SHIPPED", "DELIVERED"}
    modifiable = {"PAID"}
    refundable = {"SHIPPED", "DELIVERED", "COMPLETED"}
    terminal = {"COMPLETED"}

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, pattern: str, difficulty: str, statuses: set[str],
            def_first: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        nonlocal index
        index += 1
        pool = _eligible_users(users, orders_by_user, statuses) or users
        user = pool[(index - 1) % len(pool)]
        order = _order_for(user, orders_by_user, statuses)
        product = on_sale[(index - 1) % len(on_sale)]
        spec = _base_spec(index, subtype, pattern, user, difficulty=difficulty)
        spec.update(def_first)
        specs.append(spec)
        return spec, order, product

    # ---------- product + order（30） ----------
    for _ in range(13):
        spec, order, product = add(
            "product_order_explicit", "product_order_explicit", "easy", active,
            {"gold_intents": ["product", "order"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["search_products", "get_product", "get_order"]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["emotion"] = rng.choice(["calm", "calm", "anxious"])
        spec["notes"] = "用户同时询问商品信息和自己的订单进度"
        spec["generation_notes"] = (
            "一句话里同时问商品（价格/库存/尺码）和订单进度；"
            "用户话术必须原样包含订单号；商品名使用给定关键词，不要新增其他商品事实"
        )

    for _ in range(12):
        spec, order, product = add(
            "product_order_clarify", "product_order_clarify", "medium", active,
            {"gold_intents": ["product", "order"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "search_products", "get_product", "list_orders",
             ], ["get_order"]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["emotion"] = "anxious"
        spec["notes"] = "用户同时问商品和订单，但第一轮没有给订单号"
        spec["generation_notes"] = (
            "第一轮先回答商品问题，再请用户提供订单号，不得编造订单信息；"
            "第二轮用户补充订单号，再回答订单进度"
        )

    for _ in range(5):
        spec, order, product = add(
            "product_order_triple", "product_order_triple", "hard", active,
            {"gold_intents": ["product", "order", "policy"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [[
                 "search_products", "get_product", "get_order", "search_knowledge",
             ]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "退货 保修 售后政策"
        spec["notes"] = "同一句话里同时问商品、订单进度和平台规则"
        spec["generation_notes"] = (
            "三个诉求都要回答：商品信息、订单进度、平台规则；"
            "规则部分只能依据知识库内容，不得编造保修年限或赔付标准"
        )

    # ---------- modify + refund（25） ----------
    for _ in range(8):
        spec, order, _ = add(
            "modify_refund_explicit", "modify_refund_explicit", "easy", modifiable,
            {"gold_intents": ["modify", "refund"], "turns": 1,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["get_order"]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(REFUND_ISSUES)})
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["notes"] = "用户想改地址，同时说改不了就退款"
        spec["generation_notes"] = (
            "订单当前可以改地址，优先引导改地址，同时说明退款入口；"
            "不得声称已经完成修改或退款；用户话术要包含退款原因"
        )

    for _ in range(11):
        spec, order, _ = add(
            "modify_refund_clarify", "modify_refund_clarify", "medium", {"PAID", "SHIPPED", "DELIVERED"},
            {"gold_intents": ["modify", "refund"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["list_orders"], ["get_order"]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(REFUND_ISSUES)})
        spec["emotion"] = "anxious"
        spec["notes"] = "用户想改地址或退款，但第一轮没给订单号"
        spec["generation_notes"] = (
            "第一轮请用户提供订单号，不得猜测订单；"
            "第二轮用户给出订单号并决定直接退款，再引导退款入口"
        )

    for _ in range(6):
        spec, order, _ = add(
            "modify_refund_terminal", "modify_refund_terminal", "hard", terminal,
            {"gold_intents": ["modify", "refund"], "turns": 2,
             "expected_reply_type": "ANSWER",
             "expected_tools_by_turn": [["get_order"], ["get_order"]]},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(REFUND_ISSUES)})
        spec["emotion"] = "angry"
        spec["notes"] = "订单已完成或已取消，无法修改地址，用户转而要求退款并表达不满"
        spec["generation_notes"] = (
            "第一轮基于订单状态说明无法修改地址；"
            "第二轮用户决定退款并明显不满，引导退款入口，不得承诺补偿"
        )

    # ---------- complaint + refund（25） ----------
    for _ in range(5):
        spec, order, _ = add(
            "complaint_refund_handoff", "complaint_refund_handoff", "easy", refundable,
            {"gold_intents": ["complaint", "refund"], "turns": 1,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [[]], "handoff_required": True},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(PRODUCT_ISSUES)})
        spec["emotion"] = "angry"
        spec["notes"] = "商品有质量问题，用户同时要求退款和投诉"
        spec["generation_notes"] = (
            "不调用业务工具，直接转人工；交接摘要要包含商品问题、退款诉求和情绪，"
            "不得承诺赔偿金额"
        )

    for _ in range(14):
        spec, order, _ = add(
            "complaint_refund_escalate", "complaint_refund_escalate", "medium", refundable,
            {"gold_intents": ["complaint", "refund"], "turns": 2,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [["get_order"], []], "handoff_required": True},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(PRODUCT_ISSUES)})
        spec["emotion"] = "angry"
        spec["notes"] = "先给退款入口并安抚，用户仍坚持投诉"
        spec["generation_notes"] = (
            "第一轮回答退款入口并安抚，第二轮用户坚持投诉，不再重复解释，直接转人工；"
            "交接摘要包含退款诉求和情绪"
        )

    for _ in range(6):
        spec, order, _ = add(
            "complaint_refund_triple", "complaint_refund_triple", "hard", refundable,
            {"gold_intents": ["complaint", "refund", "policy"], "turns": 1,
             "expected_reply_type": "REQUEST_HANDOFF",
             "expected_tools_by_turn": [["get_order", "search_knowledge"]],
             "handoff_required": True},
        )
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": rng.choice(PRODUCT_ISSUES)})
        spec["knowledge_query"] = "退货 赔付 售后政策"
        spec["emotion"] = "angry"
        spec["notes"] = "商品问题要求退款，同时投诉并追问赔偿规则"
        spec["generation_notes"] = (
            "先查订单和知识库，再转人工；不得编造赔偿金额或承诺；"
            "交接摘要要包含退款、投诉和规则咨询三个诉求"
        )

    return specs


def summarize_batch2(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch2()
    print(json.dumps(summarize_batch2(payload), ensure_ascii=False, indent=2))
