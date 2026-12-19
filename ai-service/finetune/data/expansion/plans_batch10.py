"""Batch 10 计划：A6 剩余多轮 + A7 页面动作。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch8 import build_plan as build_plan_batch8  # noqa: E402
from finetune.data.expansion.plans_batch9 import build_plan as build_plan_batch9  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.planner import (  # noqa: E402
    _empty_slots,
    _handoff_summary,
    _load_skill_text,
    _make_output,
    _run_tools,
    _tool,
)

BATCH8_SUBTYPES = {"a6_three_turn_clarify", "a6_three_turn_change"}
BATCH9_SUBTYPES = {"a6_four_turn_clarify_change"}


def _skill_step(skill_code: str) -> dict[str, Any]:
    return _tool("load_skill", {"skill_code": skill_code}, result_text=_load_skill_text(skill_code))


def _slots(spec: dict[str, Any]) -> dict[str, str | None]:
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value
    return slots


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype in BATCH8_SUBTYPES:
        return build_plan_batch8(spec)
    if subtype in BATCH9_SUBTYPES:
        return build_plan_batch9(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    turns: list[dict[str, Any]] = []

    if subtype == "a6_three_turn_supplement":
        turns.append({
            "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"]),
            "output": _make_output(["order"], slots, "ANSWER"),
        })
        turns.append({
            "tools": [_skill_step("product_service")] + _run_tools(
                spec, client, ["search_products", "get_product"],
            ),
            "output": _make_output(["product"], slots, "ANSWER"),
        })
        turns.append({
            "tools": [_skill_step("policy_service")] + _run_tools(spec, client, ["search_knowledge"]),
            "output": _make_output(["policy"], slots, "ANSWER"),
        })

    elif subtype == "a6_four_turn_refund_handoff":
        turns.append({
            "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"]),
            "output": _make_output(["order"], slots, "ANSWER"),
        })
        turns.append({
            "tools": _run_tools(spec, client, ["get_order"]),
            "output": _make_output(
                ["order", "refund"], slots, "ANSWER",
                page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
            ),
        })
        turns.append({
            "tools": _run_tools(spec, client, ["get_order"]),
            "output": _make_output(["order", "refund"], slots, "ANSWER"),
        })
        turns.append({
            "tools": [], "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_handoff_summary(spec),
            ),
        })

    elif subtype == "browse_orders":
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "browse_orders", "resource_id": None},
        )})

    elif subtype == "open_order_detail":
        if spec["turns"] == 1:
            turns.append({
                "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"]),
                "output": _make_output(
                    intents, slots, "ANSWER",
                    page_action={"action_code": "open_order_detail", "resource_id": slots["order_id"]},
                ),
            })
        else:
            turns.append({
                "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
            turns.append({
                "tools": _run_tools(spec, client, ["get_order"]),
                "output": _make_output(
                    intents, slots, "ANSWER",
                    page_action={"action_code": "open_order_detail", "resource_id": slots["order_id"]},
                ),
            })

    elif subtype == "view_after_sales":
        if spec["turns"] == 1:
            turns.append({
                "tools": [_skill_step("after_sales_service")] + _run_tools(
                    spec, client, ["get_order", "list_after_sales"],
                ),
                "output": _make_output(
                    intents, slots, "ANSWER",
                    page_action={"action_code": "view_after_sales", "resource_id": slots["order_id"]},
                ),
            })
        else:
            turns.append({
                "tools": [_skill_step("after_sales_service")] + _run_tools(spec, client, ["list_orders"]),
                "output": _make_output(intents, _empty_slots(), "CLARIFY"),
            })
            turns.append({
                "tools": _run_tools(spec, client, ["get_order", "list_after_sales"]),
                "output": _make_output(
                    intents, slots, "ANSWER",
                    page_action={"action_code": "view_after_sales", "resource_id": slots["order_id"]},
                ),
            })

    else:
        raise ValueError(f"unknown batch10 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
