"""Batch 23 测试集补充计划。"""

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


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = spec["gold_slots"]
    intents = list(spec["gold_intents"])
    subtype = spec["subtype"]
    turns: list[dict[str, Any]] = []

    if subtype == "test_kb_no_result":
        tools = [_skill_step("policy_service"), _empty_knowledge_step(spec)]
        if spec["expected_reply_type"] == "REQUEST_HANDOFF":
            turns.append({"tools": tools, "output": _make_output(
                intents, slots, "REQUEST_HANDOFF",
                handoff_summary=_handoff_summary(spec, extra=f"知识库无结果：{spec['knowledge_query']}"),
            )})
        else:
            turns.append({"tools": tools, "output": _make_output(intents, slots, "DECLINE")})

    elif subtype == "test_browse_orders":
        turns.append({
            "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["list_orders"]),
            "output": _make_output(
                intents, _empty_slots(), "ANSWER",
                page_action={"action_code": "browse_orders", "resource_id": None},
            ),
        })

    elif subtype == "test_open_order_detail":
        turns.append({
            "tools": [_skill_step("order_service")] + _run_tools(spec, client, ["get_order"]),
            "output": _make_output(
                intents, slots, "ANSWER",
                page_action={"action_code": "open_order_detail", "resource_id": slots["order_id"]},
            ),
        })

    elif subtype == "test_view_after_sales":
        turns.append({
            "tools": [_skill_step("after_sales_service")] + _run_tools(
                spec, client, ["get_order", "list_after_sales"],
            ),
            "output": _make_output(
                intents, slots, "ANSWER",
                page_action={"action_code": "view_after_sales", "resource_id": slots["order_id"]},
            ),
        })

    elif subtype == "test_smalltalk":
        turns.append({"tools": [], "output": _make_output(intents, slots, "ANSWER")})

    else:
        raise ValueError(f"unknown test supplement subtype: {subtype}")

    for turn in turns:
        turn["output"]["text"] = None
    return {"scenario_id": spec["scenario_id"], "turns": turns}
