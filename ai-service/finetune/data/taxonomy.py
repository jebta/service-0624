"""客服微调标签体系的单一事实源。

生产代码的 `AgentOutput` 是 schema 的唯一来源，本模块只补充「意图 → 必需槽位 /
领域技能 / 典型工具」这类训练和评测都需要、但不该塞进模型输出 schema 的规则。

所有数据生成、交叉校验、指标计算脚本都必须从这里取规则，禁止各自硬编码。
"""

from __future__ import annotations

import sys
from pathlib import Path

AI_SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from atguigu.agent.llm.output import Intent, Slots  # noqa: E402

# 五个槽位的展示顺序，评测报告和 prompt 都按这个顺序排列
SLOT_KEYS: tuple[str, ...] = ("order_id", "time", "address", "amount", "issue_type")

INTENT_LABELS: dict[Intent, str] = {
    Intent.ORDER: "订单查询",
    Intent.PRODUCT: "商品查询",
    Intent.AFTER_SALES: "售后进度",
    Intent.REFUND: "退款/退货/换货申请",
    Intent.MODIFY: "取消订单/修改信息",
    Intent.COMPLAINT: "投诉",
    Intent.POLICY: "平台规则",
    Intent.SMALLTALK: "寒暄/无关",
}

# 推进该意图前必须拿到的槽位；商品意图用商品名或编号，不计入五槽位
REQUIRED_SLOTS: dict[Intent, tuple[str, ...]] = {
    Intent.ORDER: ("order_id",),
    Intent.PRODUCT: (),
    Intent.AFTER_SALES: ("order_id",),
    Intent.REFUND: ("order_id", "issue_type"),
    Intent.MODIFY: ("order_id",),
    Intent.COMPLAINT: (),
    Intent.POLICY: (),
    Intent.SMALLTALK: (),
}

# 意图到领域 Skill 的映射，用于数据生成时选择 load_skill
SKILL_BY_INTENT: dict[Intent, str | None] = {
    Intent.ORDER: "order_service",
    Intent.PRODUCT: "product_service",
    Intent.AFTER_SALES: "after_sales_service",
    Intent.REFUND: "after_sales_service",
    Intent.MODIFY: "order_service",
    Intent.COMPLAINT: None,
    Intent.POLICY: "policy_service",
    Intent.SMALLTALK: None,
}

# 写操作意图：只能通过 page_action 引导，不得声称已完成
WRITE_INTENTS: frozenset[Intent] = frozenset({Intent.REFUND, Intent.MODIFY})

# 每个意图最可能调用的工具，用于数据模拟与「工具选择是否合理」的软校验
TOOL_HINTS: dict[Intent, tuple[str, ...]] = {
    Intent.ORDER: ("list_orders", "get_order", "get_logistics"),
    Intent.PRODUCT: ("search_products", "get_product"),
    Intent.AFTER_SALES: ("list_after_sales", "get_order"),
    Intent.REFUND: ("get_order", "list_after_sales"),
    Intent.MODIFY: ("get_order",),
    Intent.COMPLAINT: (),
    Intent.POLICY: ("search_knowledge",),
    Intent.SMALLTALK: (),
}

# 转人工必须命中的信号，供数据标注和评测锚定
HANDOFF_SIGNALS: tuple[str, ...] = (
    "明确要求转人工",
    "情绪升级（辱骂、威胁、反复表达强烈不满）",
    "交易争议（金额争议、盗刷、报警、投诉监管）",
    "规则无法处理（超出权限、需人工审批）",
    "信息冲突且用户拒绝澄清",
)


def missing_slots(intents: list[Intent] | list[str], slots: Slots | dict[str, str | None]) -> list[str]:
    """按意图汇总「推进前仍缺失的必需槽位」。

    注意：`order` 意图在用户未给订单号时，允许先调用 `list_orders` 再让用户选择，
    因此该结果表示「信息尚未收齐」，不等于「必须 CLARIFY」。
    """
    normalized_intents = [Intent(intent) for intent in intents]
    slot_map = slots.model_dump() if isinstance(slots, Slots) else dict(slots)

    required: list[str] = []
    for intent in normalized_intents:
        for slot_key in REQUIRED_SLOTS.get(intent, ()):
            if slot_key not in required:
                required.append(slot_key)

    return [key for key in required if not slot_map.get(key)]


def validate_labels(intent: list[str], slots: dict[str, str | None], reply_type: str) -> list[str]:
    """校验一条标注是否自洽，返回错误列表；空列表表示通过。"""
    errors: list[str] = []

    if not intent:
        errors.append("intent 不能为空")

    parsed_intents: list[Intent] = []
    for raw_intent in intent:
        try:
            parsed_intents.append(Intent(raw_intent))
        except ValueError:
            errors.append(f"未知意图：{raw_intent}")

    unknown_slots = set(slots) - set(SLOT_KEYS)
    if unknown_slots:
        errors.append(f"未知槽位：{sorted(unknown_slots)}")

    if reply_type == "ANSWER" and not intent:
        errors.append("ANSWER 必须至少有一个 intent")

    missing = missing_slots(parsed_intents, slots) if parsed_intents else []
    if reply_type == "ANSWER" and missing:
        errors.append(f"ANSWER 但缺少必需槽位：{missing}")

    return errors


def is_write_intent(intents: list[str]) -> bool:
    """判断一组意图中是否包含写操作诉求。"""
    return any(Intent(intent) in WRITE_INTENTS for intent in intents)


ALL_INTENTS: tuple[Intent, ...] = tuple(Intent)
