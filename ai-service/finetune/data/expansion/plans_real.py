"""Batch 22 计划：真实对话参考样本。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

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
    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    subtype = spec["subtype"]
    turns: list[dict[str, Any]] = []

    if subtype == "real_handoff_single":
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF", handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "real_handoff_with_order":
        first_tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": first_tools, "output": _make_output(["order"], slots, "ANSWER")})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec, extra="用户查询订单后情绪升级，要求人工"),
        )})

    elif subtype == "real_order_missing":
        turns.append({
            "tools": _run_tools(spec, client, ["list_orders"]),
            "output": _make_output(intents, _empty_slots(), "CLARIFY"),
        })

    elif subtype == "real_order_status":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_logistics":
        tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_cancel":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "cancel_order", "resource_id": slots["order_id"]},
        )})

    elif subtype == "real_edit_address":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "edit_address", "resource_id": slots["order_id"]},
        )})

    elif subtype == "real_after_apply":
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "real_after_status":
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["list_after_sales"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_policy":
        tools = [_skill_step("policy_service")] + _run_tools(spec, client, ["search_knowledge"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_complaint":
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec, extra="退款争议，用户要求投诉并转人工"),
        )})

    elif subtype == "real_product":
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        ) + [_skill_step("policy_service")] + _run_tools(spec, client, ["search_knowledge"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_smalltalk":
        turns.append({"tools": [], "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "real_smalltalk_order":
        turns.append({"tools": [], "output": _make_output(["smalltalk"], _empty_slots(), "ANSWER")})
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype in {"real_order_not_found", "real_tool_failure"}:
        turns.append({"tools": [], "output": _make_output(intents, slots, "DECLINE")})

    elif subtype == "real_out_of_scope":
        turns.append({"tools": [], "output": _make_output(intents, slots, "DECLINE")})

    elif subtype == "real_browse_orders":
        turns.append({
            "tools": _run_tools(spec, client, ["list_orders"]),
            "output": _make_output(
                intents, _empty_slots(), "ANSWER",
                page_action={"action_code": "browse_orders", "resource_id": None},
            ),
        })

    else:
        raise ValueError(f"unknown real subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
