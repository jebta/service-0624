"""最终数据集格式与真实性审计。

检查：
1. 顶层字段、消息角色顺序、AgentOutput 结构；
2. 工具名/参数是否来自生产 catalog，页面动作是否在白名单；
3. 订单号/商品号/用户是否存在于 fixture；
4. 逐轮生产 validate_answer / validate_page_action；
5. supervision 与最后一条 AgentOutput 是否一致。
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DATA_DIR = Path(__file__).resolve().parent
AI_SERVICE_ROOT = DATA_DIR.parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

import atguigu.agent.harness.validator.validator  # noqa: F401,E402  解决循环导入
from atguigu.agent.harness.tools.catalog import TOOL_CATALOG  # noqa: E402
from atguigu.agent.harness.validator.action import validate_page_action  # noqa: E402
from atguigu.agent.harness.validator.answer import validate_answer  # noqa: E402
from atguigu.agent.harness.rules.action import ACTION_CATALOG, ActionCode  # noqa: E402
from atguigu.agent.llm.output import AgentOutput  # noqa: E402

FINAL_DIR = DATA_DIR / "out" / "final"
FIXTURE_DIR = DATA_DIR / "fixture"
TOOLS = {tool.name: tool for tool in TOOL_CATALOG.get_agent_tools()}
TOOL_SCHEMAS = {
    item["function"]["name"]: item["function"]["parameters"]
    for item in json.loads((DATA_DIR / "out" / "tools.json").read_text(encoding="utf-8"))
    if item["function"]["name"] != "AgentOutput"
}
TYPE_MAP = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict, "array": list}


def _validate_arguments(name: str, arguments: dict[str, Any]) -> list[str]:
    schema = TOOL_SCHEMAS.get(name)
    if schema is None:
        return [f"未知工具 {name}"]
    errors: list[str] = []
    properties = schema.get("properties", {})
    for required in schema.get("required", []):
        if required not in arguments:
            errors.append(f"工具 {name} 缺少参数 {required}")
    for key, value in arguments.items():
        if key not in properties:
            errors.append(f"工具 {name} 出现未定义参数 {key}")
            continue
        expected = properties[key].get("type")
        if expected in TYPE_MAP and (value is None or not isinstance(value, TYPE_MAP[expected])):
            errors.append(f"工具 {name} 参数 {key} 类型错误")
    return errors


def _load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _fixture(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _calls(messages: list[dict[str, Any]]) -> list[list[SimpleNamespace]]:
    """按轮次重建成功的业务工具调用，供生产 validator 使用。"""
    result_by_id = {
        message["tool_call_id"]: message.get("content")
        for message in messages if message["role"] == "tool"
    }
    turns: list[list[SimpleNamespace]] = []
    current: list[SimpleNamespace] = []
    for message in messages:
        if message["role"] == "assistant" and message.get("tool_calls"):
            function = message["tool_calls"][0]["function"]
            if function["name"] == "AgentOutput":
                turns.append(current)
                current = []
                continue
            if function["name"] == "load_skill":
                continue
            raw = result_by_id.get(message["tool_calls"][0]["id"])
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


def audit_sample(sample: dict[str, Any], orders: dict[str, dict], products: set[str],
                 users: set[str]) -> list[str]:
    sid = sample.get("sample_id", "?")
    errors: list[str] = []
    for key in ("sample_id", "messages", "supervision", "prompt_version", "pattern", "split"):
        if key not in sample:
            errors.append(f"{sid}: 缺少顶层字段 {key}")
    messages = sample.get("messages") or []
    if not messages or messages[0].get("role") != "system":
        errors.append(f"{sid}: 首条消息不是 system")
    if not messages or messages[-1].get("role") != "assistant":
        errors.append(f"{sid}: 末条消息不是 assistant")

    outputs: list[dict[str, Any]] = []
    result_by_id = {
        message["tool_call_id"]: message.get("content")
        for message in messages if message.get("role") == "tool"
    }
    for index, message in enumerate(messages):
        if message.get("role") == "assistant" and message.get("tool_calls"):
            call = message["tool_calls"][0]
            function = call["function"]
            name = function["name"]
            try:
                arguments = json.loads(function["arguments"])
            except json.JSONDecodeError:
                errors.append(f"{sid}: 第{index}条工具参数不是合法 JSON")
                continue
            if name == "AgentOutput":
                try:
                    AgentOutput.model_validate(arguments)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{sid}: AgentOutput 结构错误 {exc}")
                outputs.append(arguments)
                continue
            tool = TOOLS.get(name)
            if tool is None:
                errors.append(f"{sid}: 未知工具 {name}")
                continue
            errors.extend(f"{sid}: {message}" for message in _validate_arguments(name, arguments))
            raw_result = result_by_id.get(call["id"])
            try:
                tool_result = json.loads(raw_result) if raw_result else {}
            except json.JSONDecodeError:
                tool_result = {}
            for resource in ("order_id", "product_id"):
                value = arguments.get(resource)
                if not value:
                    continue
                # 订单不存在/商品不存在是 A2 工具失败的合法测试场景
                if tool_result.get("success") is False:
                    continue
                if resource == "order_id" and value not in orders:
                    errors.append(f"{sid}: 不存在的订单号 {value}")
                if resource == "product_id" and value not in products:
                    errors.append(f"{sid}: 不存在的商品号 {value}")
        elif message.get("role") == "tool":
            if not message.get("tool_call_id"):
                errors.append(f"{sid}: tool 消息缺少 tool_call_id")

    supervision = sample.get("supervision") or {}
    if not outputs:
        errors.append(f"{sid}: 没有 AgentOutput")
        return errors
    last = outputs[-1]
    for key in ("intent", "slots", "conflicts", "reply_type"):
        if last.get(key) != supervision.get(key):
            errors.append(f"{sid}: supervision.{key} 与最后的 AgentOutput 不一致")
    user_id = sample.get("user_id")
    if user_id and user_id not in users:
        errors.append(f"{sid}: 不存在的用户 {user_id}")

    for turn_index, output in enumerate(outputs):
        action = output.get("page_action")
        if action:
            code = action.get("action_code")
            if code not in {item.value for item in ActionCode}:
                errors.append(f"{sid}: 未知 page_action {code}")
            elif ACTION_CATALOG.get_action_definition(ActionCode(code)) is None:
                errors.append(f"{sid}: page_action 不在 catalog {code}")

    calls_by_turn = _calls(messages)
    for turn_index, output in enumerate(outputs):
        calls = calls_by_turn[turn_index] if turn_index < len(calls_by_turn) else []
        if output.get("reply_type") == "ANSWER":
            try:
                validate_answer(output.get("text", ""), calls)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{sid}: turn{turn_index + 1} validate_answer {exc}")
        if output.get("page_action"):
            try:
                validate_page_action(calls, SimpleNamespace(**output["page_action"]))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{sid}: turn{turn_index + 1} validate_page_action {exc}")
    return errors


def main() -> None:
    orders = {item["id"]: item for item in _fixture("orders.json")}
    products = {item["id"] for item in _fixture("products.json")}
    users = {item["id"] for item in _fixture("users.json")}
    summary: dict[str, Any] = {}
    total_errors = 0
    for split in ("train", "val", "test"):
        samples = _load(FINAL_DIR / f"{split}.jsonl")
        errors: list[str] = []
        for sample in samples:
            errors.extend(audit_sample(sample, orders, products, users))
        total_errors += len(errors)
        summary[split] = {
            "samples": len(samples),
            "errors": len(errors),
            "error_samples": errors[:20],
            "origins": dict(Counter(sample.get("data_origin", "unknown") for sample in samples)),
        }
    summary["total_errors"] = total_errors
    (FINAL_DIR / "audit_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
