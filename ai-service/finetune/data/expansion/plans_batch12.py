"""Batch 12 计划：A8 金额槽位。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch11 import build_plan as build_plan_batch11  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.planner import (  # noqa: E402
    _empty_slots,
    _load_skill_text,
    _make_output,
    _run_tools,
    _tool,
)


def _skill_step(skill_code: str) -> dict[str, Any]:
    return _tool("load_skill", {"skill_code": skill_code}, result_text=_load_skill_text(skill_code))


def _slots(spec: dict[str, Any]) -> dict[str, str | None]:
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value
    return slots


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype == "amount_order_lookup":
        return build_plan_batch11(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    turns: list[dict[str, Any]] = []

    if subtype == "amount_refund":
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            ["order", "refund"], slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "amount_query":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(["order"], slots, "ANSWER")})

    else:
        raise ValueError(f"unknown batch12 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
