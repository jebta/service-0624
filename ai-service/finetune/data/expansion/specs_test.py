"""独立测试集规格：300 条，覆盖全部能力域，难度 90/130/80。

测试集不复用训练/验证样本，只在场景类型上对齐；ID 统一为 TESTxxxx。
"""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
FIXTURE_DIR = DATA_DIR / "fixture"
EXPANSION_DIR = DATA_DIR / "out" / "expansion"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")

ADDRESSES = [
    "北京市朝阳区建国路88号",
    "上海市浦东新区世纪大道100号",
    "广州市天河区体育西路12号",
    "深圳市南山区科技园南路6号",
    "杭州市西湖区文三路18号",
]
POLICY_QUERIES = [
    "退款时效", "退货条件", "换货政策", "发票开具", "优惠券使用",
    "运费规则", "配送范围", "售后流程", "七天无理由", "取消订单规则",
]
HANDOFF_STYLES = [
    "直接要求转人工", "说机器人解决不了，要求换人", "带情绪要求人工处理",
    "以投诉为由要求转人工", "重复强调要人工客服", "要求主管来处理",
    "质疑客服身份并要求转人工", "说不信任系统要人工", "威胁要给差评并转人工",
    "要求人工解释规则", "说之前已经说过很多遍", "表示要报警/找监管",
]
VARIATION_HINTS = [
    "换一种完全不同的开场和句式，避免与训练集常见模板重合",
    "用更口语、更短的说法，禁止复用训练集里的整句",
    "加入具体生活细节，但不得新增订单/金额事实",
    "换一种情绪和语序，句子结构要与常见问法明显不同",
]


