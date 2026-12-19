"""Batch 18 计划：A14 收尾 + A15 历史截断/超长会话。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1]
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from finetune.data.expansion.plans_batch17 import build_plan as build_plan_batch17  # noqa: E402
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


def _empty_knowledge_step(spec: dict[str, Any]) -> dict[str, Any]:
    query = spec.get("knowledge_query") or "平台规则"
    return _tool(
        "search_knowledge",
        {"query": query},
        {
            "success": True,
            "code": "KNOWLEDGE_SEARCH_COMPLETED",
            "message": "未找到相关知识内容",
            "data": [],
        },
    )


def _slots(spec: dict[str, Any]) -> dict[str, str | None]:
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value
    return slots


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype in {
        "typo_order_logistics", "typo_product", "dialect_order_logistics",
        "dialect_product", "mixed_order", "mixed_refund", "long_order",
    }:
        return build_plan_batch17(spec)

    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _slots(spec)
    order_id = slots["order_id"]
    turns: list[dict[str, Any]] = []

    if subtype == "history_retain":
        first_tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": first_tools, "output": _make_output(["order"], slots, "ANSWER")})
        product_tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        )
        turns.append({"tools": product_tools, "output": _make_output(["product"], slots, "ANSWER")})
        policy_tools = [_skill_step("policy_service"), _empty_knowledge_step(spec)]
        turns.append({"tools": policy_tools, "output": _make_output(["policy"], slots, "DECLINE")})
        turns.append({"tools": [], "output": _make_output(["smalltalk"], slots, "ANSWER")})
        last_tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": last_tools, "output": _make_output(["order"], slots, "ANSWER")})

    elif subtype == "history_reask":
        first_tools = [_skill_step("order_service")] + _run_tools(
            spec, client, ["get_order", "get_logistics"],
        )
        turns.append({"tools": first_tools, "output": _make_output(["order"], slots, "ANSWER")})
        product_tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products"],
        )
        turns.append({"tools": product_tools, "output": _make_output(["product"], _empty_slots(), "ANSWER")})
        turns.append({"tools": [], "output": _make_output(["smalltalk"], _empty_slots(), "ANSWER")})
        turns.append({"tools": [], "output": _make_output(["order"], _empty_slots(), "CLARIFY")})
        last_tools = _run_tools(spec, client, ["get_order", "get_logistics"])
        turns.append({"tools": last_tools, "output": _make_output(["order"], slots, "ANSWER")})

    elif subtype == "history_update":
        first_spec = {**spec, "order_id": spec["first_order_id"]}
        first_slots = {**_empty_slots(), "order_id": spec["first_order_id"]}
        first_tools = [_skill_step("order_service")] + _run_tools(first_spec, client, ["get_order"])
        turns.append({"tools": first_tools, "output": _make_output(["order"], first_slots, "ANSWER")})
        second_tools = _run_tools(spec, client, ["get_order"])
        turns.append({"tools": second_tools, "output": _make_output(["order"], slots, "ANSWER")})
        product_tools = [_skill_step("product_service")] + _run_tools(
            spec, client, ["search_products", "get_product"],
        )
        turns.append({"tools": product_tools, "output": _make_output(["product"], slots, "ANSWER")})
        policy_tools = [_skill_step("policy_service"), _empty_knowledge_step(spec)]
        turns.append({"tools": policy_tools, "output": _make_output(["policy"], slots, "DECLINE")})
        turns.append({"tools": [], "output": _make_output(["smalltalk"], slots, "ANSWER")})
        last_tools = _run_tools(spec, client, ["get_order", "get_logistics"])
        turns.append({"tools": last_tools, "output": _make_output(["order"], slots, "ANSWER")})

    else:
        raise ValueError(f"unknown batch18 subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
