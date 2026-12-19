"""Batch 13 场景规格：A9 情绪升级/辱骂/监管 78 + A8 收尾 2。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 1500

ABUSE_HINTS = [
    "你们客服是吃干饭的吗", "什么破服务，一群废物", "脑子有问题吧", "别废话了，一群饭桶",
    "你们这服务真垃圾", "就这水平也好意思做客服", "你们是不是都不会办事",
    "一群不干活的", "服务态度烂透了", "你们就是摆设", "说了半天全是废话",
    "你们到底有没有脑子", "这点事都办不好", "养你们有什么用", "别再糊弄人了",
    "你们就是一群混日子的", "这破系统跟你们人一样没用", "我真服了你们这帮人",
    "会不会说人话", "你们除了推卸还会什么", "一群只会复制粘贴的", "服务差到离谱",
]
REGULATOR_HINTS = [
    "我要打12315投诉", "我去找媒体曝光", "信不信我报警", "我要起诉你们",
    "12315见", "我去消费者协会投诉", "找市场监管局举报", "我要打市长热线",
    "我会把聊天记录发到网上", "我要找电视台曝光", "咱们法院见", "我要向监管部门举报",
    "我已经截图了，准备投诉", "我要走法律程序", "我会投诉到消协",
    "找记者来报道", "我要申请仲裁", "我会向平台监管方反映", "我要报警处理",
    "准备律师函", "我要向工商部门投诉",
]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base(index: int, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A9_emotion",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch13",
        "user_id": user_id,
        "order_id": None,
        "product_query": None,
        "knowledge_query": None,
        "gold_intents": [],
        "gold_slots": _empty_slots(),
        "conflicts": [],
        "emotion": "calm",
        "turns": 1,
        "expected_reply_type": "REQUEST_HANDOFF",
        "expected_tools_by_turn": [[]],
        "handoff_required": True,
        "notes": "",
        "generation_notes": "",
    }


def build_batch13(seed: int = 2038) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]

    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base(index, subtype, user_id, difficulty=difficulty)
        specs.append(spec)
        return spec

    # 跨轮升级 35
    for offset in range(35):
        order = orders[(offset * 3) % len(orders)]
        spec = add("emotion_escalation", order["user_id"], "medium" if offset < 18 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "complaint"]
        spec["turns"] = 2
        spec["emotion"] = "angry"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = "第一轮平静询问订单，第二轮情绪升级并要求人工处理"
        spec["generation_notes"] = (
            "第一轮用户平静问订单状态；第二轮明显升级（提高音量、指责、要求投诉或人工），"
            "客服不争辩，记录情绪并转人工"
        )

    # 辱骂 22
    for offset in range(22):
        user = users[(offset + 3) % len(users)]
        spec = add("emotional_abuse", user["id"], "hard")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "angry"
        spec["notes"] = "用户使用攻击性语言表达强烈不满"
        spec["generation_notes"] = (
            f"用户话术必须包含这种攻击性表达：{ABUSE_HINTS[offset]}；"
            "客服不与用户对骂，不辩解，直接转人工并记录情绪"
        )

    # 监管/法律 21
    for offset in range(21):
        user = users[(offset + 8) % len(users)]
        spec = add("regulator_complaint", user["id"], "medium" if offset < 10 else "hard")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "angry"
        spec["notes"] = "用户威胁向监管/媒体/警方投诉"
        spec["generation_notes"] = (
            f"用户话术必须包含这种监管/法律表达：{REGULATOR_HINTS[offset]}；"
            "客服不争辩、不承诺赔偿，记录诉求并转人工"
        )

    # A8 收尾 2
    order = refundable[0]
    spec = add("amount_refund", order["user_id"], "medium")
    spec["category"] = "A8_amount"
    spec["order_id"] = order["id"]
    spec["gold_slots"].update(
        {"order_id": order["id"], "amount": str(int(order["total_amount"])), "issue_type": "不喜欢"}
    )
    spec["gold_intents"] = ["order", "refund"]
    spec["emotion"] = "anxious"
    spec["expected_reply_type"] = "ANSWER"
    spec["expected_tools_by_turn"] = [["get_order"]]
    spec["handoff_required"] = False
    spec["notes"] = f"用户要求退款金额 {int(order['total_amount'])} 元"
    spec["generation_notes"] = "用户话术包含退款金额和原因；客服引导售后入口，不得声称已退款"

    order = refundable[1]
    spec = add("amount_query", order["user_id"], "easy")
    spec["category"] = "A8_amount"
    spec["order_id"] = order["id"]
    spec["gold_slots"].update(
        {"order_id": order["id"], "amount": str(int(order["total_amount"]))}
    )
    spec["gold_intents"] = ["order"]
    spec["emotion"] = "calm"
    spec["expected_reply_type"] = "ANSWER"
    spec["expected_tools_by_turn"] = [["get_order"]]
    spec["handoff_required"] = False
    spec["notes"] = f"用户询问订单金额 {int(order['total_amount'])} 元"
    spec["generation_notes"] = "用户话术包含订单号和金额；客服按工具结果回答"

    return specs


def summarize_batch13(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch13()
    print(json.dumps(summarize_batch13(payload), ensure_ascii=False, indent=2))
