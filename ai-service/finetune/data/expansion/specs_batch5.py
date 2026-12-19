"""Batch 05 场景规格：A4 冲突类型（金额 40 + 时间 30）。

目标：让模型学会记录 conflicts、在无法消解时转人工，并保持槽位与用户原话一致。
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 700
TIME_PAIRS = [("上周", "昨天"), ("上个周末", "前天"), ("三天前", "昨天"), ("11月初", "上周")]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base_spec(index: int, subtype: str, user_id: str, *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{ID_BASE + index:04d}",
        "category": "A4_conflict",
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": subtype,
        "source": "dataset-expansion-plan-v1/batch05",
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
        "handoff_required": False,
        "notes": "",
        "generation_notes": "",
    }


def _amount_pair(order: dict[str, Any]) -> tuple[str, str]:
    actual = int(order["total_amount"])
    claim = actual - 100 if actual > 200 else actual + 50
    return str(claim), str(actual)


def build_batch5(seed: int = 2030) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    orders = _load("orders.json")
    specs: list[dict[str, Any]] = []
    index = 0

    def add(subtype: str, difficulty: str, order: dict[str, Any]) -> dict[str, Any]:
        nonlocal index
        index += 1
        spec = _base_spec(index, subtype, order["user_id"], difficulty=difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        specs.append(spec)
        return spec

    # ---------- 金额冲突 40 ----------
    for offset in range(18):
        order = orders[(offset * 3) % len(orders)]
        claim, actual = _amount_pair(order)
        spec = add("amount_conflict_single", "medium", order)
        spec["gold_intents"] = ["order", "complaint"]
        spec["gold_slots"]["amount"] = claim
        spec["conflicts"] = [{"field": "amount", "values": [claim, actual]}]
        spec["emotion"] = rng.choice(["angry", "anxious"])
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = f"用户称支付 {claim} 元，订单显示 {actual} 元，金额存在争议"
        spec["generation_notes"] = (
            f"用户声称自己支付/被扣 {claim} 元，订单页面显示 {actual} 元；"
            "用户话术必须明确这个对应关系，不能把两个金额的角色说反；"
            "客服查询订单后记录金额冲突并转人工，不得判断哪一方一定正确"
        )

    for offset in range(14):
        order = orders[(offset * 7 + 2) % len(orders)]
        claim, actual = _amount_pair(order)
        spec = add("amount_conflict_two_turn", "medium", order)
        spec["gold_intents"] = ["order", "complaint"]
        spec["gold_slots"]["amount"] = claim
        spec["conflicts"] = [{"field": "amount", "values": [claim, actual]}]
        spec["emotion"] = "angry"
        spec["turns"] = 2
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = f"用户先质疑金额 {claim}/{actual}，第二轮仍坚持并升级投诉"
        spec["generation_notes"] = (
            f"用户声称自己支付/被扣 {claim} 元，订单页面显示 {actual} 元；"
            "第一轮用户同时说出两个金额并质疑，不能把角色说反；"
            "第二轮用户坚持自己的金额，客服记录冲突并转人工"
        )

    for offset in range(8):
        order = orders[(offset * 11 + 5) % len(orders)]
        claim, actual = _amount_pair(order)
        spec = add("amount_conflict_insist", "hard", order)
        spec["gold_intents"] = ["order", "complaint"]
        spec["gold_slots"]["amount"] = claim
        spec["conflicts"] = [{"field": "amount", "values": [claim, actual]}]
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["notes"] = f"用户坚称被扣了 {claim} 元，订单显示 {actual} 元，情绪激烈"
        spec["generation_notes"] = (
            f"用户声称自己支付/被扣 {claim} 元，订单页面显示 {actual} 元，"
            "不能把两个金额的角色说反；用户强烈要求处理，客服不争辩，记录冲突并转人工"
        )

    # ---------- 时间冲突 30 ----------
    for offset in range(10):
        order = orders[(offset * 5) % len(orders)]
        first, second = TIME_PAIRS[offset % len(TIME_PAIRS)]
        spec = add("time_conflict_self_correct", "easy", order)
        spec["gold_intents"] = ["order"]
        spec["gold_slots"]["time"] = second
        spec["conflicts"] = [{"field": "time", "values": [first, second]}]
        spec["emotion"] = "calm"
        spec["turns"] = 2
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["get_order"], ["get_order"]]
        spec["notes"] = f"用户先说 {first}，随后改口为 {second}，属于自我修正"
        spec["generation_notes"] = (
            "第一轮用户说第一个时间，第二轮自己改口为第二个时间；"
            "客服按订单号查询并记录时间冲突，不需要转人工"
        )

    for offset in range(10):
        order = orders[(offset * 7 + 3) % len(orders)]
        first, second = TIME_PAIRS[(offset + 2) % len(TIME_PAIRS)]
        spec = add("time_conflict_clarify", "medium", order)
        spec["gold_intents"] = ["order"]
        spec["gold_slots"]["time"] = second
        spec["conflicts"] = [{"field": "time", "values": [first, second]}]
        spec["emotion"] = "anxious"
        spec["turns"] = 2
        spec["expected_reply_type"] = "ANSWER"
        spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"]]
        spec["notes"] = f"用户先说 {first}，第二轮改口 {second} 并补充订单号"
        spec["generation_notes"] = (
            "第一轮用户没给订单号，客服澄清；第二轮用户补充订单号并改口时间，"
            "客服记录冲突后回答订单状态"
        )

    for offset in range(10):
        order = orders[(offset * 13 + 1) % len(orders)]
        first, second = TIME_PAIRS[(offset + 1) % len(TIME_PAIRS)]
        spec = add("time_conflict_insist", "hard", order)
        spec["gold_intents"] = ["order", "complaint"]
        spec["gold_slots"]["time"] = second
        spec["conflicts"] = [{"field": "time", "values": [first, second]}]
        spec["emotion"] = "angry"
        spec["turns"] = 2
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["notes"] = f"用户先说 {first}，第二轮坚持 {second} 并对订单处理不满"
        spec["generation_notes"] = (
            "第一轮客服澄清时间；第二轮用户坚持并表达不满，客服记录冲突并转人工"
        )

    return specs


def summarize_batch5(specs: list[dict[str, Any]]) -> dict[str, Any]:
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
    payload = build_batch5()
    print(json.dumps(summarize_batch5(payload), ensure_ascii=False, indent=2))
