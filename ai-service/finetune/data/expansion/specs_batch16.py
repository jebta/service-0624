"""Batch 16 场景规格：A12 收尾 42 + A13 多消息合并 38。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1800

GREETINGS = [
    "你好", "在吗", "客服你好", "打扰一下", "请问在吗", "嗨", "您好呀", "有人吗",
    "麻烦问一下", "客服在不在", "你好呀", "在忙吗", "想问个事", "您好", "请问一下",
    "哈喽", "客服小姐姐在吗", "在的麻烦回下", "你好客服", "打扰了",
]
MERGE_STYLES = [
    "第一条先发订单号，第二条再问物流",
    "第一条问物流，第二条才补订单号",
    "第一条发订单号，第二条问什么时候能到",
    "第一条说订单号，第二条问快递到哪了",
    "第一条问发货没，第二条补订单号",
    "第一条发订单号，第二条问派送进度",
]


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
        "source": "dataset-expansion-plan-v1/batch16",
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


def build_batch16(seed: int = 2041) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    logistics = _load("logistics.json")
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
    lg_orders = [o for o in orders if o["id"] in {l["order_id"] for l in logistics}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # A12 收尾：product→order 10 + order→policy 10
    for offset in range(10):
        order = orders[(offset * 7 + 13) % len(orders)]
        product = on_sale[(offset * 5 + 3) % len(on_sale)]
        spec = add("A12_cross_domain", "cross_product_order", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product", "order"]
        spec["turns"] = 2
        spec["expected_tools_by_turn"] = [
            ["search_products", "get_product"], ["get_order"],
        ]
        spec["notes"] = "第一轮问商品，第二轮问订单，跨 product/order 领域"
        spec["generation_notes"] = (
            f"两轮；第一轮只聊商品「{product['name']}」，第二轮用户才给出订单号并问订单状态；"
            "两次回复都要切换领域"
        )

    for offset in range(10):
        order = orders[(offset * 7 + 17) % len(orders)]
        spec = add("A12_cross_domain", "cross_order_policy", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["knowledge_query"] = "退款时效 退货 售后政策"
        spec["gold_intents"] = ["order", "policy"]
        spec["turns"] = 2
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order", "search_knowledge"]]
        spec["notes"] = "第一轮问订单，第二轮问规则，跨 order/policy 领域"
        spec["generation_notes"] = (
            "两轮；第一轮只问订单状态，第二轮追问退款/退货规则；"
            "第二轮只依据知识库回答规则，绝对不要提及订单状态（已发货/已签收/运输中）"
            "或订单金额，最多引用订单号"
        )

    # A12 收尾：after_sales→policy 11（3 轮，末尾转人工）
    for offset in range(11):
        order = as_orders[(offset * 5 + 2) % len(as_orders)]
        spec = add("A12_cross_domain", "cross_after_sales_policy", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["knowledge_query"] = "售后申请条件 退款时效"
        spec["gold_intents"] = ["after_sales", "policy", "complaint"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [
            ["list_after_sales"], ["get_order", "search_knowledge"], [],
        ]
        spec["notes"] = "售后进度→规则追问→特殊情况转人工，三次切换领域"
        spec["generation_notes"] = (
            "三轮；第一轮问售后进度，第二轮问售后/退款规则，"
            "第三轮用户说明特殊情况并要求人工处理；客服最后转人工"
        )

    # A12 收尾：logistics→refund 11（3 轮，先澄清问题类型再引导售后）
    for offset in range(11):
        order = lg_orders[(offset * 7 + 4) % len(lg_orders)]
        issue_type = ["未收到货", "少件", "质量问题"][offset % 3]
        spec = add("A12_cross_domain", "cross_logistics_refund", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": issue_type})
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 3
        spec["emotion"] = "anxious"
        spec["expected_tools_by_turn"] = [
            ["get_order", "get_logistics"], [], ["get_order"],
        ]
        spec["notes"] = "物流查询→提出退款但未说明原因→补充原因后引导售后"
        spec["generation_notes"] = (
            f"三轮；第一轮查物流，第二轮说想退款但先不说明具体原因，"
            f"第三轮才补充原因「{issue_type}」；客服第二轮澄清，第三轮给出售后入口"
        )

    # A13 问候 + 问题 20（一条消息内含两条子消息）
    for offset in range(20):
        product = on_sale[(offset * 3 + 1) % len(on_sale)]
        user = users[(offset + 4) % len(users)]
        spec = add("A13_merged_messages", "merged_greeting_product", user["id"], "easy")
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户把问候和商品问题分成两条消息连续发送"
        spec["generation_notes"] = (
            f"用户话术必须是两条子消息用换行符合并：第一条是问候「{GREETINGS[offset]}」，"
            f"第二条问商品「{product['name']}」的价格/库存；客服只回答一次"
        )

    # A13 订单号 + 问题 18
    for offset in range(18):
        order = lg_orders[(offset * 3 + 5) % len(lg_orders)]
        spec = add("A13_merged_messages", "merged_order_logistics", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户分两条消息发送订单号和物流问题"
        spec["generation_notes"] = (
            f"用户话术必须是两条子消息用换行符合并：{MERGE_STYLES[offset % len(MERGE_STYLES)]}；"
            "客服合并理解后回答物流进展"
        )

    return specs


def summarize_batch16(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch16()
    print(json.dumps(summarize_batch16(payload), ensure_ascii=False, indent=2))
