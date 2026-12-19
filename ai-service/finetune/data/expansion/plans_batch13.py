"""Batch 13 计划：A9 情绪/辱骂/监管 + A8 收尾。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch12 import build_plan as build_plan_batch12  # noqa: E402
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
    if subtype in {"amount_refund", "amount_query"}:
        return build_plan_batch12(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    intents = list(spec["gold_intents"])
    turns: list[dict[str, Any]] = []

    if subtype == "emotion_escalation":
        turns.append({
            "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"]),
            "output": _make_output(["order"], slots, "ANSWER"),
        })
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    elif subtype in {"emotional_abuse", "regulator_complaint"}:
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF",
            handoff_summary=_handoff_summary(spec),
        )})

    else:
        raise ValueError(f"unknown batch13 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
