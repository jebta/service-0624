"""Batch 02 的确定性对话计划：A3 多意图组合。"""

from __future__ import annotations

import json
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

    if subtype == "product_order_explicit":
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product", "get_order"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "product_order_clarify":
        first_tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product", "list_orders"],
        )
        turns.append({"tools": first_tools, "output": _make_output(intents, _empty_slots(), "CLARIFY")})
        turns.append({"tools": _run_tools(spec, client, ["get_order"]),
                      "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "product_order_triple":
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product", "get_order", "search_knowledge"],
        )
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif subtype == "modify_refund_explicit":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "edit_address", "resource_id": slots["order_id"]},
        )})

    elif subtype == "modify_refund_clarify":
        first_slots = {**_empty_slots(), "issue_type": slots["issue_type"]}
        first_tools = [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"])
        turns.append({"tools": first_tools, "output": _make_output(intents, first_slots, "CLARIFY")})
        turns.append({"tools": _run_tools(spec, client, ["get_order"]), "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "modify_refund_terminal":
        first_tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": first_tools, "output": _make_output(["modify"], slots, "ANSWER")})
        turns.append({"tools": _run_tools(spec, client, ["get_order"]), "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "complaint_refund_handoff":
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "complaint_refund_escalate":
        first_tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": first_tools, "output": _make_output(
            ["refund"], slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "complaint_refund_triple":
        tools = [_skill_step("after_sales_service")] + _run_tools(
            spec, client, ["get_order", "search_knowledge"],
        )
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    else:
        raise ValueError(f"unknown batch2 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None

    return {"scenario_id": spec["scenario_id"], "turns": turns}


def build_plans(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_plan(spec) for spec in specs]


if __name__ == "__main__":
    from finetune.data.expansion.specs_batch2 import build_batch2

    specs = build_batch2()
    plans = build_plans(specs)
    print(json.dumps(plans[0], ensure_ascii=False, indent=2))
    print(f"plans: {len(plans)}")
