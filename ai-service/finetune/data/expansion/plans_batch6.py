"""Batch 06 的确定性对话计划：A4 剩余冲突 + A5 拒绝澄清。"""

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


def _get_order(client: FixtureEcommerceClient, order_id: str) -> dict[str, Any]:
    return _tool("get_order", {"order_id": order_id}, client.get(f"/orders/{order_id}"))


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    subtype = spec["subtype"]
    conflicts = spec.get("conflicts") or []
    turns: list[dict[str, Any]] = []

    if subtype == "order_id_conflict_self_correct":
        first, second = conflicts[0]["values"]
        first_slots = {**_empty_slots(), "order_id": first}
        turns.append({"tools": [_skill_step("order_service"), _get_order(client, first)],
                      "output": _make_output(["order"], first_slots, "ANSWER")})
        turns.append({"tools": [_get_order(client, second)], "output": _make_output(
            intents, slots, "ANSWER", conflicts=conflicts,
        )})

    elif subtype == "order_id_conflict_clarify":
        first, second = conflicts[0]["values"]
        first_slots = {**_empty_slots(), "order_id": first}
        turns.append({"tools": [_skill_step("order_service"), _get_order(client, first)],
                      "output": _make_output(["order"], first_slots, "CLARIFY", conflicts=conflicts)})
        turns.append({"tools": [_get_order(client, second)], "output": _make_output(
            intents, slots, "ANSWER", conflicts=conflicts,
        )})

    elif subtype == "order_id_conflict_insist":
        first, second = conflicts[0]["values"]
        first_slots = {**_empty_slots(), "order_id": first}
        turns.append({"tools": [_skill_step("order_service"), _get_order(client, first)],
                      "output": _make_output(["order"], first_slots, "CLARIFY", conflicts=conflicts)})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF", conflicts=conflicts,
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "issue_type_conflict_clarify":
        first = conflicts[0]["values"][0]
        first_slots = {**_empty_slots(), "order_id": slots["order_id"], "issue_type": first}
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, first_slots, "CLARIFY", conflicts=conflicts,
        )})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "CLARIFY", conflicts=conflicts,
        )})

    elif subtype == "issue_type_conflict_handoff":
        first = conflicts[0]["values"][0]
        first_slots = {**_empty_slots(), "order_id": slots["order_id"], "issue_type": first}
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, first_slots, "CLARIFY", conflicts=conflicts,
        )})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF", conflicts=conflicts,
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "issue_type_conflict_answer":
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER", conflicts=conflicts,
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif subtype == "refuse_order_id":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"])
        turns.append({"tools": tools, "output": _make_output(["order"], _empty_slots(), "CLARIFY")})
        turns.append({"tools": [], "output": _make_output(
            intents, _empty_slots(), "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "refuse_issue_type":
        first_slots = {**_empty_slots(), "order_id": slots["order_id"]}
        tools = [_skill_step("after_sales_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(["order", "refund"], first_slots, "CLARIFY")})
        turns.append({"tools": [], "output": _make_output(
            intents, first_slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype == "refuse_angry":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"])
        turns.append({"tools": tools, "output": _make_output(["order"], _empty_slots(), "CLARIFY")})
        turns.append({"tools": [], "output": _make_output(
            intents, _empty_slots(), "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    else:
        raise ValueError(f"unknown batch6 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None

    return {"scenario_id": spec["scenario_id"], "turns": turns}


def build_plans(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_plan(spec) for spec in specs]


if __name__ == "__main__":
    from finetune.data.expansion.specs_batch6 import build_batch6

    specs = build_batch6()
    plans = build_plans(specs)
    print(json.dumps(plans[0], ensure_ascii=False, indent=2))
    print(f"plans: {len(plans)}")
