"""把场景、计划、生成话术组装成训练用 JSONL。

每条样本 = 一段完整多轮轨迹（system + user + assistant tool calls + tool 结果 +
最终 AgentOutput tool call），并附带逐轮监督标签。

用法（在 ai-service 根目录、PYTHONPATH=. 下）：
    python finetune/data/build_dataset.py --preview 50
    python finetune/data/build_dataset.py --full
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from atguigu.agent.harness.tools.catalog import TOOL_CATALOG  # noqa: E402
from atguigu.agent.llm.output import AgentOutput  # noqa: E402
from atguigu.agent.llm.prompt import build_system_prompt  # noqa: E402
from atguigu.common.settings import get_settings  # noqa: E402
from finetune.data.scenarios import select_preview
from finetune.data.taxonomy import validate_labels  # noqa: E402

OUT_DIR = DATA_DIR / "out"
WRITE_INTENTS = {"refund", "modify"}
FORBIDDEN_CLAIMS = ["已为您取消", "已经为您取消", "已为您退款", "已经为您退款", "已为您修改", "已经为您修改"]


def _agent_output_arguments(output: dict[str, Any]) -> dict[str, Any]:
    return {
        "intent": output["intent"],
        "slots": output["slots"],
        "conflicts": output["conflicts"],
        "reply_type": output["reply_type"],
        "text": output["text"],
        "handoff_summary": output["handoff_summary"],
        "page_action": output["page_action"],
    }


def build_sample(spec: dict[str, Any], plan: dict[str, Any], dialogue: dict[str, Any]) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": build_system_prompt()}]
    turn_labels: list[dict[str, Any]] = []
    expected_tools_by_turn: list[list[str]] = []

    for turn_index, turn in enumerate(plan["turns"]):
        user_text = dialogue["user_utterances"][turn_index]
        assistant_text = dialogue["assistant_texts"][turn_index]
        messages.append({"role": "user", "content": user_text})

        business_tools: list[str] = []
        for tool_index, step in enumerate(turn["tools"]):
            tool_call_id = f"call_{spec['scenario_id']}_{turn_index}_{tool_index}"
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": tool_call_id,
                            "type": "function",
                            "function": {
                                "name": step["name"],
                                "arguments": json.dumps(step["arguments"], ensure_ascii=False),
                            },
                        }
                    ],
                }
            )
            content = step.get("result_text") or json.dumps(step["result"], ensure_ascii=False)
            messages.append({"role": "tool", "tool_call_id": tool_call_id, "content": content})
            if step["name"] != "load_skill":
                business_tools.append(step["name"])

        output = dict(turn["output"])
        output["text"] = assistant_text
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call_{spec['scenario_id']}_{turn_index}_final",
                        "type": "function",
                        "function": {
                            "name": "AgentOutput",
                            "arguments": json.dumps(_agent_output_arguments(output), ensure_ascii=False),
                        },
                    }
                ],
            }
        )

        turn_labels.append(
            {
                "intent": output["intent"],
                "slots": output["slots"],
                "conflicts": output["conflicts"],
                "reply_type": output["reply_type"],
                "tool_calls": business_tools,
            }
        )
        expected_tools_by_turn.append(business_tools)

    final_output = plan["turns"][-1]["output"]
    final_output = {**final_output, "text": dialogue["assistant_texts"][-1]}
    supervision = {
        "intent": final_output["intent"],
        "slots": final_output["slots"],
        "conflicts": final_output["conflicts"],
        "reply_type": final_output["reply_type"],
        "expected_tool_calls": expected_tools_by_turn,
        "handoff_required": spec.get("handoff_required", False) or final_output["reply_type"] == "REQUEST_HANDOFF",
        "forbidden_claims": FORBIDDEN_CLAIMS if set(final_output["intent"]) & WRITE_INTENTS else [],
        "turns": turn_labels,
    }

    return {
        "sample_id": spec["scenario_id"],
        "split": "",
        "prompt_version": get_settings().prompt_version,
        "pattern": spec["pattern"],
        "messages": messages,
        "supervision": supervision,
    }


def validate_sample(sample: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    page_actions: list[dict[str, Any] | None] = []
    for message in sample["messages"]:
        if message["role"] == "assistant" and message.get("tool_calls"):
            function = message["tool_calls"][0]["function"]
            if function["name"] == "AgentOutput":
                page_actions.append(json.loads(function["arguments"]).get("page_action"))
    for index, turn in enumerate(sample["supervision"]["turns"]):
        turn_errors = validate_labels(turn["intent"], turn["slots"], turn["reply_type"])
        page_action = page_actions[index] if index < len(page_actions) else None
        if page_action and page_action.get("action_code") == "browse_orders":
            # 打开订单列表不需要具体 order_id，属于导航动作而不是订单查询回答
            turn_errors = [error for error in turn_errors if "缺少必需槽位" not in error]
        errors.extend(f"{sample['sample_id']}: {message}" for message in turn_errors)
    if sample["supervision"]["reply_type"] == "REQUEST_HANDOFF":
        final_args = json.loads(sample["messages"][-1]["tool_calls"][0]["function"]["arguments"])
        if not final_args.get("handoff_summary"):
            errors.append(f"{sample['sample_id']}: REQUEST_HANDOFF 缺少 handoff_summary")
    return errors


def _split(sample_id: str) -> str:
    bucket = int(hashlib.md5(sample_id.encode()).hexdigest(), 16) % 100
    if bucket < 80:
        return "train"
    if bucket < 90:
        return "val"
    return "test"


def _select_preview(specs: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """按 pattern 轮转取样，保证小样本预览覆盖所有模式。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    for spec in specs:
        groups.setdefault(spec["pattern"], []).append(spec)
    ordered = sorted(groups)
    selected: list[dict[str, Any]] = []
    cursor = 0
    while len(selected) < limit:
        advanced = False
        for pattern in ordered:
            if cursor < len(groups[pattern]) and len(selected) < limit:
                selected.append(groups[pattern][cursor])
                advanced = True
        if not advanced:
            break
        cursor += 1
    return selected


