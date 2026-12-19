"""Batch 16 计划：A12 收尾（含 3 轮跨域）+ A13 多消息合并。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch15 import build_plan as build_plan_batch15  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.planner import (  # noqa: E402
    _empty_slots,
    _handoff_summary,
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
    if subtype in {"cross_product_order", "cross_order_policy"}:
        return build_plan_batch15(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    turns: list[dict[str, Any]] = []

    if subtype == "cross_after_sales_policy":
        first_tools = [_skill_step("after_sales_service")] + _run_tools(
            spec, client, ["list_after_sales"],
        )
        turns.append({"tools": first_tools, "output": _make_output(["after_sales"], slots, "ANSWER")})
        second_tools = [_skill_step("policy_service")] + _run_tools(
            spec, client, ["get_order", "search_knowledge"],
        )
        turns.append({"tools": second_tools, "output": _make_output(
            ["after_sales", "policy"], slots, "ANSWER",
        )})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec, extra="用户询问特殊情形能否退款，规则无法覆盖"),
        )})

    elif subtype == "cross_logistics_refund":
        first_slots = {**_empty_slots(), "order_id": slots["order_id"]}
        first_tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": first_tools, "output": _make_output(["order"], first_slots, "ANSWER")})
        # 第二轮只表达退款意愿，问题类型留到第三轮补充
        turns.append({
            "tools": [_skill_step("after_sales_service")],
            "output": _make_output(["refund"], first_slots, "CLARIFY"),
        })
        third_tools = _run_tools(spec, client, ["get_order"])
        turns.append({"tools": third_tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "merged_greeting_product":
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "merged_order_logistics":
        tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    else:
        raise ValueError(f"unknown batch16 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
