"""测试集补充分片（Batch 23）：补 T12、browse/open/view、smalltalk 覆盖。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
FIXTURE_DIR = DATA_DIR / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 4000

BROWSE_TEXTS = [
    "我的订单有哪些？", "帮我看看我的订单", "我想查一下所有订单", "订单列表在哪里看",
    "我最近买了什么", "把我名下的订单列出来", "我想看看历史订单", "能查我的订单记录吗",
    "我全部的订单在哪", "帮我把订单都找出来", "我想浏览一下订单", "我买过哪些东西",
    "订单记录给我看一下", "看看我有没有待发货的订单", "我想查订单列表",
]
SMALLTALK_TEXTS = [
    "你好呀", "在吗", "客服你好", "嗨", "早上好", "晚上好", "有人吗", "打扰一下",
    "你好，在忙吗", "哈喽", "客服小姐姐在吗", "请问在不在", "你好客服", "在的麻烦回下", "您好呀",
]
KB_QUERIES = [
    ("你们支持企业采购吗？", "decline"), ("会员积分怎么用？", "decline"),
    ("可以开电子发票吗？", "decline"), ("支持跨境配送吗？", "decline"),
    ("有价格保护吗？", "decline"), ("积分能抵现吗？我需要人工解释", "handoff"),
    ("会员等级怎么算？转人工", "handoff"), ("优惠券可以叠加吗？给我转人工", "handoff"),
    ("海外配送怎么收费？我要人工", "handoff"), ("礼品卡怎么用？请转人工", "handoff"),
]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"TEST{ID_BASE + index:04d}",
        "category": "T15_test_supplement",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/test-supplement",
        "data_origin": "synthetic_test",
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


def build_test23() -> list[dict[str, Any]]:
    users = _load("users.json")
    orders = _load("orders.json")
    after_sales = _load("after_sales.json")
    all_orders = orders
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, subtype, user_id, difficulty)
        specs.append(spec)
        return spec

    # T12: 知识库无结果 10
    for offset, (query, mode) in enumerate(KB_QUERIES):
        spec = add("test_kb_no_result", users[(offset + 2) % len(users)]["id"],
                   "easy" if offset < 3 else "medium" if offset < 7 else "hard")
        spec["knowledge_query"] = query
        spec["gold_intents"] = ["policy"] if mode == "decline" else ["policy", "complaint"]
        spec["expected_reply_type"] = "DECLINE" if mode == "decline" else "REQUEST_HANDOFF"
        spec["handoff_required"] = mode == "handoff"
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["notes"] = f"知识库无结果：{mode}"
        spec["generation_notes"] = (
            f"单轮；用户问「{query}」，知识库没有相关规则，"
            + ("客服礼貌说明无法确认，不得编造" if mode == "decline" else "用户明确要求人工，客服转人工")
        )

    # browse_orders 15
    for offset, text in enumerate(BROWSE_TEXTS):
        spec = add("test_browse_orders", users[(offset + 4) % len(users)]["id"],
                   "easy" if offset < 5 else "medium" if offset < 10 else "hard")
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["list_orders"]]
        spec["notes"] = "打开订单列表"
        spec["generation_notes"] = f"单轮；用户说「{text}」，客服列出订单并给出订单列表入口"

    # open_order_detail 15
    for offset in range(15):
        order = all_orders[(offset * 7 + 1) % len(all_orders)]
        spec = add("test_open_order_detail", order["user_id"],
                   "easy" if offset < 5 else "medium" if offset < 10 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = "打开订单详情"
        spec["generation_notes"] = (
            f"单轮；用户用不同说法要求查看订单 {order['id']} 的详情，客服确认订单并给出详情入口"
        )

    # view_after_sales 15
    for offset in range(15):
        order = as_orders[(offset * 3 + 1) % len(as_orders)]
        spec = add("test_view_after_sales", order["user_id"],
                   "easy" if offset < 5 else "medium" if offset < 10 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["after_sales"]
        spec["expected_tools_by_turn"] = [["get_order", "list_after_sales"]]
        spec["notes"] = "查看订单售后进度"
        spec["generation_notes"] = (
            f"单轮；用户要求查看订单 {order['id']} 的售后进度，客服回答进度并给出售后详情入口"
        )

    # smalltalk 15
    for offset, text in enumerate(SMALLTALK_TEXTS):
        spec = add("test_smalltalk", users[(offset + 6) % len(users)]["id"],
                   "easy" if offset < 10 else "medium")
        spec["gold_intents"] = ["smalltalk"]
        spec["expected_tools_by_turn"] = [[]]
        spec["notes"] = "寒暄"
        spec["generation_notes"] = f"单轮；用户说「{text}」，客服简短问候并询问需求"

    return specs


def summarize_test23(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    print(json.dumps(summarize_test23(build_test23()), ensure_ascii=False, indent=2))