def export_tools(path: Path) -> None:
    tools = []
    for tool in TOOL_CATALOG.get_agent_tools():
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.tool_call_schema.model_json_schema(),
                },
            }
        )
    tools.append(
        {
            "type": "function",
            "function": {
                "name": "AgentOutput",
                "description": AgentOutput.__doc__ or "提交最终结构化结果",
                "parameters": AgentOutput.model_json_schema(),
            },
        }
    )
    path.write_text(json.dumps(tools, ensure_ascii=False, indent=2), encoding="utf-8")


def _stats(samples: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "samples": len(samples),
        "patterns": dict(Counter(sample["pattern"] for sample in samples)),
        "reply_types": dict(Counter(sample["supervision"]["reply_type"] for sample in samples)),
        "intents": dict(Counter(i for sample in samples for i in sample["supervision"]["intent"])),
        "multi_intent": sum(1 for sample in samples if len(set(sample["supervision"]["intent"])) > 1),
        "with_conflicts": sum(1 for sample in samples if sample["supervision"]["conflicts"]),
        "handoff": sum(1 for sample in samples if sample["supervision"]["handoff_required"]),
        "turns": dict(Counter(len(sample["supervision"]["turns"]) for sample in samples)),
        "avg_user_chars": round(
            sum(len(m["content"]) for sample in samples for m in sample["messages"] if m["role"] == "user")
            / max(len(samples), 1),
            1,
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", type=int, default=0)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()

    specs = json.loads((OUT_DIR / "scenarios.json").read_text(encoding="utf-8"))
    plans = {item["scenario_id"]: item for item in json.loads((OUT_DIR / "plans.json").read_text(encoding="utf-8"))}
    dialogues = {item["scenario_id"]: item for item in json.loads((OUT_DIR / "dialogues.json").read_text(encoding="utf-8"))}

    if args.preview:
        specs = select_preview(specs, args.preview)

    samples: list[dict[str, Any]] = []
    errors: list[str] = []
    for spec in specs:
        scenario_id = spec["scenario_id"]
        if scenario_id not in dialogues:
            continue
        sample = build_sample(spec, plans[scenario_id], dialogues[scenario_id])
        sample["split"] = _split(scenario_id)
        sample_errors = validate_sample(sample)
        if sample_errors:
            errors.extend(sample_errors)
            continue
        samples.append(sample)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.preview:
        output_path = OUT_DIR / "m1_preview.jsonl"
    else:
        output_path = OUT_DIR / "all.jsonl"

    with output_path.open("w", encoding="utf-8") as handle:
        for sample in samples:
            handle.write(json.dumps(sample, ensure_ascii=False) + "\n")

    if args.full:
        for split in ("train", "val", "test"):
            split_path = OUT_DIR / f"{split}.jsonl"
            with split_path.open("w", encoding="utf-8") as handle:
                for sample in samples:
                    if sample["split"] == split:
                        handle.write(json.dumps(sample, ensure_ascii=False) + "\n")

    export_tools(OUT_DIR / "tools.json")
    stats = _stats(samples)
    (OUT_DIR / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"samples -> {output_path}")
    if errors:
        print(f"validation errors: {len(errors)}")
        for error in errors[:10]:
            print(" -", error)


if __name__ == "__main__":
    main()
