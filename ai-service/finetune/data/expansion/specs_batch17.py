"""Batch 17 场景规格：A13 收尾 22 + A14 语言变体 58。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1900

TYPO_STYLES = [
    "把「订单」写成「订dan」，把「物流」写成「物留」",
    "把「发货」写成「发获」，把「快递」写成「快第」",
    "把「查询」写成「查寻」，把「到达」写成「到答」",
    "把「退款」写成「退宽」，把「售后」写成「售候」",
    "把「麻烦」写成「麻凡」，把「帮忙」写成「帮慢」",
    "把「什么时候」写成「什么时侯」，把「发货」写成「发或」",
]
DIALECT_STYLES = [
    "粤语口语：用「呢个」「点解」「仲未」「唔该」等词",
    "四川话口语：用「晓得」「咋个」「莫得」「巴适」等词",
    "东北话口语：用「咋整」「老铁」「贼慢」「嘎嘎」等词",
    "上海话口语：用「侬」「哪能」「勿要」「老早」等词",
    "闽南语口语：用「汝」「按怎」「犹未」「多谢」等词",
]
MIXED_STYLES = [
    "中英混说：order、refund、check、delay 等英文词夹杂中文",
    "中英混说：用「my order」「how long」「refund」这类短语",
    "中英混说：把「物流」说成 logistics，把「发货」说成 ship",
    "中英混说：半句英文半句中文，但订单号和问题类型保持中文原样",
]
LONG_STYLES = [
    "先讲一大段购买经过和等待感受，最后才问订单到哪了",
    "先描述家里人等收货的情况，再问物流进度",
    "先说之前几次购物体验，再问这一单什么时候到",
    "先解释自己为什么着急，再问快递派送到哪了",
    "先讲和同事一起下单的经过，再问自己这单的物流",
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
        "source": "dataset-expansion-plan-v1/batch17",
        "user_id": user_id,
        "order_id": None,
        "wrong_order_id": None,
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


def build_batch17(seed: int = 2042) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    logistics = _load("logistics.json")
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    lg_orders = [o for o in orders if o["id"] in {l["order_id"] for l in logistics}]
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # A13 收尾：订单号+问题 2
    for offset in range(2):
        order = lg_orders[(offset * 11 + 7) % len(lg_orders)]
        spec = add("A13_merged_messages", "merged_order_logistics", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户分两条消息发送订单号和物流问题"
        spec["generation_notes"] = (
            "用户话术必须是两条子消息用换行符合并：第一条只发订单号，第二条问物流到哪了"
        )

    # A13 修正+问题 10
    for offset in range(10):
        order = lg_orders[(offset * 13 + 3) % len(lg_orders)]
        wrong = orders[(offset * 17 + 9) % len(orders)]
        if wrong["id"] == order["id"]:
            wrong = orders[(offset * 17 + 10) % len(orders)]
        spec = add("A13_merged_messages", "merged_correction", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["wrong_order_id"] = wrong["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户先报错订单号，随后在同一条消息里更正"
        spec["generation_notes"] = (
            f"用户话术必须是两条子消息用换行符合并：第一条说刚才发错了，把订单号写成 {wrong['id']}，"
            f"第二条更正为 {order['id']} 并问物流；客服只按更正后的订单号查询"
        )

    # A13 订单号+多个诉求 10（先澄清问题类型）
    for offset in range(10):
        order = lg_orders[(offset * 19 + 6) % len(lg_orders)]
        spec = add("A13_merged_messages", "merged_multi_ask", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "refund"]
        spec["gold_slots"]["issue_type"] = ["未收到货", "少件", "质量问题"][offset % 3]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"], ["get_order"]]
        spec["notes"] = "用户合并发送订单号+催物流+退款诉求，但未说明问题类型"
        spec["generation_notes"] = (
            "两轮；第一轮用户把订单号和「怎么还没到、我要退款」合并成一条消息，但不说明具体原因；"
            f"第二轮补充原因「{spec['gold_slots']['issue_type']}」；客服第一轮澄清，第二轮引导售后"
        )

    # A14 错别字 22：订单物流 12 + 商品 10
    for offset in range(12):
        order = lg_orders[(offset * 23 + 2) % len(lg_orders)]
        difficulty = "easy" if offset < 8 else "medium"
        spec = add("A14_language_variants", "typo_order_logistics", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户输入含错别字，订单号保持正确"
        spec["generation_notes"] = (
            f"用户话术带错别字：{TYPO_STYLES[offset % len(TYPO_STYLES)]}；"
            f"订单号 {order['id']} 保持原样，客服正确理解并回答物流"
        )

    for offset in range(10):
        product = on_sale[(offset * 7 + 5) % len(on_sale)]
        difficulty = "easy" if offset < 5 else "medium"
        spec = add("A14_language_variants", "typo_product", users[(offset + 7) % len(users)]["id"], difficulty)
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户输入含错别字，商品名保持可识别"
        spec["generation_notes"] = (
            f"用户话术带错别字：{TYPO_STYLES[(offset + 3) % len(TYPO_STYLES)]}；"
            f"商品名「{product['name']}」保留，客服查商品并回答价格/库存"
        )

    # A14 方言 15：订单物流 10 + 商品 5
    for offset in range(10):
        order = lg_orders[(offset * 29 + 4) % len(lg_orders)]
        difficulty = "easy" if offset < 6 else "medium"
        spec = add("A14_language_variants", "dialect_order_logistics", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户用方言口语询问物流"
        spec["generation_notes"] = (
            f"用户话术使用方言：{DIALECT_STYLES[offset % len(DIALECT_STYLES)]}；"
            f"订单号 {order['id']} 保持原样，客服按标准普通话回答物流"
        )

    for offset in range(5):
        product = on_sale[(offset * 11 + 2) % len(on_sale)]
        difficulty = "easy" if offset < 3 else "medium"
        spec = add("A14_language_variants", "dialect_product", users[(offset + 11) % len(users)]["id"], difficulty)
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户用方言询问商品"
        spec["generation_notes"] = (
            f"用户话术使用方言：{DIALECT_STYLES[(offset + 2) % len(DIALECT_STYLES)]}；"
            f"商品名「{product['name']}」保留，客服回答价格/库存"
        )

    # A14 中英混说 11：订单 6 + 退款 5
    for offset in range(6):
        order = lg_orders[(offset * 31 + 8) % len(lg_orders)]
        difficulty = "medium" if offset < 4 else "hard"
        spec = add("A14_language_variants", "mixed_order", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户中英混说询问订单/物流"
        spec["generation_notes"] = (
            f"用户话术中英混说：{MIXED_STYLES[offset % len(MIXED_STYLES)]}；"
            f"订单号 {order['id']} 保持原样，客服正常回答"
        )

    for offset in range(5):
        order = refundable[(offset * 37 + 11) % len(refundable)]
        issue = ["未收到货", "少件", "质量问题"][offset % 3]
        difficulty = "medium" if offset < 3 else "hard"
        spec = add("A14_language_variants", "mixed_refund", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "issue_type": issue})
        spec["gold_intents"] = ["refund"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["generation_notes"] = (
            f"用户话术中英混说：{MIXED_STYLES[(offset + 1) % len(MIXED_STYLES)]}；"
            f"订单号 {order['id']} 和问题类型「{issue}」保持中文原样，客服引导售后"
        )
        spec["notes"] = "用户中英混说提出退款"

    # A14 长文本 10（困难）
    for offset in range(10):
        order = lg_orders[(offset * 41 + 5) % len(lg_orders)]
        spec = add("A14_language_variants", "long_order", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户发送长文本，核心诉求是查询物流"
        spec["generation_notes"] = (
            f"用户话术是 150-300 字长文本：{LONG_STYLES[offset % len(LONG_STYLES)]}；"
            f"长文本中必须包含订单号 {order['id']}，客服提炼诉求并回答物流"
        )

    return specs


def summarize_batch17(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch17()
    print(json.dumps(summarize_batch17(payload), ensure_ascii=False, indent=2))
