"""测试集计划：自定义简单场景 + 复用既有场景计划器。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch2 import build_plan as build_plan_batch2  # noqa: E402
from finetune.data.expansion.plans_batch3 import build_plan as build_plan_batch3  # noqa: E402
from finetune.data.expansion.plans_batch5 import build_plan as build_plan_batch5  # noqa: E402
from finetune.data.expansion.plans_batch6 import build_plan as build_plan_batch6  # noqa: E402
from finetune.data.expansion.plans_batch14 import build_plan as build_plan_batch14  # noqa: E402
from finetune.data.expansion.plans_batch15 import build_plan as build_plan_batch15  # noqa: E402
from finetune.data.expansion.plans_batch17 import build_plan as build_plan_batch17  # noqa: E402
from finetune.data.expansion.plans_batch18 import build_plan as build_plan_batch18  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.planner import (  # noqa: E402
    _empty_slots,
    _handoff_summary,
    _load_skill_text,
    _make_output,
    _run_tools,
    _tool,
)

CLONED_PLANNERS = {
    2: build_plan_batch2,
    3: build_plan_batch3,
    5: build_plan_batch5,
    6: build_plan_batch6,
    14: build_plan_batch14,
    15: build_plan_batch15,
    17: build_plan_batch17,
    18: build_plan_batch18,
}


def _skill_step(skill_code: str) -> dict[str, Any]:
    return _tool("load_skill", {"skill_code": skill_code}, result_text=_load_skill_text(skill_code))


def _slots(spec: dict[str, Any]) -> dict[str, str | None]:
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value
    return slots


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    planner_batch = spec.get("planner_batch") or 0
    if planner_batch:
        return CLONED_PLANNERS[planner_batch](spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    subtype = spec["subtype"]
    turns: list[dict[str, Any]] = []

    if subtype == "order_status":
        if spec["turns"] == 2:
            turns.append({
                "tools": _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "logistics_status":
        if spec["turns"] == 2:
            turns.append({
                "tools": _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
        tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "product_query":
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "policy_query":
        tools = [_skill_step("policy_service")] + _run_tools(spec, client, ["search_knowledge"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "after_sales_status":
        if spec["turns"] == 2:
            turns.append({
                "tools": _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
        tools = [_skill_step("after_sales_service")] + _run_tools(
            spec, client, ["list_after_sales"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "refund_apply":
        if spec["turns"] == 2:
            first_slots = {**_empty_slots(), "order_id": slots["order_id"]}
            turns.append({
                "tools": [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"]),
                "output": _make_output(intents, first_slots, "CLARIFY"),
            })
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype in {"modify_cancel", "modify_address"}:
        action = "cancel_order" if subtype == "modify_cancel" else "edit_address"
        if spec["turns"] == 2:
            turns.append({
                "tools": _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": action, "resource_id": slots["order_id"]},
        )})

    elif subtype == "handoff_request":
        if spec["turns"] == 1:
            turns.append({"tools": [], "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_handoff_summary(spec),
            )})
        else:
            first_tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
            turns.append({"tools": first_tools, "output": _make_output(["order"], slots, "ANSWER")})
            turns.append({"tools": [], "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_handoff_summary(spec, extra="用户情绪升级并要求人工处理"),
            )})

    else:
        raise ValueError(f"unknown test subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
