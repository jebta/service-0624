"""把场景规格转换成「确定性的对话计划」。

计划里每一轮包含：用户轮次、工具调用序列及其返回、以及该轮最终的结构化输出
（不含自然语言 text，text 由 generate_dialogue.py 生成）。

所有工具返回都来自 fixture，保证训练样本内部自洽。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from atguigu.agent.harness.rules.skill import SKILL_CATALOG  # noqa: E402
from atguigu.agent.llm.output import Intent  # noqa: E402
from finetune.data.fixture_client import FixtureEcommerceClient  # noqa: E402
from finetune.data.taxonomy import INTENT_LABELS, SKILL_BY_INTENT  # noqa: E402

POLICY_DIR = DATA_DIR / "fixture" / "policies"
SLOT_KEYS = ("order_id", "time", "address", "amount", "issue_type")

SKILL_BY_PATTERN: dict[str, str | None] = {
    "order_with_id": "order_service",
    "order_missing_id": "order_service",
    "logistics": "order_service",
    "product_search": "product_service",
    "after_sales": "after_sales_service",
    "refund_missing_issue": "after_sales_service",
    "refund_all": "after_sales_service",
    "modify_cancel": "order_service",
    "conflict_address": "order_service",
    "multi_intent": "order_service",
    "policy": "policy_service",
    "complaint": None,
    "smalltalk": None,
    "out_of_scope": None,
}


def _empty_slots() -> dict[str, str | None]:
    return {key: None for key in SLOT_KEYS}


def _policy_contents(query: str) -> list[str]:
    files = sorted(POLICY_DIR.glob("*.md"))
    scored: list[tuple[int, str]] = []
    for file in files:
        content = file.read_text(encoding="utf-8")
        score = sum(1 for char in set(query) if char in content)
        scored.append((score, content))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [content for _, content in scored[:2]]


def _load_skill_text(skill_code: str) -> str:
    skill = SKILL_CATALOG.get_skill_definition(skill_code)
    guidance = "\n".join(
        f"{index}.{item}" for index, item in enumerate(skill.guidance, start=1)
    )
    return f"已加载到领域码{skill_code},且对应的领域指导是{guidance}"


def _tool(name: str, arguments: dict[str, Any], result: dict[str, Any] | None = None,
          result_text: str | None = None) -> dict[str, Any]:
    return {"name": name, "arguments": arguments, "result": result, "result_text": result_text}


def _make_output(
        intents: list[str],
        slots: dict[str, str | None],
        reply_type: str,
        *,
        conflicts: list[dict[str, Any]] | None = None,
        handoff_summary: str | None = None,
        page_action: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "intent": intents,
        "slots": slots,
        "conflicts": conflicts or [],
        "reply_type": reply_type,
        "handoff_summary": handoff_summary,
        "page_action": page_action,
    }


def _handoff_summary(spec: dict[str, Any], extra: str = "") -> str:
    intent_labels = [INTENT_LABELS.get(Intent(intent), intent) for intent in spec["gold_intents"]]
    parts = [
        f"用户诉求：{'、'.join(intent_labels)}",
        f"用户：{spec['user_id']}",
    ]
    if spec.get("order_id"):
        parts.append(f"订单：{spec['order_id']}")
    if spec.get("notes"):
        parts.append(f"背景：{spec['notes']}")
    if spec.get("emotion") in {"angry", "anxious"}:
        parts.append(f"情绪：{spec['emotion']}")
    if extra:
        parts.append(extra)
    return "；".join(parts)


def _run_tools(spec: dict[str, Any], client: FixtureEcommerceClient, names: list[str]) -> list[dict[str, Any]]:
    """按顺序执行计划中的业务工具，返回带 fixture 结果的步骤列表。"""
    steps: list[dict[str, Any]] = []
    order_id = spec.get("order_id")

    for name in names:
        if name == "list_orders":
            steps.append(_tool(name, {}, client.get("/orders")))
        elif name == "get_order":
            steps.append(_tool(name, {"order_id": order_id}, client.get(f"/orders/{order_id}")))
        elif name == "get_logistics":
            steps.append(_tool(name, {"order_id": order_id}, client.get(f"/orders/{order_id}/logistics")))
        elif name == "search_products":
            query = spec.get("product_query") or ""
            result = client.get("/products", {"query": query})
            steps.append(_tool(name, {"query": query}, result))
        elif name == "get_product":
            query = spec.get("product_query") or ""
            search_result = client.get("/products", {"query": query})
            product_id = (search_result.get("data") or [{}])[0].get("id")
            steps.append(_tool(name, {"product_id": product_id}, client.get(f"/products/{product_id}")))
        elif name == "list_after_sales":
            steps.append(_tool(name, {"order_id": order_id}, client.get("/after-sales", {"order_id": order_id})))
        elif name == "search_knowledge":
            query = spec.get("knowledge_query") or spec.get("notes") or "平台规则"
            steps.append(
                _tool(
                    name,
                    {"query": query},
                    {
                        "success": True,
                        "code": "KNOWLEDGE_SEARCH_COMPLETED",
                        "message": "已找到相关知识内容",
                        "data": _policy_contents(query),
                    },
                )
            )
        else:
            raise ValueError(f"unknown tool: {name}")

    return steps


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    client = FixtureEcommerceClient(user_id=spec["user_id"])
    slots = _empty_slots()
    for key, value in spec["gold_slots"].items():
        slots[key] = value

    intents = list(spec["gold_intents"])
    primary_skill = SKILL_BY_PATTERN.get(spec["pattern"])
    if primary_skill is None and intents:
        primary_skill = SKILL_BY_INTENT.get(Intent(intents[0]))
    turns: list[dict[str, Any]] = []
    pattern = spec["pattern"]

    if pattern == "order_with_id":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "order_missing_id":
        first_slots = {**_empty_slots(), "time": slots["time"]}
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["list_orders"])
        turns.append({"tools": tools, "output": _make_output(intents, first_slots, "CLARIFY")})
        turns.append({"tools": _run_tools(spec, client, ["get_order"]),
                      "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "logistics":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order", "get_logistics"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "product_search":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["search_products", "get_product"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "after_sales":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["list_after_sales"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "refund_missing_issue":
        first_slots = {**_empty_slots(), "order_id": slots["order_id"]}
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(intents, first_slots, "CLARIFY")})
        turns.append({"tools": _run_tools(spec, client, ["get_order"]), "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif pattern == "refund_all":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "apply_after_sale", "resource_id": slots["order_id"]},
        )})

    elif pattern == "modify_cancel":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order"])
        turns.append({"tools": tools, "output": _make_output(
            intents, slots, "ANSWER",
            page_action={"action_code": "cancel_order", "resource_id": slots["order_id"]},
        )})

    elif pattern == "complaint":
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF", handoff_summary=_handoff_summary(spec),
        )})

    elif pattern == "policy":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["search_knowledge"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "smalltalk":
        turns.append({"tools": [], "output": _make_output(intents, slots, "ANSWER")})

    elif pattern == "out_of_scope":
        turns.append({"tools": [], "output": _make_output(intents, slots, "DECLINE")})

    elif pattern == "conflict_address":
        conflicts = spec["conflicts"]
        address_a, address_b = conflicts[0]["values"]
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order"])
        first_slots = {**_empty_slots(), "order_id": slots["order_id"], "address": address_a}
        turns.append({"tools": tools, "output": _make_output(
            intents, first_slots, "ANSWER",
            page_action={"action_code": "edit_address", "resource_id": slots["order_id"]},
        )})
        turns.append({"tools": [], "output": _make_output(
            intents, slots, "REQUEST_HANDOFF", conflicts=conflicts,
            handoff_summary=_handoff_summary(spec, extra=f"用户先说改到 {address_a}，随后又改口为 {address_b}"),
        )})

    elif pattern == "multi_intent":
        tools = ([_tool("load_skill", {"skill_code": primary_skill}, result_text=_load_skill_text(primary_skill))]
                 if primary_skill else []) + _run_tools(spec, client, ["get_order", "get_logistics", "search_knowledge"])
        turns.append({"tools": tools, "output": _make_output(intents, slots, "CLARIFY")})

    else:
        raise ValueError(f"unknown pattern: {pattern}")

    # 删除空 text 占位，交给对话生成器填
    for turn in turns:
        turn["output"]["text"] = None

    return {"scenario_id": spec["scenario_id"], "turns": turns}


def build_plans(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_plan(spec) for spec in specs]


def main() -> None:
    specs = json.loads((DATA_DIR / "out" / "scenarios.json").read_text(encoding="utf-8"))
    plans = build_plans(specs)
    output = DATA_DIR / "out" / "plans.json"
    output.write_text(json.dumps(plans, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {len(plans)} plans -> {output}")


if __name__ == "__main__":
    main()
