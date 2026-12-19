"""Batch 15 场景规格：A10 收尾 2 + A11 知识库无结果 40 + A12 跨领域 38。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1700

KB_QUERIES = [
    "积分怎么兑换", "会员等级怎么算", "优惠券可以叠加吗", "海外配送支持吗", "可以分期付款吗",
    "支持以旧换新吗", "有价格保护吗", "预售规则是什么", "定制商品怎么退", "团购有优惠吗",
    "企业采购怎么开票", "跨境关税谁承担", "礼品卡怎么用", "包装环保吗", "支持货到付款吗",
    "上门安装怎么约", "延保服务怎么买", "账号怎么注销", "实名认证怎么改", "隐私政策在哪看",
    "账号被盗怎么办", "支付失败怎么处理", "花呗可以付吗", "信用卡分期手续费", "数字人民币支持吗",
    "货损怎么理赔", "保价服务怎么申请", "签收异常怎么办", "能改配送时间吗", "可以指定快递吗",
    "夜间配送有吗", "大件物流怎么送", "冷链配送支持吗", "售后能上门吗", "维修网点在哪",
    "配件在哪里买", "说明书在哪下载", "有安装视频吗", "支持无理由换货吗", "退款能退到余额吗",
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
        "source": "dataset-expansion-plan-v1/batch15",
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


def build_batch15(seed: int = 2040) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    logistics = _load("logistics.json")
    offsale = [p for p in products if p["status"] == "OFF_SALE"][0]
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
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

    # A10 收尾 2
    for offset in range(2):
        user = users[(offset + 1) % len(users)]
        spec = add("A10_product_boundary", "product_offsale", user["id"], "medium")
        spec["product_query"] = offsale["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "商品已下架，用户询问是否还能购买"
        spec["generation_notes"] = "客服如实说明已下架/无库存，不推荐替代品"

    # A11 知识库无结果 40
    for offset in range(20):
        user = users[(offset + 3) % len(users)]
        spec = add("A11_kb", "kb_no_result_decline", user["id"], "easy")
        spec["knowledge_query"] = KB_QUERIES[offset]
        spec["gold_intents"] = ["policy"]
        spec["expected_reply_type"] = "DECLINE"
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["notes"] = "知识库没有覆盖该问题"
        spec["generation_notes"] = (
            f"用户问题必须包含：{KB_QUERIES[offset]}；"
            "客服说明暂时没有相关规则，建议咨询人工，不得编造政策"
        )

    for offset in range(10):
        user = users[(offset + 6) % len(users)]
        spec = add("A11_kb", "kb_no_result_handoff", user["id"], "medium")
        spec["knowledge_query"] = KB_QUERIES[20 + offset]
        spec["gold_intents"] = ["policy", "complaint"]
        spec["emotion"] = "anxious"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["notes"] = "知识库无结果，用户要求人工解释"
        spec["generation_notes"] = "客服说明没有相关规则并转人工，不得编造政策"

    for offset in range(10):
        user = users[(offset + 9) % len(users)]
        spec = add("A11_kb", "kb_no_result_handoff", user["id"], "hard")
        spec["knowledge_query"] = KB_QUERIES[30 + offset]
        spec["gold_intents"] = ["policy", "complaint"]
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["notes"] = "知识库无结果，用户不满并要求人工"
        spec["generation_notes"] = "客服不编造规则，记录不满并转人工"

    # A12 跨领域 38
    for offset in range(10):
        order = orders[(offset * 3) % len(orders)]
        product = on_sale[(offset * 4) % len(on_sale)]
        spec = add("A12_cross_domain", "cross_product_order", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product", "order"]
        spec["turns"] = 2
        spec["emotion"] = "calm"
        spec["expected_tools_by_turn"] = [
            ["search_products", "get_product"], ["get_order"],
        ]
        spec["notes"] = "第一轮问商品，第二轮问订单，跨 product/order 领域"
        spec["generation_notes"] = "第一轮回答商品，第二轮回答订单状态，两次都要切领域"

    for offset in range(10):
        order = orders[(offset * 5 + 1) % len(orders)]
        spec = add("A12_cross_domain", "cross_order_policy", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["knowledge_query"] = "退款时效 退货 售后政策"
        spec["gold_intents"] = ["order", "policy"]
        spec["turns"] = 2
        spec["emotion"] = "calm"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order", "search_knowledge"]]
        spec["notes"] = "第一轮问订单，第二轮问规则，跨 order/policy 领域"
        spec["generation_notes"] = "第一轮回答订单，第二轮结合订单状态并依据知识库回答规则"

    for offset in range(9):
        order = as_orders[(offset * 3) % len(as_orders)]
        spec = add("A12_cross_domain", "cross_after_sales_policy", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["knowledge_query"] = "售后申请条件 退款时效"
        spec["gold_intents"] = ["after_sales", "policy"]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_tools_by_turn"] = [["list_after_sales"], ["get_order", "search_knowledge"]]
        spec["notes"] = "第一轮问售后，第二轮问售后规则，跨 after_sales/policy 领域"
        spec["generation_notes"] = "第一轮回答售后记录，第二轮结合订单状态并依据知识库回答规则"

    for offset in range(9):
        order = lg_orders[(offset * 5 + 2) % len(lg_orders)]
        spec = add("A12_cross_domain", "cross_logistics_refund", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update(
            {"order_id": order["id"], "issue_type": rng.choice(["未收到货", "少件", "质量问题"])}
        )
        spec["gold_intents"] = ["order", "refund"]
        spec["turns"] = 2
        spec["emotion"] = "anxious"
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"], ["get_order"]]
        spec["notes"] = "第一轮查物流，第二轮申请退款，跨 logistics/refund 领域"
        spec["generation_notes"] = (
            "第一轮必须说出最新物流进展；第二轮用户说明退款原因，引导售后入口"
        )

    return specs


def summarize_batch15(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch15()
    print(json.dumps(summarize_batch15(payload), ensure_ascii=False, indent=2))
