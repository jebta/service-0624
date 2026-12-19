"""Batch 11 场景规格：A7 页面动作 72 + A8 金额槽位首批 8。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1300

BROWSE_HINTS = [
    "帮我打开订单列表", "我想看看我的全部订单", "订单列表在哪打开", "把订单页给我打开",
    "我要看我的订单", "打开我的订单页面", "给我看看订单列表", "订单都在哪看",
    "帮我进订单列表", "我想查我所有订单", "打开全部订单", "订单页面怎么进",
    "帮我打开我的订单", "我想浏览一下订单", "把全部订单列出来", "进入我的订单",
    "我要查看订单列表", "打开订单管理页", "给我打开全部订单", "订单列表打开一下",
    "我想看历史订单", "帮我进入订单页", "打开我的全部订单", "订单在哪里查看",
]
OPEN_HINTS = [
    "打开订单 {id} 的详情", "我想看订单 {id} 详情页", "订单 {id} 点进去看看",
    "帮我打开 {id} 的订单详情", "查看 {id} 这个订单", "订单 {id} 的页面打开一下",
    "我要看 {id} 的订单信息", "打开 {id} 详情页", "帮我进 {id} 看一下",
    "订单 {id} 里面是什么情况", "打开 {id} 订单页", "我想看 {id} 的详情",
]
VIEW_HINTS = [
    "打开订单 {id} 的售后详情", "我想看 {id} 的售后进度页", "订单 {id} 售后页面打开",
    "帮我看 {id} 的售后记录", "打开 {id} 售后详情页", "订单 {id} 的售后到哪了，打开看看",
    "我要看 {id} 的售后单", "帮我进 {id} 的售后页面", "打开 {id} 售后详情",
    "订单 {id} 售后进度在哪看", "把 {id} 的售后页打开", "我想查看 {id} 的售后详情",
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
        "source": "dataset-expansion-plan-v1/batch11",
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


def build_batch11(seed: int = 2036) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    after_sales = _load("after_sales.json")
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # ---------- A7 browse_orders 24 ----------
    for offset in range(24):
        user = users[offset % len(users)]
        spec = add("A7_page_action", "browse_orders", user["id"], "easy")
        spec["gold_intents"] = ["order"]
        spec["notes"] = "用户要求打开订单列表"
        spec["generation_notes"] = (
            f"用户话术直接使用这个说法：{BROWSE_HINTS[offset]}；"
            "客服给订单列表页面动作，不要编造订单内容"
        )

    # ---------- A7 open_order_detail 24 ----------
    for offset in range(24):
        order = orders[(offset * 5 + 2) % len(orders)]
        difficulty = "easy" if offset < 8 else ("medium" if offset < 16 else "hard")
        spec = add("A7_page_action", "open_order_detail", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["turns"] = 1 if difficulty == "easy" else 2
        spec["expected_tools_by_turn"] = (
            [["get_order"]] if difficulty == "easy" else [["list_orders"], ["get_order"]]
        )
        spec["emotion"] = "calm" if difficulty == "easy" else ("anxious" if difficulty == "medium" else "angry")
        hint = OPEN_HINTS[offset % len(OPEN_HINTS)].format(id=order["id"])
        spec["notes"] = "用户要求打开订单详情页"
        spec["generation_notes"] = (
            f"用户话术使用这个说法：{hint}；"
            "客服确认订单号后给订单详情页面动作，不要编造订单内容"
        )

    # ---------- A7 view_after_sales 24 ----------
    for offset in range(24):
        order = as_orders[(offset * 5 + 1) % len(as_orders)]
        difficulty = "easy" if offset < 8 else ("medium" if offset < 16 else "hard")
        spec = add("A7_page_action", "view_after_sales", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["after_sales"]
        spec["turns"] = 1 if difficulty == "easy" else 2
        spec["expected_tools_by_turn"] = (
            [["get_order", "list_after_sales"]] if difficulty == "easy"
            else [["list_orders"], ["get_order", "list_after_sales"]]
        )
        spec["emotion"] = "calm" if difficulty == "easy" else ("anxious" if difficulty == "medium" else "angry")
        hint = VIEW_HINTS[offset % len(VIEW_HINTS)].format(id=order["id"])
        spec["notes"] = "用户要求打开售后详情页"
        spec["generation_notes"] = (
            f"用户话术使用这个说法：{hint}；"
            "客服确认订单后给售后详情页面动作，不要编造售后状态"
        )

    # ---------- A8 amount 订单定位 8 ----------
    amount_counts: dict[tuple[str, float], int] = {}
    for order in refundable:
        key = (order["user_id"], order["total_amount"])
        amount_counts[key] = amount_counts.get(key, 0) + 1
    unique_amount_orders = [
        order for order in refundable
        if amount_counts[(order["user_id"], order["total_amount"])] == 1
    ]
    for offset in range(8):
        order = unique_amount_orders[(offset * 3) % len(unique_amount_orders)]
        amount = str(int(order["total_amount"]))
        spec = add("A8_amount", "amount_order_lookup", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"].update({"order_id": order["id"], "amount": amount})
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["list_orders"]]
        spec["emotion"] = "anxious"
        spec["notes"] = f"用户按金额 {amount} 元找订单"
        spec["generation_notes"] = (
            f"用户话术必须说出金额 {amount} 元，客服通过订单列表定位并回答；"
            "不得编造其他订单"
        )

    return specs


def summarize_batch11(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
    }


if __name__ == "__main__":
    payload = build_batch11()
    print(json.dumps(summarize_batch11(payload), ensure_ascii=False, indent=2))
