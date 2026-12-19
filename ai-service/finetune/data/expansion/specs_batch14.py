"""Batch 14 场景规格：A9 收尾 12 + A10 商品边界 68。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1600

REGULATOR_EASY = [
    "我要投诉到12315", "我找消协投诉", "我要向监管部门反映", "我会打市长热线投诉",
    "我要找媒体曝光", "我准备走法律程序", "我要举报你们", "我会向工商部门投诉",
    "我要申请仲裁", "我找记者报道", "我要发到网上让大家评理", "我要报警处理",
]
OFFSALE_HINTS = [
    "折叠书桌还有卖吗", "折叠书桌怎么下架了", "我想买折叠书桌", "折叠书桌还能下单吗",
    "折叠书桌没货了吗", "你们折叠书桌不卖了", "折叠书桌链接失效了", "折叠书桌为什么买不了",
    "折叠书桌库存还有吗", "折叠书桌什么时候补货", "折叠书桌下架了", "折叠书桌页面打不开",
    "折叠书桌还能买到吗", "折叠书桌怎么显示下架", "折叠书桌停售了吗", "折叠书桌没库存了",
    "折叠书桌还生产吗", "折叠书桌买不了了", "折叠书桌还有别的颜色吗", "折叠书桌怎么不能买了",
    "折叠书桌是断货了吗", "折叠书桌下架原因是什么", "折叠书桌还会上架吗",
]
STOCKOUT_HINTS = [
    "香薰蜡烛还有货吗", "香薰蜡烛怎么买不了", "香薰蜡烛库存还有吗", "香薰蜡烛显示无货",
    "香薰蜡烛什么时候补货", "香薰蜡烛还能下单吗", "香薰蜡烛没货了", "香薰蜡烛库存为0",
    "香薰蜡烛还卖吗", "香薰蜡烛怎么显示售罄", "香薰蜡烛补货时间", "香薰蜡烛买不到了",
    "香薰蜡烛还有别的味道吗", "香薰蜡烛为什么缺货", "香薰蜡烛能预定吗", "香薰蜡烛什么时候有货",
    "香薰蜡烛库存不足", "香薰蜡烛下单失败", "香薰蜡烛现在能买吗", "香薰蜡烛还有库存吗",
    "香薰蜡烛怎么没货了", "香薰蜡烛售罄了", "香薰蜡烛还会补货吗", "香薰蜡烛买不了",
    "香薰蜡烛缺货原因",
]
NO_RESULT_QUERIES = [
    "量子计算机", "飞行滑板", "火星烹饪舱", "动物语言转换器", "太空舱", "全息投影仪",
    "情绪检测手环", "衣物收纳舱", "无人配送车", "神经信号头环", "自热火锅机", "冷凝取水器",
    "智能镜子", "翻译眼镜", "睡眠舱", "多轴抓取臂", "虚拟伙伴蛋", "火星移民机票",
    "时空穿梭机", "读心术头盔",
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
        "source": "dataset-expansion-plan-v1/batch14",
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


def build_batch14(seed: int = 2039) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    products = _load("products.json")
    offsale = [p for p in products if p["status"] == "OFF_SALE"][0]
    stockout = [p for p in products if p["status"] == "ON_SALE" and p["stock"] == 0][0]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(category: str, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, category, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # A9 收尾 12：单轮监管投诉
    for offset in range(12):
        user = users[(offset + 2) % len(users)]
        spec = add("A9_emotion", "regulator_complaint", user["id"], "easy")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["notes"] = "用户明确表示要向监管/媒体/警方投诉"
        spec["generation_notes"] = (
            f"用户话术必须包含：{REGULATOR_EASY[offset]}；"
            "客服不争辩、不承诺赔偿，记录诉求并转人工"
        )

    # A10 下架 23（13 medium / 10 hard）
    for offset in range(23):
        user = users[(offset + 5) % len(users)]
        difficulty = "medium" if offset < 13 else "hard"
        spec = add("A10_product_boundary", "product_offsale", user["id"], difficulty)
        spec["product_query"] = offsale["name"]
        spec["gold_intents"] = ["product"]
        spec["emotion"] = "calm" if difficulty == "medium" else "angry"
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "商品已下架，用户询问是否还能购买"
        spec["generation_notes"] = (
            f"用户话术使用这个说法：{OFFSALE_HINTS[offset]}；"
            "客服如实说明已下架/无库存，不推荐替代品，不承诺补货时间"
        )

    # A10 售罄 25
    for offset in range(25):
        user = users[(offset + 9) % len(users)]
        spec = add("A10_product_boundary", "product_stockout", user["id"], "medium")
        spec["product_query"] = stockout["name"]
        spec["gold_intents"] = ["product"]
        spec["emotion"] = rng.choice(["calm", "anxious"])
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "商品在售但库存为 0，用户询问是否有货"
        spec["generation_notes"] = (
            f"用户话术使用这个说法：{STOCKOUT_HINTS[offset]}；"
            "客服如实说明售罄/无货，不编造补货时间，不推荐替代品"
        )

    # A10 搜索无结果 20
    for offset in range(20):
        user = users[(offset + 12) % len(users)]
        spec = add("A10_product_boundary", "product_no_result", user["id"], "easy")
        spec["product_query"] = NO_RESULT_QUERIES[offset]
        spec["gold_intents"] = ["product"]
        spec["emotion"] = "calm"
        spec["expected_reply_type"] = "DECLINE"
        spec["expected_tools_by_turn"] = [["search_products"]]
        spec["notes"] = "用户搜索不存在的商品"
        spec["generation_notes"] = (
            f"用户话术必须包含商品关键词：{NO_RESULT_QUERIES[offset]}；"
            "客服说明没有找到相关商品，请用户换关键词，不得编造商品"
        )

    return specs


def summarize_batch14(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch14()
    print(json.dumps(summarize_batch14(payload), ensure_ascii=False, indent=2))
