"""Batch 1 的确定性对话计划：A1 转人工 / A2 工具失败。"""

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

TIMEOUT_RESULT = {
    "success": False,
    "code": "TOOL_CALL_FAILED",
    "message": "上游服务超时，暂时无法获取订单信息",
    "data": None,
}
FORBIDDEN_RESULT = {
    "success": False,
    "code": "FORBIDDEN",
    "message": "无权访问该订单",
    "data": None,
}
EMPTY_ORDER_LIST_RESULT = {
    "success": True,
    "code": "ORDER_LIST_COMPLETED",
    "message": "暂无订单",
    "data": [],
}


def _skill_step(skill_code: str) -> dict[str, Any]:
    return _tool("load_skill", {"skill_code": skill_code}, result_text=_load_skill_text(skill_code))


def _a1_summary(spec: dict[str, Any], demand: str) -> str:
    """A1 的交接摘要按真实诉求写，不把「转人工」误写成「投诉」。"""
    parts = [f"用户诉求：{demand}", f"用户：{spec['user_id']}"]
    if spec.get("order_id"):
        parts.append(f"订单：{spec['order_id']}")
    if spec.get("notes"):
        parts.append(f"背景：{spec['notes']}")
    if spec.get("emotion") in {"angry", "anxious"}:
        parts.append(f"情绪：{spec['emotion']}")
    return "；".join(parts)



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

    if subtype in {"explicit_simple", "explicit_with_order", "explicit_reject_ai"}:
        demand = {
            "explicit_simple": "转人工",
            "explicit_with_order": "订单查询、转人工",
            "explicit_reject_ai": "转人工（拒绝机器人服务）",
        }[subtype]
        turns.append({
            "tools": [],
            "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_a1_summary(spec, demand),
            ),
        })

    elif subtype == "explicit_after_answer":
        first_slots = {**_empty_slots(), "order_id": slots["order_id"]}
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(["order"], first_slots, "ANSWER")})
        turns.append({
            "tools": [],
            "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_a1_summary(spec, "订单查询、转人工"),
            ),
        })

    elif subtype == "order_not_found":
        tools = [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "CLARIFY")})

    elif subtype == "tool_network_error":
        tools = [_skill_step("order_service"), _tool(
            "get_order", {"order_id": slots["order_id"]}, TIMEOUT_RESULT,
        )]
        turns.append({"tools": tools, "output": _make_output(intents, slots, "DECLINE")})

    elif subtype == "unauthorized_order":
        tools = [_skill_step("order_service"), _tool(
            "get_order", {"order_id": slots["order_id"]}, FORBIDDEN_RESULT,
        )]
        turns.append({"tools": tools, "output": _make_output(intents, slots, "DECLINE")})

    elif subtype == "empty_order_list":
        tools = [_skill_step("order_service"), _tool("list_orders", {}, EMPTY_ORDER_LIST_RESULT)]
        turns.append({"tools": tools, "output": _make_output(intents, slots, "CLARIFY")})

    elif subtype == "retry_then_handoff":
        first_tools = [_skill_step("order_service"), _tool(
            "get_order", {"order_id": slots["order_id"]}, TIMEOUT_RESULT,
        )]
        turns.append({"tools": first_tools, "output": _make_output(intents, slots, "DECLINE")})
        turns.append({
            "tools": [],
            "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_handoff_summary(spec),
            ),
        })

    else:
        raise ValueError(f"unknown expansion subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None

    return {"scenario_id": spec["scenario_id"], "turns": turns}


def build_plans(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_plan(spec) for spec in specs]


if __name__ == "__main__":
    from finetune.data.expansion.specs import build_batch1

    specs = build_batch1()
    plans = build_plans(specs)
    print(json.dumps(plans[0], ensure_ascii=False, indent=2))
    print(f"plans: {len(plans)}")
