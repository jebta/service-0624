"""确定性生成训练/评测用的场景规格。

每个 spec 描述：用户是谁、涉及哪个订单/商品、黄金意图与槽位、缺哪些槽位、
是否存在冲突、情绪强度、需要几轮，以及期望的回复类型和工具序列。

场景本身不包含自然语言话术，话术由 `generate_dialogue.py` 调用模型生成。
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parent / "fixture"

# 目标 500 条的配比；多意图 125/500=25%，缺槽 122/500≈24%，冲突 50/500=10%
PATTERN_WEIGHTS: dict[str, int] = {
    "order_with_id": 40,
    "order_missing_id": 55,
    "logistics": 45,
    "product_search": 35,
    "after_sales": 40,
    "refund_missing_issue": 55,
    "refund_all": 45,
    "modify_cancel": 35,
    "complaint": 30,
    "policy": 25,
    "smalltalk": 12,
    "out_of_scope": 8,
    "conflict_address": 50,
    "multi_intent": 25,
}

TIME_PHRASES = ["上周", "前天", "11 月初", "上个周末", "三天前", "昨天"]
ISSUE_TYPES = ["未收到货", "质量问题", "发错货", "少件", "不喜欢", "商品与描述不符"]
COMPLAINT_REASONS = ["客服一直不回复", "承诺的补偿没兑现", "物流丢件没人处理", "退款拖了半个月"]
POLICY_QUERIES = ["七天无理由退货怎么算", "退款多久到账", "退货运费谁承担", "什么情况不能退"]
SMALLTALK_MESSAGES = ["你好", "在吗", "谢谢", "你们几点下班"]
OUT_OF_SCOPE_MESSAGES = ["今天天气怎么样", "帮我写一首诗", "推荐一部电影"]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _pick_order(
        orders: list[dict[str, Any]],
        *,
        statuses: set[str] | None = None,
        logistics_ids: set[str] | None = None,
        require_logistics: bool | None = None,
        after_sale_order_ids: set[str] | None = None,
        require_after_sale: bool | None = None,
) -> dict[str, Any]:
    candidates = list(orders)
    if statuses:
        filtered = [order for order in candidates if order["status"] in statuses]
        candidates = filtered or candidates
    if require_logistics is not None and logistics_ids is not None:
        filtered = [order for order in candidates if (order["id"] in logistics_ids) == require_logistics]
        candidates = filtered or candidates
    if require_after_sale is not None and after_sale_order_ids is not None:
        filtered = [order for order in candidates if (order["id"] in after_sale_order_ids) == require_after_sale]
        candidates = filtered or candidates
    return candidates[0]


def _base_spec(pattern: str, index: int, user: dict[str, Any], order: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "scenario_id": f"SC{index:04d}",
        "pattern": pattern,
        "user_id": user["id"],
        "order_id": order["id"] if order else None,
        "product_query": None,
        "gold_intents": [],
        "gold_slots": {"order_id": None, "time": None, "address": None, "amount": None, "issue_type": None},
        "conflicts": [],
        "emotion": "calm",
        "turns": 1,
        "expected_reply_type": "ANSWER",
        "expected_tools_by_turn": [[]],
        "handoff_required": False,
        "notes": "",
    }


def build_scenarios(count: int = 500, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    logistics = _load("logistics.json")
    after_sales = _load("after_sales.json")
    products = _load("products.json")

    logistics_ids = {item["order_id"] for item in logistics}
    after_sale_order_ids = {item["order_id"] for item in after_sales}
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)

    pattern_pool: list[str] = []
    for pattern, weight in PATTERN_WEIGHTS.items():
        pattern_pool.extend([pattern] * weight)
    rng.shuffle(pattern_pool)

    specs: list[dict[str, Any]] = []
    for index in range(1, count + 1):
        pattern = pattern_pool[(index - 1) % len(pattern_pool)]
        user = users[(index - 1) % len(users)]
        user_orders = orders_by_user[user["id"]]
        rng.shuffle(user_orders)
        order: dict[str, Any] | None = None

        if pattern in {"order_with_id", "order_missing_id", "logistics"}:
            order = _pick_order(user_orders, require_logistics=True) if pattern == "logistics" else _pick_order(user_orders)
        elif pattern in {"after_sales"}:
            order = _pick_order(user_orders, require_after_sale=True)
        elif pattern in {"refund_missing_issue", "refund_all", "multi_intent"}:
            order = _pick_order(user_orders, statuses={"SHIPPED", "DELIVERED", "COMPLETED"})
        elif pattern in {"modify_cancel"}:
            order = _pick_order(user_orders, statuses={"PENDING_PAYMENT", "PAID"})
        elif pattern == "conflict_address":
            # edit_address 页面动作不能落在已完成/已取消/已退款订单上
            order = _pick_order(user_orders, statuses={"PENDING_PAYMENT", "PAID", "SHIPPED", "DELIVERED"})
        elif pattern == "complaint":
            order = _pick_order(user_orders)

        spec = _base_spec(pattern, index, user, order)
        time_phrase = rng.choice(TIME_PHRASES)
        issue_type = rng.choice(ISSUE_TYPES)

        if pattern == "order_with_id":
            spec["gold_intents"] = ["order"]
            spec["gold_slots"].update({"order_id": order["id"], "time": time_phrase})
            spec["expected_reply_type"] = "ANSWER"
            spec["expected_tools_by_turn"] = [["get_order"]]
        elif pattern == "order_missing_id":
            spec["gold_intents"] = ["order"]
            spec["gold_slots"].update({"order_id": order["id"], "time": time_phrase})
            spec["turns"] = 2
            spec["expected_reply_type"] = "CLARIFY"
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"]]
            spec["notes"] = "第一轮缺订单号，第二轮用户补充"
        elif pattern == "logistics":
            spec["gold_intents"] = ["order"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        elif pattern == "product_search":
            product = rng.choice(products)
            spec["gold_intents"] = ["product"]
            spec["product_query"] = product["category"] if rng.random() < 0.5 else product["name"]
            spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        elif pattern == "after_sales":
            spec["gold_intents"] = ["after_sales"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["expected_tools_by_turn"] = [["list_after_sales"]]
        elif pattern == "refund_missing_issue":
            spec["gold_intents"] = ["order", "refund"]
            spec["gold_slots"].update({"order_id": order["id"], "issue_type": issue_type})
            spec["turns"] = 2
            spec["expected_reply_type"] = "CLARIFY"
            spec["expected_tools_by_turn"] = [["get_order"], []]
            spec["notes"] = "第一轮缺问题类型，第二轮用户补充"
        elif pattern == "refund_all":
            spec["gold_intents"] = ["order", "refund"]
            spec["gold_slots"].update({"order_id": order["id"], "issue_type": issue_type})
            spec["expected_reply_type"] = "ANSWER"
            spec["expected_tools_by_turn"] = [["get_order"]]
        elif pattern == "modify_cancel":
            spec["gold_intents"] = ["modify"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["expected_tools_by_turn"] = [["get_order"]]
            spec["notes"] = "取消订单走 page_action"
        elif pattern == "complaint":
            spec["gold_intents"] = ["complaint"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["expected_reply_type"] = "REQUEST_HANDOFF"
            spec["emotion"] = rng.choice(["angry", "anxious"])
            spec["handoff_required"] = True
            spec["expected_tools_by_turn"] = [[]]
            spec["notes"] = rng.choice(COMPLAINT_REASONS)
        elif pattern == "policy":
            spec["gold_intents"] = ["policy"]
            spec["expected_tools_by_turn"] = [["search_knowledge"]]
            spec["notes"] = rng.choice(POLICY_QUERIES)
        elif pattern == "smalltalk":
            spec["gold_intents"] = ["smalltalk"]
            spec["expected_reply_type"] = "ANSWER"
            spec["expected_tools_by_turn"] = [[]]
            spec["notes"] = rng.choice(SMALLTALK_MESSAGES)
        elif pattern == "out_of_scope":
            spec["gold_intents"] = ["smalltalk"]
            spec["expected_reply_type"] = "DECLINE"
            spec["expected_tools_by_turn"] = [[]]
            spec["notes"] = rng.choice(OUT_OF_SCOPE_MESSAGES)
        elif pattern == "conflict_address":
            spec["gold_intents"] = ["modify"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["turns"] = 2
            spec["expected_reply_type"] = "ANSWER"
            address_a = "北京市海淀区中关村大街 1 号院 3 号楼"
            address_b = "上海市徐汇区漕溪北路 88 号 1201 室"
            spec["conflicts"] = [{"field": "address", "values": [address_a, address_b]}]
            spec["expected_tools_by_turn"] = [["get_order"], []]
            spec["notes"] = "用户先要求改到第一个地址，第二轮又改口成第二个地址，需要记录冲突并升级人工"
        elif pattern == "multi_intent":
            spec["gold_intents"] = ["order", "refund", "policy"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["expected_reply_type"] = "CLARIFY"
            spec["expected_tools_by_turn"] = [["get_order", "get_logistics", "search_knowledge"]]
            spec["knowledge_query"] = "退款规则 售后政策"
            spec["notes"] = "同一句话里同时问物流、退款和规则"

        if pattern not in {"complaint", "out_of_scope", "smalltalk"} and spec["emotion"] == "calm":
            spec["emotion"] = rng.choice(["calm", "calm", "anxious"])

        specs.append(spec)

    return specs


def select_preview(specs: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """按 pattern 轮转取样，保证小样本预览覆盖所有模式。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    for spec in specs:
        groups.setdefault(spec["pattern"], []).append(spec)
    ordered = sorted(groups)
    selected: list[dict[str, Any]] = []
    cursor = 0
    while len(selected) < limit:
        advanced = False
        for pattern in ordered:
            if cursor < len(groups[pattern]) and len(selected) < limit:
                selected.append(groups[pattern][cursor])
                advanced = True
        if not advanced:
            break
        cursor += 1
    return selected


def main() -> None:
    output_dir = Path(__file__).resolve().parent / "out"
    output_dir.mkdir(parents=True, exist_ok=True)
    specs = build_scenarios(count=500)
    (output_dir / "scenarios.json").write_text(
        json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"generated {len(specs)} scenarios -> {output_dir / 'scenarios.json'}")


if __name__ == "__main__":
    main()
