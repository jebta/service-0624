"""Batch 04 的确定性对话计划：复用 Batch 02/03 的组合计划，补足数量。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch2 import build_plan as build_plan_batch2  # noqa: E402
from finetune.data.expansion.plans_batch3 import build_plan as build_plan_batch3  # noqa: E402

BATCH2_SUBTYPES = {
    "product_order_clarify",
    "product_order_triple",
    "modify_refund_explicit",
    "modify_refund_clarify",
    "modify_refund_terminal",
    "complaint_refund_handoff",
    "complaint_refund_escalate",
    "complaint_refund_triple",
}
BATCH3_SUBTYPES = {
    "after_sales_order_explicit",
    "after_sales_order_clarify",
    "logistics_after_sales_explicit",
    "logistics_after_sales_clarify",
    "product_policy_explicit",
    "product_policy_exception",
    "product_policy_order",
}


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype == "product_policy_stockout":
        # 售罄商品的工具/标签与普通商品+规则一致
        return build_plan_batch3({**spec, "subtype": "product_policy_explicit"})
    if subtype in BATCH2_SUBTYPES:
        return build_plan_batch2(spec)
    if subtype in BATCH3_SUBTYPES:
        return build_plan_batch3(spec)
    raise ValueError(f"unknown batch4 subtype: {subtype}")


def build_plans(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_plan(spec) for spec in specs]


if __name__ == "__main__":
    from finetune.data.expansion.specs_batch4 import build_batch4

    specs = build_batch4()
    plans = build_plans(specs)
    print(json.dumps(plans[0], ensure_ascii=False, indent=2))
    print(f"plans: {len(plans)}")
