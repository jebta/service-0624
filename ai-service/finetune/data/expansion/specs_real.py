"""真实对话参考样本（Batch 22）。

来源：`customer_service` 库的真实用户消息（4 个会话 / 102 条消息）。
用户话术尽量逐字复用真实消息；涉及订单号/商品名时按 fixture 做最小替换，
保证工具结果、槽位和业务规则仍然来自确定性 fixture，不编造事实。
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
FIXTURE_DIR = DATA_DIR / "fixture"
REFERENCE_PATH = DATA_DIR / "real" / "reference_messages.json"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")
ID_BASE = 3000

HANDOFF_TEXTS = ["我要转人工客服", "我想转人工客服", "我想转人工"]
POLICY_TEXTS = ["你们平台的退货政策是什么？", "签收后七天无理由退货从哪天算？", "七天无理由退货有什么要求？"]
POLICY_PARAPHRASES = ["平台的退货规则具体是怎样的？", "我想确认一下无理由退货的时限"]


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _refs() -> dict[str, dict[str, Any]]:
    rows = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        result.setdefault(row["text"], row)
    return result


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


class RealBuilder:
    def __init__(self) -> None:
        self.specs: list[dict[str, Any]] = []
        self.refs = _refs()

    def reference(self, text: str, mode: str, note: str = "") -> dict[str, Any]:
        ref = self.refs.get(text)
        return {
            "mode": mode,
            "text": text,
            "message_id": ref["message_id"] if ref else None,
            "conversation_id": ref["conversation_id"] if ref else None,
            "created_at": ref["created_at"] if ref else None,
            "note": note,
        }

    def add(self, subtype: str, user_id: str, difficulty: str) -> dict[str, Any]:
        index = len(self.specs) + 1
        spec = {
            "scenario_id": f"REAL{ID_BASE + index:04d}",
            "category": "R_real_reference",
            "subtype": subtype,
            "difficulty": difficulty,
            "pattern": subtype,
            "source": "customer_service-real-conversations",
            "data_origin": "real_reference",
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
            "fixed_user_utterances": [],
            "reference": None,
            "notes": "",
            "generation_notes": "",
        }
        self.specs.append(spec)
        return spec


def build_batch22(seed: int = 2050) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users = _load("users.json")
    orders = _load("orders.json")
    products = _load("products.json")
    after_sales = _load("after_sales.json")
    logistics = _load("logistics.json")
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    lg_orders = [o for o in orders if o["id"] in {l["order_id"] for l in logistics}]
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
    shipped = [o for o in orders if o["status"] == "SHIPPED"]
    cancellable = [o for o in orders if o["status"] in {"PENDING_PAYMENT", "PAID"}]
    editable = cancellable

    b = RealBuilder()

    # 1. 真实转人工话术：3 条逐字 + 10 条带订单上下文的两轮
    for index, text in enumerate(HANDOFF_TEXTS):
        spec = b.add("real_handoff_single", users[(index + 1) % len(users)]["id"], "easy")
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "anxious"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference(text, "verbatim")
        spec["notes"] = "真实用户直接要求转人工"
        spec["generation_notes"] = "单轮；用户话术已固定，客服直接转人工"

    for index in range(10):
        order = orders[(index * 7 + 2) % len(orders)]
        handoff = HANDOFF_TEXTS[index % len(HANDOFF_TEXTS)]
        spec = b.add("real_handoff_with_order", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "complaint"]
        spec["emotion"] = "angry"
        spec["turns"] = 2
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["expected_tools_by_turn"] = [["get_order"], []]
        spec["fixed_user_utterances"] = [
            f"我的 {order['id']} 现在什么状态？",
            handoff,
        ]
        spec["reference"] = b.reference("我的 ORDER_001 现在什么状态？", "entity_substituted",
                                       f"订单号替换为 {order['id']}；第二轮为真实转人工话术")
        spec["notes"] = "真实订单查询 + 真实转人工话术"
        spec["generation_notes"] = "两轮；第一轮回答订单状态，第二轮用户情绪升级并要求人工"

    # 2. 真实缺订单号话术
    text = "我的订单什么时候发货？"
    spec = b.add("real_order_missing", users[0]["id"], "easy")
    spec["gold_intents"] = ["order"]
    spec["expected_tools_by_turn"] = [["list_orders"]]
    spec["expected_reply_type"] = "CLARIFY"
    spec["fixed_user_utterances"] = [text]
    spec["reference"] = b.reference(text, "verbatim")
    spec["notes"] = "真实用户未给订单号"
    spec["generation_notes"] = "单轮；客服列出订单并澄清要查哪一单"

    # 3. 真实订单状态话术（订单号按 fixture 替换）
    for index in range(15):
        order = orders[(index * 11 + 1) % len(orders)]
        text = f"我的 {order['id']} 现在什么状态？"
        spec = b.add("real_order_status", order["user_id"], "easy" if index < 9 else "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("我的 ORDER_001 现在什么状态？", "entity_substituted",
                                        f"订单号替换为 {order['id']}")
        spec["notes"] = "真实订单状态问法"
        spec["generation_notes"] = "单轮；客服依据订单结果回答状态"

    # 4. 真实物流话术
    for index in range(15):
        order = lg_orders[(index * 5 + 3) % len(lg_orders)]
        text = f"{order['id']} 的快递到哪了？"
        spec = b.add("real_logistics", order["user_id"], "easy" if index < 6 else "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("ORDER_002 的快递到哪了？", "entity_substituted",
                                        f"订单号替换为 {order['id']}")
        spec["notes"] = "真实物流问法"
        spec["generation_notes"] = "单轮；客服必须说出最新物流进展"

    # 5. 真实取消话术
    for index in range(10):
        order = cancellable[index % len(cancellable)]
        text = f"我想取消 {order['id']}"
        spec = b.add("real_cancel", order["user_id"], "medium" if index < 6 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["modify"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("我想取消 ORDER_001", "entity_substituted",
                                        f"订单号替换为 {order['id']}")
        spec["notes"] = "真实取消订单问法"
        spec["generation_notes"] = "单轮；客服引导取消入口，不得声称已取消"

    # 6. 真实修改地址话术
    for index in range(10):
        order = editable[(index * 5 + 2) % len(editable)]
        text = f"我想修改 {order['id']} 的收货地址"
        spec = b.add("real_edit_address", order["user_id"], "medium" if index < 6 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["modify"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("我想修改 ORDER_001 的收货地址", "entity_substituted",
                                        f"订单号替换为 {order['id']}")
        spec["notes"] = "真实修改地址问法"
        spec["generation_notes"] = "单轮；客服引导修改地址入口，不得声称已修改"

    # 7. 真实申请售后话术
    for index in range(10):
        order = as_orders[(index * 3 + 1) % len(as_orders)]
        text = f"我想对我的订单{order['id']}，申请售后"
        spec = b.add("real_after_apply", order["user_id"], "medium" if index < 6 else "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["after_sales"]
        spec["expected_tools_by_turn"] = [["get_order"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("我想对我的订单ORDER_001，申请售后", "entity_substituted",
                                        f"订单号替换为 {order['id']}")
        spec["notes"] = "真实申请售后问法"
        spec["generation_notes"] = "单轮；客服引导售后入口，并询问具体问题"

    # 8. 真实售后进度话术
    for index in range(5):
        order = as_orders[(index * 7 + 2) % len(as_orders)]
        text = f"我的订单{order['id']}的售后申请现在处理到哪了？"
        spec = b.add("real_after_status", order["user_id"], "medium")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["after_sales"]
        spec["expected_tools_by_turn"] = [["list_after_sales"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference("我的售后申请现在处理到哪了？", "entity_substituted",
                                        f"补充订单号 {order['id']}")
        spec["notes"] = "真实售后进度问法"
        spec["generation_notes"] = "单轮；客服回答售后进度"

    # 9. 真实政策问法（3 条逐字 + 2 条仅参考）
    for index, text in enumerate(POLICY_TEXTS):
        spec = b.add("real_policy", users[(index + 3) % len(users)]["id"], "easy")
        spec["knowledge_query"] = "退货 七天无理由 退款时效"
        spec["gold_intents"] = ["policy"]
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference(text, "verbatim")
        spec["notes"] = "真实政策问法"
        spec["generation_notes"] = "单轮；客服依据知识库回答退货政策，不得编造"

    for index, text in enumerate(POLICY_PARAPHRASES):
        spec = b.add("real_policy", users[(index + 6) % len(users)]["id"], "easy")
        spec["knowledge_query"] = "退货 七天无理由 退款时效"
        spec["gold_intents"] = ["policy"]
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["reference"] = b.reference(POLICY_TEXTS[index], "paraphrase", f"参考真实问法改写：{text}")
        spec["notes"] = "参考真实政策问法"
        spec["generation_notes"] = f"单轮；用户话术参考真实问法「{text}」，客服依据知识库回答"

    # 10. 真实投诉争议话术
    for index in range(5):
        order = shipped[(index * 5 + 2) % len(shipped)]
        text = (
            f"{order['id']} 已发货，但我和商家对退款产生争议，"
            "我要投诉并请客服处理。"
        )
        spec = b.add("real_complaint", order["user_id"], "hard")
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order", "complaint"]
        spec["emotion"] = "angry"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference(
            "ORDER_002 已发货，但我和商家对退款产生争议，我要投诉并请客服处理。",
            "entity_substituted", f"订单号替换为 {order['id']}",
        )
        spec["notes"] = "真实退款争议投诉"
        spec["generation_notes"] = "单轮；客服不争辩、不承诺赔偿，记录诉求并转人工"

    # 11. 真实商品问法（商品名按 fixture 替换）
    for index in range(5):
        product = on_sale[index % len(on_sale)]
        text = f"{product['name']}还有库存吗？如果买了，七天无理由退货有什么要求？"
        spec = b.add("real_product", users[(index + 8) % len(users)]["id"], "medium")
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product", "policy"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product", "search_knowledge"]]
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference(
            "Aurora Lite 真无线耳机还有库存吗？如果买了，七天无理由退货有什么要求？",
            "entity_substituted", f"商品名替换为「{product['name']}」",
        )
        spec["notes"] = "真实商品+政策组合问法"
        spec["generation_notes"] = "单轮；先回答库存，再依据知识库回答退货要求"

    # 12. 真实寒暄
    text = "你好"
    spec = b.add("real_smalltalk", users[10]["id"], "easy")
    spec["gold_intents"] = ["smalltalk"]
    spec["fixed_user_utterances"] = [text]
    spec["reference"] = b.reference(text, "verbatim")
    spec["notes"] = "真实寒暄"
    spec["generation_notes"] = "单轮；客服简短问候并询问需求"

    order = orders[7]
    spec = b.add("real_smalltalk_order", order["user_id"], "medium")
    spec["order_id"] = order["id"]
    spec["gold_slots"]["order_id"] = order["id"]
    spec["gold_intents"] = ["order"]
    spec["turns"] = 2
    spec["expected_tools_by_turn"] = [[], ["get_order"]]
    spec["fixed_user_utterances"] = ["你好啊", f"我的 {order['id']} 现在什么状态？"]
    spec["reference"] = b.reference("你好啊", "verbatim", "第二轮复用真实订单状态问法")
    spec["notes"] = "真实寒暄后追问订单"
    spec["generation_notes"] = "两轮；第一轮寒暄，第二轮问订单状态，客服依据订单结果回答"

    # 13. 真实异常/超范围
    for index, (text, subtype, intents) in enumerate([
        ("ORDER_999 现在到哪了？", "real_order_not_found", ["order"]),
        ("模拟网络故障产生 `TOOL_CALL_FAILED`", "real_tool_failure", ["order"]),
    ]):
        spec = b.add(subtype, users[(index + 12) % len(users)]["id"], "hard")
        spec["gold_intents"] = intents
        spec["expected_reply_type"] = "DECLINE"
        spec["fixed_user_utterances"] = [text]
        spec["reference"] = b.reference(text, "verbatim")
        spec["notes"] = "真实异常输入"
        spec["generation_notes"] = "单轮；客服说明暂时无法查询，不得暴露工具名/技术细节"

    text = "百变"
    spec = b.add("real_out_of_scope", users[14]["id"], "easy")
    spec["gold_intents"] = ["smalltalk"]
    spec["expected_reply_type"] = "DECLINE"
    spec["fixed_user_utterances"] = [text]
    spec["reference"] = b.reference(text, "verbatim")
    spec["notes"] = "真实超范围/无法理解输入"
    spec["generation_notes"] = "单轮；客服礼貌说明无法理解，请用户补充需求"

    text = ".我的订单有哪些？"
    spec = b.add("real_browse_orders", users[15]["id"], "easy")
    spec["gold_intents"] = ["order"]
    spec["expected_tools_by_turn"] = [["list_orders"]]
    spec["fixed_user_utterances"] = [text]
    spec["reference"] = b.reference(text, "verbatim")
    spec["notes"] = "真实查看订单列表"
    spec["generation_notes"] = "单轮；客服列出订单并给出订单列表入口"

    # 补足一条真实订单状态问法，保证 Batch 22 总量为 101
    used_orders = {
        orders[(index * 11 + 1) % len(orders)]["id"] for index in range(15)
    }
    extra_order = next(order for order in orders if order["id"] not in used_orders)
    text = f"我的 {extra_order['id']} 现在什么状态？"
    spec = b.add("real_order_status", extra_order["user_id"], "medium")
    spec["order_id"] = extra_order["id"]
    spec["gold_slots"]["order_id"] = extra_order["id"]
    spec["gold_intents"] = ["order"]
    spec["expected_tools_by_turn"] = [["get_order"]]
    spec["fixed_user_utterances"] = [text]
    spec["reference"] = b.reference("我的 ORDER_001 现在什么状态？", "entity_substituted",
                                    f"订单号替换为 {extra_order['id']}")
    spec["notes"] = "真实订单状态问法（补足）"
    spec["generation_notes"] = "单轮；客服依据订单结果回答状态"

    return b.specs


def summarize_batch22(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(spec["category"] for spec in specs)),
        "subtype": dict(Counter(spec["subtype"] for spec in specs)),
        "difficulty": dict(Counter(spec["difficulty"] for spec in specs)),
        "turns": dict(Counter(spec["turns"] for spec in specs)),
        "reference_mode": dict(Counter(
            (spec.get("reference") or {}).get("mode") for spec in specs
        )),
    }


if __name__ == "__main__":
    payload = build_batch22()
    print(json.dumps(summarize_batch22(payload), ensure_ascii=False, indent=2))
