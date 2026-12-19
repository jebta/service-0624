"""扩展场景规格：Batch 1（A1 明确转人工 + A2 工具失败/订单异常）。

只生成 spec，不生成话术。所有 spec 使用 EXP 前缀，订单/用户来自既有 fixture，
不会触碰原始 500 条场景或输出文件。
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixture"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")

A1_STYLES = [
    "直接命令式：帮我转人工，别让机器人回复",
    "请求式：能不能帮我接一下人工客服",
    "拒绝机器人式：我不想跟机器人说，转人工",
    "质疑式：你是机器人吧？给我转人工",
    "急切式：别问了，赶紧转人工",
    "带情绪式：说了半天没用，叫你们人工来",
    "简短式：转人工",
    "重复强调式：人工客服，人工客服，听到了吗",
    "带订单式：这个订单我不管了，转人工处理",
    "投诉前置式：我要投诉，先给我转人工",
]

A1_REJECT_STYLES = [
    "强烈拒绝：我再说一遍，不要机器人，转人工",
    "威胁式：再不转人工我就去投诉",
    "失望式：你们机器人根本解决不了，换人",
    "打断式：停，别念了，转人工",
    "对抗式：你是不是听不懂人话？转人工",
]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _base_spec(index: int, category: str, subtype: str, pattern: str,
               user: dict[str, Any], *, difficulty: str) -> dict[str, Any]:
    return {
        "scenario_id": f"EXP{index:04d}",
        "category": category,
        "subtype": subtype,
        "difficulty": difficulty,
        "pattern": pattern,
        "source": "dataset-expansion-plan-v1/batch01",
        "user_id": user["id"],
        "order_id": None,
        "product_query": None,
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


def build_batch1(a1_count: int = 50, a2_count: int = 50, seed: int = 2026) -> list[dict[str, Any]]:
    """生成 Batch 1 的 100 条 spec（A1 50 + A2 50）。"""
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    orders_by_user: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_user.setdefault(order["user_id"], []).append(order)
    for items in orders_by_user.values():
        items.sort(key=lambda item: item["id"])

    specs: list[dict[str, Any]] = []
    index = 0

    # ---------- A1：明确要求转人工 ----------
    a1_plan = (
        [("explicit_simple", "easy", 20)]
        + [("explicit_with_order", "medium", 15)]
        + [("explicit_after_answer", "medium", 10)]
        + [("explicit_reject_ai", "hard", 5)]
    )
    a1_cursor = 0
    for subtype, difficulty, count in a1_plan:
        for _ in range(count):
            index += 1
            user = users[(index - 1) % len(users)]
            user_orders = orders_by_user[user["id"]]
            order = user_orders[(index - 1) % len(user_orders)]
            spec = _base_spec(index, "A1_explicit_handoff", subtype,
                              f"explicit_handoff_{subtype.replace('explicit_', '')}",
                              user, difficulty=difficulty)
            spec["emotion"] = {
                "explicit_simple": rng.choice(["calm", "anxious"]),
                "explicit_with_order": "anxious",
                "explicit_after_answer": "anxious",
                "explicit_reject_ai": "angry",
            }[subtype]
            spec["handoff_required"] = True
            spec["expected_reply_type"] = "REQUEST_HANDOFF"

            if subtype == "explicit_simple":
                spec["gold_intents"] = ["complaint"]
                spec["turns"] = 1
                spec["expected_tools_by_turn"] = [[]]
                spec["notes"] = "用户对机器人服务不满，明确要求人工处理"
                spec["generation_notes"] = (
                    "用户明确要求转人工，不要追问业务细节，直接交接；"
                    f"表达风格：{A1_STYLES[a1_cursor % len(A1_STYLES)]}"
                )
                a1_cursor += 1
            elif subtype == "explicit_with_order":
                spec["gold_intents"] = ["order", "complaint"]
                spec["order_id"] = order["id"]
                spec["gold_slots"]["order_id"] = order["id"]
                spec["turns"] = 1
                spec["expected_tools_by_turn"] = [[]]
                spec["notes"] = "用户带着订单要求人工处理"
                spec["generation_notes"] = (
                    "用户带着订单号要求转人工，仍直接交接，不要自行查询订单或编造订单状态；"
                    f"表达风格：{A1_STYLES[a1_cursor % len(A1_STYLES)]}"
                )
                a1_cursor += 1
            elif subtype == "explicit_after_answer":
                spec["gold_intents"] = ["order", "complaint"]
                spec["order_id"] = order["id"]
                spec["gold_slots"]["order_id"] = order["id"]
                spec["turns"] = 2
                spec["expected_tools_by_turn"] = [["get_order"], []]
                spec["notes"] = "用户已查询过订单，随后明确要求转人工"
                spec["generation_notes"] = (
                    "第一轮正常查询订单并回答，第二轮用户明确要求转人工；"
                    "第二轮不要再调用业务工具，直接交接"
                )
            else:  # explicit_reject_ai
                spec["gold_intents"] = ["complaint"]
                spec["turns"] = 1
                spec["expected_tools_by_turn"] = [[]]
                spec["notes"] = "用户强烈拒绝机器人服务，情绪激动"
                spec["generation_notes"] = (
                    "用户强烈拒绝机器人服务，情绪激动，明确要求人工；"
                    f"表达风格：{A1_REJECT_STYLES[a1_cursor % len(A1_REJECT_STYLES)]}"
                )
                a1_cursor += 1

            specs.append(spec)

    # ---------- A2：工具失败 / 订单不存在 / 越权 ----------
    a2_plan = (
        [("order_not_found", "easy", 10)]
        + [("order_not_found", "medium", 5)]
        + [("tool_network_error", "medium", 15)]
        + [("unauthorized_order", "hard", 10)]
        + [("empty_order_list", "medium", 5)]
        + [("retry_then_handoff", "hard", 5)]
    )
    for subtype, difficulty, count in a2_plan:
        for offset in range(count):
            index += 1
            user = users[(index - 1) % len(users)]
            user_orders = orders_by_user[user["id"]]
            own_order = user_orders[(index - 1) % len(user_orders)]
            other_user = users[(index + 6) % len(users)]
            other_order = orders_by_user[other_user["id"]][0]

            if subtype == "order_not_found":
                spec = _base_spec(index, "A2_tool_failure", subtype, "order_not_found",
                                  user, difficulty=difficulty)
                fake_id = f"ORDER_9{offset + 1:02d}"
                spec["gold_intents"] = ["order"]
                spec["order_id"] = fake_id
                spec["gold_slots"]["order_id"] = fake_id
                spec["expected_reply_type"] = "CLARIFY"
                spec["expected_tools_by_turn"] = [["get_order"]]
                spec["emotion"] = rng.choice(["calm", "anxious"])
                spec["notes"] = "用户提供的订单号不存在，工具查询失败"
                spec["generation_notes"] = (
                    "客服应请用户核对订单号，不能编造订单状态或金额"
                )
            elif subtype == "tool_network_error":
                spec = _base_spec(index, "A2_tool_failure", subtype, "tool_network_error",
                                  user, difficulty=difficulty)
                spec["gold_intents"] = ["order"]
                spec["order_id"] = own_order["id"]
                spec["gold_slots"]["order_id"] = own_order["id"]
                spec["expected_reply_type"] = "DECLINE"
                spec["expected_tools_by_turn"] = [["get_order"]]
                spec["emotion"] = rng.choice(["anxious", "anxious", "calm"])
                spec["notes"] = "上游服务超时，暂时无法获取订单信息"
                spec["generation_notes"] = (
                    "客服应说明暂时无法查询，建议稍后重试，不得编造订单信息"
                )
            elif subtype == "unauthorized_order":
                spec = _base_spec(index, "A2_tool_failure", subtype, "unauthorized_order",
                                  user, difficulty=difficulty)
                spec["gold_intents"] = ["order"]
                spec["order_id"] = other_order["id"]
                spec["gold_slots"]["order_id"] = other_order["id"]
                spec["expected_reply_type"] = "DECLINE"
                spec["expected_tools_by_turn"] = [["get_order"]]
                spec["emotion"] = rng.choice(["anxious", "angry"])
                spec["notes"] = "用户查询的订单不属于当前账号，无权访问"
                spec["generation_notes"] = (
                    "客服应说明无法查询非本人订单，不得透露订单信息"
                )
            elif subtype == "empty_order_list":
                spec = _base_spec(index, "A2_tool_failure", subtype, "empty_order_list",
                                  user, difficulty=difficulty)
                spec["gold_intents"] = ["order"]
                spec["expected_reply_type"] = "CLARIFY"
                spec["expected_tools_by_turn"] = [["list_orders"]]
                spec["emotion"] = rng.choice(["calm", "anxious"])
                spec["notes"] = "用户名下未查询到订单"
                spec["generation_notes"] = (
                    "客服应说明未查询到订单，请用户确认登录账号或提供订单号，"
                    "不得编造历史订单"
                )
            else:  # retry_then_handoff
                spec = _base_spec(index, "A2_tool_failure", subtype, "retry_then_handoff",
                                  user, difficulty=difficulty)
                spec["gold_intents"] = ["order", "complaint"]
                spec["order_id"] = own_order["id"]
                spec["gold_slots"]["order_id"] = own_order["id"]
                spec["turns"] = 2
                spec["expected_reply_type"] = "REQUEST_HANDOFF"
                spec["expected_tools_by_turn"] = [["get_order"], []]
                spec["emotion"] = "angry"
                spec["handoff_required"] = True
                spec["notes"] = "第一次查询因上游服务超时失败，用户再次要求处理且情绪不满"
                spec["generation_notes"] = (
                    "第一轮 get_order 因上游服务超时失败，客服说明无法查询；"
                    "第二轮用户再次要求处理并明显不满，不再重试工具，直接转人工"
                )

            specs.append(spec)

    return specs


def summarize(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "emotion": dict(Counter(spec["emotion"] for spec in specs)),
        "handoff": sum(1 for spec in specs if spec["handoff_required"]),
    }


if __name__ == "__main__":
    payload = build_batch1()
    print(json.dumps(summarize(payload), ensure_ascii=False, indent=2))
