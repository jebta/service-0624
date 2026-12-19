"""第六阶段数据质量审查（只读，不修改任何数据）。

输出 `finetune/data/out/quality_review.json`，供人工撰写
`finetune/dataset-quality-report.md` 使用。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DATA_DIR = Path(__file__).resolve().parent
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

import atguigu.agent.harness.validator.validator  # noqa: F401,E402
from atguigu.agent.harness.rules.action import ACTION_CATALOG, ActionCode  # noqa: E402
from atguigu.agent.harness.rules.skill import SKILL_CATALOG  # noqa: E402
from atguigu.agent.harness.tools.catalog import TOOL_CATALOG  # noqa: E402
from atguigu.agent.harness.validator.action import validate_page_action  # noqa: E402
from atguigu.agent.harness.validator.answer import STATUS_CODE_MAP, validate_answer  # noqa: E402
from atguigu.agent.llm.output import AgentOutput  # noqa: E402
from atguigu.agent.llm.prompt import build_system_prompt  # noqa: E402
from atguigu.common.settings import get_settings  # noqa: E402
from finetune.data.taxonomy import REQUIRED_SLOTS, validate_labels  # noqa: E402

FINAL_DIR = DATA_DIR / "out" / "final"
EXPANSION_DIR = DATA_DIR / "out" / "expansion"
FIXTURE_DIR = DATA_DIR / "fixture"
OUT_PATH = DATA_DIR / "out" / "quality_review.json"

PUNCT_RE = re.compile(r"[\s　，。！？、,.!?;；:：\"'“”‘’（）()【】\[\]…—\-]+")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
RESOURCE_ID_RE = re.compile(r"\b(?:ORDER|PRODUCT)_\d+\b")
TOOLS = {tool.name: tool for tool in TOOL_CATALOG.get_agent_tools()}
TOOL_SCHEMAS = {
    item["function"]["name"]: item["function"]["parameters"]
    for item in json.loads((DATA_DIR / "out" / "tools.json").read_text(encoding="utf-8"))
    if item["function"]["name"] != "AgentOutput"
}
BUSINESS_TOOLS = {
    "search_products", "get_product", "list_orders", "get_order",
    "get_logistics", "list_after_sales", "search_knowledge",
}
ORDER_TOOLS = {"list_orders", "get_order", "get_logistics"}
TYPE_MAP = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict, "array": list}


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def fixture(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def normalize(text: str) -> str:
    return PUNCT_RE.sub("", text).lower()


def grams(text: str) -> set[str]:
    normalized = normalize(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[index:index + 3] for index in range(len(normalized) - 2)}


def jaccard(left: str, right: str) -> float:
    left_grams, right_grams = grams(left), grams(right)
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def user_text(sample: dict[str, Any]) -> str:
    return "\n".join(m["content"] for m in sample["messages"] if m["role"] == "user")


def assistant_turn_texts(sample: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for message in sample["messages"]:
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        function = message["tool_calls"][0]["function"]
        if function["name"] == "AgentOutput":
            texts.append(json.loads(function["arguments"]).get("text") or "")
    return texts


def outputs(sample: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for message in sample["messages"]:
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        function = message["tool_calls"][0]["function"]
        if function["name"] == "AgentOutput":
            result.append(json.loads(function["arguments"]))
    return result


def calls_by_turn(sample: dict[str, Any]) -> list[list[SimpleNamespace]]:
    result_by_id = {
        message["tool_call_id"]: message.get("content")
        for message in sample["messages"] if message["role"] == "tool"
    }
    turns: list[list[SimpleNamespace]] = []
    current: list[SimpleNamespace] = []
    for message in sample["messages"]:
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        call = message["tool_calls"][0]
        function = call["function"]
        if function["name"] == "AgentOutput":
            turns.append(current)
            current = []
            continue
        if function["name"] == "load_skill":
            continue
        raw = result_by_id.get(call["id"])
        try:
            result = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            result = {}
        if result.get("success") is True:
            current.append(SimpleNamespace(
                tool_name=function["name"],
                arguments=json.loads(function["arguments"]),
                result=result,
                success=True,
            ))
    return turns


def validate_arguments(name: str, arguments: dict[str, Any]) -> list[str]:
    schema = TOOL_SCHEMAS.get(name)
    if schema is None:
        return [f"未知工具 {name}"]
    errors: list[str] = []
    properties = schema.get("properties", {})
    for required in schema.get("required", []):
        if required not in arguments:
            errors.append(f"缺少参数 {required}")
    for key, value in arguments.items():
        if key not in properties:
            errors.append(f"未定义参数 {key}")
            continue
        expected = properties[key].get("type")
        if expected in TYPE_MAP and (value is None or not isinstance(value, TYPE_MAP[expected])):
            errors.append(f"参数 {key} 类型错误")
    return errors


def _add(store: dict[str, list[dict[str, Any]]], key: str, sample: dict[str, Any], detail: str) -> None:
    store[key].append({"sample_id": sample["sample_id"], "detail": detail})


def check_format(sample: dict[str, Any], split: str, prompt: str) -> list[str]:
    errors: list[str] = []
    sid = sample.get("sample_id", "?")
    required = {"sample_id", "messages", "supervision", "prompt_version", "pattern", "split", "data_origin"}
    for key in required:
        if key not in sample:
            errors.append(f"{sid}: 缺少字段 {key}")
    if sample.get("split") != split:
        errors.append(f"{sid}: split={sample.get('split')} 与文件 {split} 不一致")
    if sample.get("prompt_version") != get_settings().prompt_version:
        errors.append(f"{sid}: prompt_version 与当前部署不一致")
    messages = sample.get("messages")
    if not isinstance(messages, list) or not messages:
        return errors + [f"{sid}: messages 不是非空数组"]
    if messages[0].get("role") != "system":
        errors.append(f"{sid}: 首条消息不是 system")
    elif messages[0].get("content") != prompt:
        errors.append(f"{sid}: system prompt 与 build_system_prompt() 不一致")
    if messages[-1].get("role") != "assistant":
        errors.append(f"{sid}: 末条消息不是 assistant")
    previous_role = None
    for index, message in enumerate(messages):
        role = message.get("role")
        if role not in {"system", "user", "assistant", "tool"}:
            errors.append(f"{sid}: 第{index}条角色非法 {role}")
        if role == "user" and previous_role == "user":
            errors.append(f"{sid}: 连续两条 user 消息")
        if role == "system" and index != 0:
            errors.append(f"{sid}: 非首条 system 消息")
        if role == "assistant" and message.get("tool_calls"):
            for call in message["tool_calls"]:
                function = call.get("function", {})
                if not function.get("name"):
                    errors.append(f"{sid}: 工具调用缺少 name")
                if not isinstance(function.get("arguments"), str):
                    errors.append(f"{sid}: 工具参数不是字符串")
        if role == "tool" and not message.get("tool_call_id"):
            errors.append(f"{sid}: tool 消息缺少 tool_call_id")
        previous_role = role
    supervision = sample.get("supervision") or {}
    turn_labels = supervision.get("turns") or []
    parsed_outputs = outputs(sample)
    if len(turn_labels) != len(parsed_outputs):
        errors.append(f"{sid}: supervision.turns 与 AgentOutput 数量不一致")
    for key in ("intent", "slots", "conflicts", "reply_type"):
        if key not in supervision:
            errors.append(f"{sid}: supervision 缺少 {key}")
    return errors


def check_labels(sample: dict[str, Any], split: str) -> list[str]:
    errors: list[str] = []
    sid = sample["sample_id"]
    parsed_outputs = outputs(sample)
    supervision = sample["supervision"]
    if not parsed_outputs:
        return [f"{sid}: 没有 AgentOutput"]
    turn_actions = [output.get("page_action") for output in parsed_outputs]
    for index, turn in enumerate(supervision.get("turns") or []):
        turn_errors = validate_labels(
            turn.get("intent") or [], turn.get("slots") or {}, turn.get("reply_type") or "",
        )
        action = turn_actions[index] if index < len(turn_actions) else None
        if action and action.get("action_code") == "browse_orders":
            # 打开订单列表不需要具体 order_id，与 build_dataset 的例外保持一致
            turn_errors = [error for error in turn_errors if "缺少必需槽位" not in error]
        errors.extend(f"{sid}: turn{index + 1} {error}" for error in turn_errors)
    last = parsed_outputs[-1]
    for key in ("intent", "slots", "conflicts", "reply_type"):
        if last.get(key) != supervision.get(key):
            errors.append(f"{sid}: supervision.{key} 与最后的 AgentOutput 不一致")
    if supervision.get("reply_type") == "REQUEST_HANDOFF" and not last.get("handoff_summary"):
        errors.append(f"{sid}: REQUEST_HANDOFF 缺少 handoff_summary")

    users = [m["content"] for m in sample["messages"] if m["role"] == "user"]
    previous: dict[str, Any] = {}
    derived_order = sample.get("pattern") == "amount_order_lookup"
    for index, output in enumerate(parsed_outputs):
        slots = output.get("slots") or {}
        text = users[index] if index < len(users) else ""
        for key in ("order_id", "time", "address", "amount"):
            value = slots.get(key)
            if key == "order_id" and derived_order:
                # A8 金额查询的订单号来自工具结果，不是用户原话
                continue
            if value and value != previous.get(key) and value.replace(" ", "") not in text.replace(" ", ""):
                errors.append(f"{sid}: turn{index + 1} 用户话术未包含槽位 {key}={value}")
        issue = slots.get("issue_type")
        if issue and issue != previous.get("issue_type") and not (
                issue in text or len(set(issue) & set(text)) >= 2
        ):
            errors.append(f"{sid}: turn{index + 1} 用户话术未表达 issue_type={issue}")
        if output.get("reply_type") == "CLARIFY":
            missing = [
                key for key in ("order_id", "time", "address", "amount", "issue_type")
                if not slots.get(key)
            ]
            if not missing:
                errors.append(f"{sid}: turn{index + 1} CLARIFY 但五个槽位全满")
        previous = slots
    return errors


def check_business(sample: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    sid = sample["sample_id"]
    parsed_outputs = outputs(sample)
    turns = calls_by_turn(sample)
    for index, output in enumerate(parsed_outputs):
        calls = turns[index] if index < len(turns) else []
        text = output.get("text") or ""
        if output.get("reply_type") == "ANSWER":
            try:
                validate_answer(text, calls)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{sid}: turn{index + 1} validate_answer {exc}")
        if output.get("page_action"):
            try:
                validate_page_action(calls, SimpleNamespace(**output["page_action"]))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{sid}: turn{index + 1} validate_page_action {exc}")
        if output.get("page_action") and output["page_action"].get("action_code") not in {
            item.value for item in ActionCode
        }:
            errors.append(f"{sid}: turn{index + 1} 未知 page_action")
        if output.get("page_action") and output["page_action"].get("action_code"):
            code = ActionCode(output["page_action"]["action_code"])
            if ACTION_CATALOG.get_action_definition(code) is None:
                errors.append(f"{sid}: turn{index + 1} page_action 不在 catalog")
        if re.search(r"PRODUCT_[A-Z0-9]+", text):
            errors.append(f"{sid}: turn{index + 1} 暴露内部商品编号")
        if not output.get("page_action") and any(
                phrase in text for phrase in ("点击下方按钮", "点击下方", "下方按钮")):
            errors.append(f"{sid}: turn{index + 1} 无 page_action 但引导点击按钮")
        for phrase in ("上游服务", "TOOL_CALL_FAILED", "超时堆栈", "接口报错"):
            if phrase in text:
                errors.append(f"{sid}: turn{index + 1} 暴露技术细节 {phrase}")
        intent = set(output.get("intent") or [])
        business = [call.tool_name for call in calls]
        action_code = (output.get("page_action") or {}).get("action_code")
        is_final = index == len(parsed_outputs) - 1
        if is_final and output.get("reply_type") == "ANSWER":
            if "order" in intent and not (set(business) & ORDER_TOOLS) and action_code != "browse_orders":
                errors.append(f"{sid}: turn{index + 1} order intent 但无订单类工具")
            if "policy" in intent and "search_knowledge" not in business:
                errors.append(f"{sid}: turn{index + 1} policy intent 但未查知识库")
            if "refund" in intent and not output.get("page_action"):
                errors.append(f"{sid}: turn{index + 1} refund intent 但无售后入口")
            if "modify" in intent and not output.get("page_action"):
                errors.append(f"{sid}: turn{index + 1} modify intent 但无页面动作")
    return errors


def main() -> None:
    prompt = build_system_prompt()
    all_rows: list[tuple[str, dict[str, Any]]] = []
    for split in ("train", "val", "test"):
        for sample in load(FINAL_DIR / f"{split}.jsonl"):
            all_rows.append((split, sample))

    issues: dict[str, list[dict[str, Any]]] = defaultdict(list)
    format_errors: list[str] = []
    label_errors: list[str] = []
    business_errors: list[str] = []
    for split, sample in all_rows:
        format_errors.extend(check_format(sample, split, prompt))
        label_errors.extend(check_labels(sample, split))
        business_errors.extend(check_business(sample))
    for error in format_errors:
        issues["format"].append({"sample_id": error.split(":")[0], "detail": error})
    for error in label_errors:
        issues["labels"].append({"sample_id": error.split(":")[0], "detail": error})
    for error in business_errors:
        issues["business"].append({"sample_id": error.split(":")[0], "detail": error})

    # 重复：完全重复与 3-gram Jaccard
    signatures = [(split, sample["sample_id"], user_text(sample), normalize(user_text(sample)), grams(user_text(sample)))
                  for split, sample in all_rows]
    exact: dict[str, list[str]] = defaultdict(list)
    for split, sid, text, normalized, _ in signatures:
        exact[normalized].append(f"{split}:{sid}")
    exact_duplicates = [items for items in exact.values() if len(items) > 1]
    for items in exact_duplicates:
        for sid in items:
            issues["duplicates_exact"].append({"sample_id": sid, "detail": "完全重复：" + ",".join(items)})

    jaccard_hits: list[dict[str, Any]] = []
    high_similar: list[dict[str, Any]] = []
    # 只在同 split 内比较，避免把测试/训练同模板误报为重复
    by_split: dict[str, list[tuple[str, str, set[str]]]] = defaultdict(list)
    for split, sid, text, _, gram_set in signatures:
        by_split[split].append((sid, text, gram_set))
    for split, rows in by_split.items():
        for (sid_a, text_a, grams_a), (sid_b, text_b, grams_b) in combinations(rows, 2):
            if not grams_a or not grams_b:
                continue
            score = len(grams_a & grams_b) / len(grams_a | grams_b)
            if score >= 0.85:
                jaccard_hits.append({"sample_id": sid_a, "against": sid_b, "split": split, "score": round(score, 3)})
            elif score >= 0.70:
                high_similar.append({"sample_id": sid_a, "against": sid_b, "split": split, "score": round(score, 3)})
    for hit in jaccard_hits:
        issues["duplicates_jaccard"].append({
            "sample_id": hit["sample_id"],
            "detail": f"{hit['split']} 内与 {hit['against']} 相似度 {hit['score']}",
        })
    for hit in high_similar:
        issues["high_similar"].append({
            "sample_id": hit["sample_id"],
            "detail": f"{hit['split']} 内与 {hit['against']} 相似度 {hit['score']}",
        })

    # 同质化：pattern + intent + reply_type + slots 签名
    signature_groups: dict[tuple, list[str]] = defaultdict(list)
    for split, sample in all_rows:
        supervision = sample["supervision"]
        slots = supervision.get("slots") or {}
        slot_signature = tuple(sorted((k, v) for k, v in slots.items() if v))
        key = (
            sample.get("pattern"),
            tuple(sorted(set(supervision.get("intent") or []))),
            supervision.get("reply_type"),
            slot_signature,
        )
        signature_groups[key].append(sample["sample_id"])
    for key, ids in signature_groups.items():
        if len(ids) > 60:
            issues["homogeneous_signature"].append({
                "sample_id": ids[0],
                "detail": f"签名 {key} 共 {len(ids)} 条",
            })

    # 多样性统计
    def stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
        def action_count(sample: dict[str, Any]) -> Counter:
            counter: Counter = Counter()
            for output in outputs(sample):
                if output.get("page_action"):
                    counter[output["page_action"]["action_code"]] += 1
            return counter

        actions: Counter = Counter()
        tools: Counter = Counter()
        for sample in rows:
            actions.update(action_count(sample))
            for turn in calls_by_turn(sample):
                for call in turn:
                    tools[call.tool_name] += 1
        return {
            "samples": len(rows),
            "difficulty": dict(Counter(sample.get("difficulty", "unknown") for sample in rows)),
            "origin": dict(Counter(sample.get("data_origin", "unknown") for sample in rows)),
            "reply_types": dict(Counter(sample["supervision"]["reply_type"] for sample in rows)),
            "turns": dict(Counter(len(sample["supervision"]["turns"]) for sample in rows)),
            "intents": dict(Counter(i for sample in rows for i in sample["supervision"]["intent"])),
            "actions": dict(actions),
            "tools": dict(tools),
            "amount_samples": sum(1 for sample in rows if sample["supervision"]["slots"].get("amount")),
            "conflict_samples": sum(1 for sample in rows if sample["supervision"]["conflicts"]),
            "handoff_samples": sum(1 for sample in rows if sample["supervision"]["handoff_required"]),
        }

    train = [sample for split, sample in all_rows if split == "train"]
    val = [sample for split, sample in all_rows if split == "val"]
    test = [sample for split, sample in all_rows if split == "test"]

    summary = {
        "total": len(all_rows),
        "counts": {"train": len(train), "val": len(val), "test": len(test)},
        "format_errors": len(format_errors),
        "label_errors": len(label_errors),
        "business_errors": len(business_errors),
        "exact_duplicate_groups": len(exact_duplicates),
        "jaccard_duplicates": len(jaccard_hits),
        "high_similar_pairs": len(high_similar),
        "issues": {key: value for key, value in issues.items()},
        "stats": {"train": stats(train), "val": stats(val), "test": stats(test), "all": stats(train + val + test)},
    }
    OUT_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in {"issues", "stats"}}, ensure_ascii=False, indent=2))
    for key, items in summary["issues"].items():
        print(key, len(items))


if __name__ == "__main__":
    main()
