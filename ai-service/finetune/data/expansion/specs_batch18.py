"""Batch 18 场景规格：A14 收尾 22 + A15 历史截断/超长会话 50。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 2000

TYPO_STYLES = [
    "把「订单」写成「订dan」，把「物流」写成「物留」",
    "把「发货」写成「发获」，把「快递」写成「快第」",
    "把「查询」写成「查寻」，把「到达」写成「到答」",
    "把「退款」写成「退宽」，把「售后」写成「售候」",
]
DIALECT_STYLES = [
    "粤语口语：用「呢个」「点解」「仲未」「唔该」等词",
    "四川话口语：用「晓得」「咋个」「莫得」「巴适」等词",
    "东北话口语：用「咋整」「老铁」「贼慢」「嘎嘎」等词",
]
MIXED_STYLES = [
    "中英混说：order、refund、check、delay 等英文词夹杂中文",
    "中英混说：用「my order」「how long」「refund」这类短语",
]
LONG_STYLES = [
    "先讲一大段购买经过和等待感受，最后才问订单到哪了",
    "先描述家里人等收货的情况，再问物流进度",
    "先说之前几次购物体验，再问这一单什么时候到",
    "先解释自己为什么着急，再问快递派送到哪了",
    "先讲和同事一起下单的经过，再问自己这单的物流",
]
HISTORY_STYLES = [
    "对话中途聊了商品和规则，最后回到最早的订单",
    "中间插入了商品咨询和平台规则问题，最后追问物流",
    "前几轮闲聊较多，最后才问最早那笔订单",
    "先问订单，再聊商品和退货规则，最后又问这单物流",
    "中间问了不少无关问题，最后要求查最早的订单",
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
        "source": "dataset-expansion-plan-v1/batch18",
        "user_id": user_id,
        "order_id": None,
        "first_order_id": None,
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


def build_batch18(seed: int = 2043) -> list[dict[str, Any]]:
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

    # A14 收尾：错别字 8
    for offset in range(4):
        order = lg_orders[(offset * 43 + 9) % len(lg_orders)]
        difficulty = "easy" if offset < 3 else "medium"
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

    for offset in range(4):
        product = on_sale[(offset * 13 + 7) % len(on_sale)]
        difficulty = "easy" if offset < 2 else "medium"
        spec = add("A14_language_variants", "typo_product", users[(offset + 2) % len(users)]["id"], difficulty)
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户输入含错别字，商品名保持可识别"
        spec["generation_notes"] = (
            f"用户话术带错别字：{TYPO_STYLES[offset % len(TYPO_STYLES)]}；"
            f"商品名「{product['name']}」保留，客服查商品并回答价格/库存"
        )

    # A14 收尾：方言 5
    for offset in range(3):
        order = lg_orders[(offset * 47 + 11) % len(lg_orders)]
        difficulty = "easy" if offset < 2 else "medium"
        spec = add("A14_language_variants", "dialect_order_logistics", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户用方言口语询问物流"
        spec["generation_notes"] = (
            f"用户话术使用方言：{DIALECT_STYLES[offset % len(DIALECT_STYLES)]}；"
            f"订单号 {order['id']} 保持原样，客服按标准普通话回答"
        )

    for offset in range(2):
        product = on_sale[(offset * 17 + 3) % len(on_sale)]
        difficulty = "easy" if offset == 0 else "medium"
        spec = add("A14_language_variants", "dialect_product", users[(offset + 8) % len(users)]["id"], difficulty)
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户用方言询问商品"
        spec["generation_notes"] = (
            f"用户话术使用方言：{DIALECT_STYLES[(offset + 1) % len(DIALECT_STYLES)]}；"
            f"商品名「{product['name']}」保留，客服回答价格/库存"
        )

    # A14 收尾：中英混说 4
    for offset in range(2):
        order = lg_orders[(offset * 53 + 13) % len(lg_orders)]
        spec = add("A14_language_variants", "mixed_order", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["notes"] = "用户中英混说询问订单/物流"
        spec["generation_notes"] = (
            f"用户话术中英混说：{MIXED_STYLES[offset % len(MIXED_STYLES)]}；"
            f"订单号 {order['id']} 保持原样，客服正常回答"
        )

    for offset in range(2):
        order = refundable[(offset * 59 + 7) % len(refundable)]
        issue = ["未收到货", "少件", "质量问题"][offset % 3]
        difficulty = "medium" if offset == 0 else "hard"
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

    # A14 收尾：长文本 5
    for offset in range(5):
        order = lg_orders[(offset * 61 + 17) % len(lg_orders)]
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

    # A15 历史保留 20（5 轮）
    for offset in range(20):
        order = lg_orders[(offset * 67 + 3) % len(lg_orders)]
        product = on_sale[(offset * 19 + 5) % len(on_sale)]
        spec = add("A15_history", "history_retain", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "退款时效 退货 售后政策"
        spec["gold_intents"] = ["order"]
        spec["turns"] = 5
        spec["expected_tools_by_turn"] = [
            ["get_order"], ["search_products", "get_product"],
            ["search_knowledge"], [], ["get_order", "get_logistics"],
        ]
        spec["notes"] = "首轮确认订单，中间聊商品/规则/闲聊，末轮回到该订单"
        spec["generation_notes"] = (
            f"五轮；{HISTORY_STYLES[offset % len(HISTORY_STYLES)]}；"
            f"第一轮给出订单号 {order['id']}，中间轮不再重复订单号，"
            "末轮用户只说「这个订单/刚才那单」并问物流，客服必须记住并使用最早确认的订单号"
        )

    # A15 历史截断后合理重问 15（5 轮）
    for offset in range(15):
        order = lg_orders[(offset * 71 + 9) % len(lg_orders)]
        product = on_sale[(offset * 23 + 2) % len(on_sale)]
        spec = add("A15_history", "history_reask", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "退款时效 退货 售后政策"
        spec["gold_intents"] = ["order"]
        spec["turns"] = 5
        spec["expected_tools_by_turn"] = [
            ["get_order", "get_logistics"], ["search_products"],
            [], [], ["get_order", "get_logistics"],
        ]
        spec["notes"] = "早期订单信息可能因历史截断丢失，末轮应先澄清再查询"
        spec["generation_notes"] = (
            f"五轮；第一轮用户给出订单号 {order['id']} 并查物流，第二轮问商品，第三轮闲聊；"
            "第四轮用户只说「帮我查下物流」不重复订单号，客服应澄清是哪一单；"
            f"第五轮用户补充订单号 {order['id']}，客服再回答物流"
        )

    # A15 历史截断后合理重问（加强版）15（5 轮）
    for offset in range(15):
        order = lg_orders[(offset * 83 + 31) % len(lg_orders)]
        product = on_sale[(offset * 31 + 13) % len(on_sale)]
        spec = add("A15_history", "history_reask", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["knowledge_query"] = "退款时效 退货 售后政策"
        spec["gold_intents"] = ["order"]
        spec["turns"] = 5
        spec["expected_tools_by_turn"] = [
            ["get_order", "get_logistics"], ["search_products"],
            [], [], ["get_order", "get_logistics"],
        ]
        spec["notes"] = "长会话早期订单信息可能被截断，末轮应先澄清再查询"
        spec["generation_notes"] = (
            f"五轮；第一轮用户给出订单号 {order['id']} 并查物流，中间几轮聊商品和闲聊；"
            "第四轮用户只说「刚才那单到哪了」不重复订单号，客服应澄清是哪一单；"
            f"第五轮用户补充订单号 {order['id']}，客服再回答物流"
        )

    return specs


def summarize_batch18(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch18()
    print(json.dumps(summarize_batch18(payload), ensure_ascii=False, indent=2))
