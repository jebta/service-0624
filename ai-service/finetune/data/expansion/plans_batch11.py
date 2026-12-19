"""Batch 11 计划：A7 页面动作 + A8 金额定位。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch10 import build_plan as build_plan_batch10  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.planner import (  # noqa: E402
    _empty_slots,
    _load_skill_text,
    _make_output,
    _run_tools,
    _tool,
)

BATCH10_SUBTYPES = {"browse_orders", "open_order_detail", "view_after_sales"}


def _skill_step(skill_code: str) -> dict[str, Any]:
    return _tool("load_skill", {"skill_code": skill_code}, result_text=_load_skill_text(skill_code))


def _slots(spec: dict[str, Any]) -> dict[str, str | None]:
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value
    return slots


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype in BATCH10_SUBTYPES:
        return build_plan_batch10(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    if subtype == "amount_order_lookup":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"])
        plan = {
            "scenario_id": spec["scenario_id"],
            "turns": [{"tools": tools, "output": _make_output(["order"], slots, "ANSWER")}],
            # order_id 是客服从订单列表里定位出来的，不要求用户话术里出现
            "derived_slots": ["order_id"],
        }
        plan["turns"][0]["output"]["text"] = None
        return plan
    raise ValueError(f"unknown batch11 subtype: {subtype}")
