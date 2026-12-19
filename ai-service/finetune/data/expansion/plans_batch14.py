"""Batch 14 计划：A9 收尾 + A10 商品边界。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch13 import build_plan as build_plan_batch13  # noqa: E402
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
    if subtype == "regulator_complaint":
        return build_plan_batch13(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    turns: list[dict[str, Any]] = []

    if subtype in {"product_offsale", "product_stockout"}:
        tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        )
        turns.append({"tools": tools, "output": _make_output(["product"], slots, "ANSWER")})

    elif subtype == "product_no_result":
        tools = [_skill_step("product_service")] + _run_tools(spec, client, ["search_products"])
        turns.append({"tools": tools, "output": _make_output(["product"], slots, "DECLINE")})

    else:
        raise ValueError(f"unknown batch14 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