def _load_fixture(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _load_specs(batch: str) -> list[dict[str, Any]]:
    return json.loads((EXPANSION_DIR / batch / "specs.json").read_text(encoding="utf-8"))


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


class TestBuilder:
    def __init__(self) -> None:
        self.specs: list[dict[str, Any]] = []
        self.rng = random.Random(3000)

    def add(self, category: str, subtype: str, user_id: str, difficulty: str,
            *, planner_batch: int = 0) -> dict[str, Any]:
        index = len(self.specs) + 1
        spec = {
            "scenario_id": f"TEST{index:04d}",
            "category": category,
            "subtype": subtype,
            "difficulty": difficulty,
            "pattern": subtype,
            "source": "dataset-expansion-plan-v1/test",
            "planner_batch": planner_batch,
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
        self.specs.append(spec)
        return spec

    def clone(self, source: dict[str, Any], category: str, difficulty: str,
              planner_batch: int, index: int) -> dict[str, Any]:
        spec = copy.deepcopy(source)
        spec["scenario_id"] = f"TEST{len(self.specs) + 1:04d}"
        spec["category"] = category
        spec["difficulty"] = difficulty
        spec["source"] = "dataset-expansion-plan-v1/test"
        spec["planner_batch"] = planner_batch
        spec["generation_notes"] = (
            f"{spec.get('generation_notes', '')}。测试集独立样本："
            f"{VARIATION_HINTS[index % len(VARIATION_HINTS)]}"
        )
        self.specs.append(spec)
        return spec


def _difficulty_sequence(easy: int, medium: int, hard: int) -> list[str]:
    return ["easy"] * easy + ["medium"] * medium + ["hard"] * hard


def _mix(pool: list[dict[str, Any]], key: str, count: int) -> list[dict[str, Any]]:
    """按 subtype 轮转取样，避免测试集被单一子类型占满。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    for spec in pool:
        groups.setdefault(spec[key], []).append(spec)
    ordered = sorted(groups)
    picked: list[dict[str, Any]] = []
    cursor = 0
    while len(picked) < count:
        advanced = False
        for name in ordered:
            if cursor < len(groups[name]) and len(picked) < count:
                picked.append(groups[name][cursor])
                advanced = True
        if not advanced:
            break
        cursor += 1
    return picked


def build_all() -> list[dict[str, Any]]:
    b = TestBuilder()
    users = _load_fixture("users.json")
    orders = _load_fixture("orders.json")
    products = _load_fixture("products.json")
    after_sales = _load_fixture("after_sales.json")
    logistics = _load_fixture("logistics.json")
    on_sale = [p for p in products if p["status"] == "ON_SALE" and p["stock"] > 0]
    lg_orders = [o for o in orders if o["id"] in {l["order_id"] for l in logistics}]
    as_orders = [o for o in orders if o["id"] in {a["order_id"] for a in after_sales}]
    refundable = [o for o in orders if o["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    cancellable = [o for o in orders if o["status"] in {"PENDING_PAYMENT", "PAID"}]

    # 1. 订单状态 30
    for i, difficulty in enumerate(_difficulty_sequence(13, 12, 5)):
        order = orders[(i * 7 + 1) % len(orders)]
        spec = b.add("T01_order", "order_status", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        if difficulty == "hard":
            spec["turns"] = 2
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"]]
            spec["notes"] = "用户未给订单号，需要先澄清"
            spec["generation_notes"] = (
                "两轮；第一轮用户只说想查订单但不给订单号，客服先澄清；"
                f"第二轮用户补充订单号 {order['id']}，客服回答订单状态"
            )
        else:
            spec["expected_tools_by_turn"] = [["get_order"]]
            spec["notes"] = "用户用订单号查询订单状态"
            spec["generation_notes"] = (
                f"单轮；用户用自己的话问订单 {order['id']} 的状态，客服依据订单结果回答"
            )

    # 2. 物流 30
    for i, difficulty in enumerate(_difficulty_sequence(10, 18, 2)):
        order = lg_orders[(i * 11 + 3) % len(lg_orders)]
        spec = b.add("T02_logistics", "logistics_status", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["order"]
        if difficulty == "hard":
            spec["turns"] = 2
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order", "get_logistics"]]
            spec["notes"] = "用户未给订单号，需要先澄清"
            spec["generation_notes"] = (
                "两轮；第一轮用户只说查快递但不给订单号，客服澄清；"
                f"第二轮补充订单号 {order['id']}，客服说出最新物流进展"
            )
        else:
            spec["expected_tools_by_turn"] = [["get_order", "get_logistics"]]
            spec["notes"] = "用户查询物流进度"
            spec["generation_notes"] = (
                f"单轮；用户问订单 {order['id']} 的物流，客服必须说出最新物流进展"
            )

    # 3. 商品 25
    for i, difficulty in enumerate(_difficulty_sequence(12, 10, 3)):
        product = on_sale[(i * 5 + 2) % len(on_sale)]
        spec = b.add("T03_product", "product_query", users[(i + 3) % len(users)]["id"], difficulty)
        spec["product_query"] = product["name"]
        spec["gold_intents"] = ["product"]
        spec["expected_tools_by_turn"] = [["search_products", "get_product"]]
        spec["notes"] = "用户咨询商品价格/库存/参数"
        spec["generation_notes"] = (
            f"单轮；用户用不同说法咨询商品「{product['name']}」，"
            "客服依据商品结果回答价格、库存或参数"
        )

    # 4. 平台规则 25
    for i, difficulty in enumerate(_difficulty_sequence(11, 11, 3)):
        query = POLICY_QUERIES[i % len(POLICY_QUERIES)]
        spec = b.add("T04_policy", "policy_query", users[(i + 5) % len(users)]["id"], difficulty)
        spec["knowledge_query"] = query
        spec["gold_intents"] = ["policy"]
        spec["expected_tools_by_turn"] = [["search_knowledge"]]
        spec["notes"] = "用户咨询平台规则"
        spec["generation_notes"] = (
            f"单轮；用户问「{query}」相关问题，客服依据知识库回答，不得编造规则；"
            "回答中不要出现订单状态词（已发货/已签收/运输中/已完成），只描述规则条件"
        )

    # 5. 售后进度 20
    for i, difficulty in enumerate(_difficulty_sequence(8, 9, 3)):
        order = as_orders[(i * 3 + 1) % len(as_orders)]
        spec = b.add("T05_after_sales", "after_sales_status", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["after_sales"]
        if difficulty == "hard":
            spec["turns"] = 2
            spec["expected_tools_by_turn"] = [["list_orders"], ["list_after_sales"]]
            spec["notes"] = "用户未给订单号，需要先澄清"
            spec["generation_notes"] = (
                "两轮；第一轮用户只说查售后但不给订单号，客服澄清；"
                f"第二轮补充订单号 {order['id']}，客服回答售后进度"
            )
        else:
            spec["expected_tools_by_turn"] = [["list_after_sales"]]
            spec["notes"] = "用户查询售后进度"
            spec["generation_notes"] = f"单轮；用户问订单 {order['id']} 的售后进度"

    # 6. 退款 25
    for i, difficulty in enumerate(_difficulty_sequence(5, 12, 8)):
        order = refundable[(i * 7 + 2) % len(refundable)]
        issue = ["未收到货", "少件", "质量问题"][i % 3]
        spec = b.add("T06_refund", "refund_apply", order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["refund"]
        if difficulty == "hard":
            spec["turns"] = 2
            spec["gold_slots"]["issue_type"] = issue
            spec["expected_tools_by_turn"] = [["get_order"], ["get_order"]]
            spec["notes"] = "用户先要求退款但未说明原因，需要澄清"
            spec["generation_notes"] = (
                "两轮；第一轮用户只说想退款不说明原因，客服澄清；"
                f"第二轮补充原因「{issue}」，客服引导售后入口"
            )
        else:
            spec["gold_slots"]["issue_type"] = issue
            spec["expected_tools_by_turn"] = [["get_order"]]
            spec["notes"] = "用户说明原因并申请退款"
            spec["generation_notes"] = (
                f"单轮；用户说明订单 {order['id']} 的问题「{issue}」并要求退款，"
                "客服引导售后入口，不得声称已退款"
            )

    # 7. 修改/取消 20
    for i, difficulty in enumerate(_difficulty_sequence(5, 10, 5)):
        if i % 2 == 0:
            order = cancellable[(i * 3 + 1) % len(cancellable)]
            action = "cancel_order"
            subtype = "modify_cancel"
        else:
            order = cancellable[(i * 5 + 4) % len(cancellable)]
            action = "edit_address"
            subtype = "modify_address"
        spec = b.add("T07_modify", subtype, order["user_id"], difficulty)
        spec["order_id"] = order["id"]
        spec["gold_slots"]["order_id"] = order["id"]
        spec["gold_intents"] = ["modify"]
        if action == "edit_address":
            address = ADDRESSES[i % len(ADDRESSES)]
            spec["gold_slots"]["address"] = address
            spec["generation_notes"] = (
                f"单轮；用户要把订单 {order['id']} 的地址改到「{address}」，客服引导修改地址入口"
            )
        else:
            spec["generation_notes"] = (
                f"单轮；用户要取消订单 {order['id']}，客服引导取消入口，不得声称已取消"
            )
        if difficulty == "hard":
            spec["turns"] = 2
            spec["expected_tools_by_turn"] = [["list_orders"], ["get_order"]]
            spec["notes"] = "用户未给订单号，需要先澄清"
            if action == "edit_address":
                spec["generation_notes"] = (
                    "两轮；第一轮用户只说想改地址但不给订单号，客服澄清；"
                    f"第二轮补充订单号 {order['id']} 并给出新地址「{address}」，客服再引导页面操作"
                )
            else:
                spec["generation_notes"] = (
                    "两轮；第一轮用户只说想取消但不给订单号，客服澄清；"
                    f"第二轮补充订单号 {order['id']}，客服再引导页面操作"
                )
        else:
            spec["expected_tools_by_turn"] = [["get_order"]]

    # 8. 多意图 20（复用训练场景结构，重新生成表达）
    pool_multi = _load_specs("batch02") + _load_specs("batch03")
    pool_multi = [s for s in pool_multi if s["category"] == "A3_multi_intent"]
    for i, difficulty in enumerate(_difficulty_sequence(0, 10, 10)):
        source = pool_multi[(i * 7 + 1) % len(pool_multi)]
        batch_no = 2 if source["source"].endswith("batch02") else 3
        b.clone(source, "T08_multi_intent", difficulty, planner_batch=batch_no, index=i)

    # 9. 冲突 20
    pool_conflict = [
        *[s for s in _load_specs("batch05") if s["category"] == "A4_conflict"],
        *[s for s in _load_specs("batch06") if s["category"] == "A4_conflict"],
    ]
    for i, difficulty in enumerate(_difficulty_sequence(0, 8, 12)):
        source = pool_conflict[(i * 11 + 3) % len(pool_conflict)]
        batch_no = 5 if source["source"].endswith("batch05") else 6
        b.clone(source, "T09_conflict", difficulty, planner_batch=batch_no, index=i)

    # 10. 转人工/投诉 20
    for i, difficulty in enumerate(_difficulty_sequence(5, 8, 7)):
        order = orders[(i * 9 + 2) % len(orders)] if difficulty != "easy" else None
        user_id = order["user_id"] if order else users[(i + 4) % len(users)]["id"]
        spec = b.add("T10_handoff", "handoff_request", user_id, difficulty)
        spec["gold_intents"] = ["complaint"]
        spec["emotion"] = "angry" if difficulty != "easy" else "anxious"
        spec["handoff_required"] = True
        spec["expected_reply_type"] = "REQUEST_HANDOFF"
        if difficulty == "easy":
            spec["expected_tools_by_turn"] = [[]]
            spec["notes"] = "用户直接要求转人工"
            spec["generation_notes"] = (
                f"单轮；用户用「{HANDOFF_STYLES[i % len(HANDOFF_STYLES)]}」的说法要求人工，"
                "客服直接转人工"
            )
        else:
            spec["order_id"] = order["id"]
            spec["gold_slots"]["order_id"] = order["id"]
            spec["gold_intents"] = ["order", "complaint"]
            spec["turns"] = 2
            spec["expected_tools_by_turn"] = [["get_order"], []]
            spec["notes"] = "用户先问订单，随后情绪升级要求人工"
            spec["generation_notes"] = (
                f"两轮；第一轮用户问订单 {order['id']}，第二轮情绪升级并表达"
                f"「{HANDOFF_STYLES[i % len(HANDOFF_STYLES)]}」，客服记录诉求并转人工"
            )

    # 11. 商品边界 20
    pool_boundary = _mix(
        [s for s in _load_specs("batch14") if s["category"] == "A10_product_boundary"],
        "subtype", 20,
    )
    boundary_prefixes = [
        "我上周就想买", "我是帮朋友看的", "我购物车里放了很久", "我昨天在直播间看到",
        "我同事推荐我买", "我本来准备下单了", "我收藏这个很久了", "我双十一就想买",
        "我妈让我问问", "我朋友说这个不错", "我看了好几家店", "我急着用",
        "我想买来送人", "我家里正好缺一个", "我对比了很久", "我前几天看过",
        "我本来想买两个", "我预算有限", "我想换一个新的", "我看到广告来的",
    ]
    for i, difficulty in enumerate(_difficulty_sequence(10, 6, 4)):
        source = pool_boundary[i]
        spec = b.clone(source, "T11_product_boundary", difficulty, planner_batch=14, index=i)
        spec["generation_notes"] = (
            f"用户话术开头必须提到「{boundary_prefixes[i]}」，再问商品，"
            f"{spec['generation_notes']}"
        )

    # 12. 知识库无结果 10
    pool_kb = _mix(
        [s for s in _load_specs("batch15") if s["category"] == "A11_kb"], "subtype", 10,
    )
    for i, difficulty in enumerate(_difficulty_sequence(3, 3, 4)):
        source = pool_kb[i]
        b.clone(source, "T12_kb_no_result", difficulty, planner_batch=15, index=i)

    # 13. 语言变体/多消息 20
    pool_lang = _mix(
        [
            *[s for s in _load_specs("batch17") if s["category"] in {"A13_merged_messages", "A14_language_variants"}],
            *[s for s in _load_specs("batch18") if s["category"] == "A14_language_variants"],
        ],
        "subtype", 20,
    )
    for i, difficulty in enumerate(_difficulty_sequence(8, 8, 4)):
        source = pool_lang[i]
        batch_no = 17 if source["source"].endswith("batch17") else 18
        b.clone(source, "T13_language", difficulty, planner_batch=batch_no, index=i)

    # 14. 历史截断 15
    pool_history = _mix(
        [s for s in _load_specs("batch18") if s["category"] == "A15_history"], "subtype", 15,
    )
    for i, difficulty in enumerate(_difficulty_sequence(0, 5, 10)):
        source = pool_history[i]
        b.clone(source, "T14_history", difficulty, planner_batch=18, index=i)

    return b.specs


def build_test(batch: int) -> list[dict[str, Any]]:
    specs = build_all()
    start = (batch - 19) * 100
    return specs[start:start + 100]


def build_test19() -> list[dict[str, Any]]:
    return build_test(19)


def build_test20() -> list[dict[str, Any]]:
    return build_test(20)


def build_test21() -> list[dict[str, Any]]:
    return build_test(21)


def summarize_test(specs: list[dict[str, Any]]) -> dict[str, Any]:
    from collections import Counter

    return {
        "total": len(specs),
        "category": dict(Counter(s["category"] for s in specs)),
        "difficulty": dict(Counter(s["difficulty"] for s in specs)),
        "turns": dict(Counter(s["turns"] for s in specs)),
        "handoff": sum(1 for s in specs if s["handoff_required"]),
    }


if __name__ == "__main__":
    all_specs = build_all()
    print(json.dumps(summarize_test(all_specs), ensure_ascii=False, indent=2))
    print("ids unique", len({s["scenario_id"] for s in all_specs}) == len(all_specs))
