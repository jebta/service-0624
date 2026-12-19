"""用单个强模型为每条场景生成用户话术和客服话术。

输入是 `scenarios.json` + `plans.json`；标签和工具调用由 planner 固定，模型只负责
把「用户怎么说」和「客服怎么答」写得自然、符合决策，不允许改动意图/槽位/工具。

输出：
    finetune/data/out/dialogues/{scenario_id}.json
    finetune/data/out/dialogues.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
from pathlib import Path
from typing import Any

import httpx

from finetune.data.scenarios import select_preview

import atguigu.agent.harness.validator.validator  # noqa: E402,F401  解决循环导入
from atguigu.agent.harness.validator.answer import (  # noqa: E402
    NUMBER_RE,
    RESOURCE_ID_RE,
    STATUS_CODE_MAP,
)
from atguigu.common.utils import normalized_resource_id  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent
OUT_DIR = DATA_DIR / "out"
DIALOGUE_DIR = OUT_DIR / "dialogues"

SYSTEM_PROMPT = """你是电商客服训练数据的标注员。给定一条已经确定好决策的对话计划，你需要写出：
1. 每一轮用户说的话（user_utterances）；
2. 每一轮客服最终展示给用户的话（assistant_texts）。

必须严格遵守：
- 用户话术要口语化、简短，可以有省略和指代，但不得添加计划之外的新事实（订单号、金额、地址等）。
- 第一轮用户话术不得包含「本轮缺失的槽位」，缺失信息只在后续轮次由用户补充。
- 客服话术必须与该轮 reply_type 一致：CLARIFY 只做必要澄清并点名缺失信息；ANSWER 基于工具返回作答；REQUEST_HANDOFF 说明正在转人工；DECLINE 礼貌拒绝或说明暂时无法处理。
- 不要向用户暴露上游服务、工具名、TOOL_CALL_FAILED、超时堆栈等技术细节；用「系统暂时无法查询」「服务繁忙」这类用户能理解的说法。
- 客服不得声称已经完成取消、修改地址、退款等写操作，只能引导用户去页面操作。
- 用户话术必须原样包含该轮 slots 中非空的 order_id、time、address、amount 取值；issue_type 可以用同义说法，但不得改变含义。
- 不要把结构化的 intent/slots 原样写进客服话术，用自然语言表达；不要输出 `PRODUCT_` 开头的内部商品编号，用商品名代替。
- 不要编造工具返回里没有的订单状态、金额或物流信息。
- 禁止出现工具返回中没有的数字、金额、件数、订单号、状态；不要自行汇总「共 N 件商品」或「合计 N 元」，除非该汇总值原样出现在工具返回里。
- 不要使用「已为您打开…页面」这类表述；写操作只能说「点击下方按钮进入页面」。
- 只有本轮输出带 page_action 时，才可以引导用户「点击下方按钮」；没有 page_action 时不得让用户点击不存在的按钮。
- 转人工话术要自然多样，结合用户情绪和已确认信息回应，避免每条都用「正在为您转接人工客服，请稍等」。
- 多意图场景：先用工具结果回答已经能回答的部分，再针对缺失信息澄清；不得只复述用户问题或只问「您是想……吗」。
- 涉及时间冲突时，不要声称系统记录与用户的相对时间（如「上周」「昨天」）一致；只能引用工具返回的具体日期，或请用户确认。
- 涉及金额冲突时，不要替用户判断哪一方正确，记录差异并按决策转人工。
- 如果本轮调用了 get_logistics 且返回了 latest_event，客服话术必须把这个最新物流进展说出来。
- 本轮没有调用订单/物流类业务工具时，客服话术不得提及订单状态（已发货、已签收、运输中等）或订单金额。
- 如果场景备注给出固定用户话术，user_utterances 必须逐字复制，不得改写。
- 每轮话术 1-4 句，中文。

只输出 JSON，格式：
{"user_utterances": ["..."], "assistant_texts": ["..."]}
两个数组长度都必须等于轮次数。"""


def _read_env(name: str) -> str:
    value = os.environ.get(name)
    if value:
        return value
    env_path = DATA_DIR.parents[1] / ".env"
    match = re.search(rf"^{name}=(.+)$", env_path.read_text(encoding="utf-8"), re.M)
    if not match:
        raise RuntimeError(f"缺少环境变量 {name}")
    return match.group(1).strip()


def _summarize_result(step: dict[str, Any]) -> str:
    if step.get("result_text"):
        return step["result_text"]
    result = step.get("result") or {}
    data = result.get("data")
    if isinstance(data, list):
        data = data[:3]
    return json.dumps(
        {"success": result.get("success"), "message": result.get("message"), "data": data},
        ensure_ascii=False,
    )[:700]


def _plan_prompt(spec: dict[str, Any], plan: dict[str, Any]) -> str:
    lines = [
        f"场景模式：{spec['pattern']}",
        f"用户情绪：{spec['emotion']}",
        f"轮次数：{len(plan['turns'])}",
        f"黄金意图：{spec['gold_intents']}",
    ]
    if len(plan["turns"]) == 1:
        # 多轮场景不暴露「最终槽位」，避免模型把后续轮次的订单号提前写进早期话术
        lines.append(f"最终槽位：{json.dumps(spec['gold_slots'], ensure_ascii=False)}")
    if spec.get("product_query"):
        lines.append(f"用户想找的商品关键词：{spec['product_query']}")
    if spec.get("notes"):
        lines.append(f"场景备注：{spec['notes']}")
    if spec.get("generation_notes"):
        lines.append(f"生成要求：{spec['generation_notes']}")
    if spec.get("conflicts"):
        lines.append(
            "冲突信息（每个冲突值都必须原样出现在某一轮用户话术中）："
            f"{json.dumps(spec['conflicts'], ensure_ascii=False)}"
        )
    if spec.get("fixed_user_utterances"):
        lines.append("用户话术已固定，必须逐字使用以下内容（不得改写）：")
        for index, text in enumerate(spec["fixed_user_utterances"], start=1):
            lines.append(f"  第 {index} 轮：{text}")

    for index, turn in enumerate(plan["turns"], start=1):
        output = turn["output"]
        lines.append(f"\n第 {index} 轮：")
        lines.append(f"- 回复类型：{output['reply_type']}")
        lines.append(f"- intent：{output['intent']}")
        lines.append(f"- 本轮可用槽位：{json.dumps(output['slots'], ensure_ascii=False)}")
        if output.get("page_action"):
            lines.append(f"- 页面动作：{json.dumps(output['page_action'], ensure_ascii=False)}")
        if output.get("handoff_summary"):
            lines.append(f"- 转人工摘要：{output['handoff_summary']}")
        if turn["tools"]:
            lines.append("- 工具调用与结果：")
            for step in turn["tools"]:
                lines.append(f"  · {step['name']}{json.dumps(step['arguments'], ensure_ascii=False)} -> {_summarize_result(step)}")
        else:
            lines.append("- 本轮不调用工具")

    if len(plan["turns"]) > 1:
        first_missing = [
            key for key, value in plan["turns"][0]["output"]["slots"].items() if value in (None, "")
        ]
        if first_missing:
            lines.append(f"\n第一轮用户话术不得包含这些槽位：{first_missing}")

    return "\n".join(lines)


async def _call_model(client: httpx.AsyncClient, prompt: str, *, temperature: float) -> dict[str, Any]:
    payload = {
        "model": os.environ.get("DATA_GEN_MODEL", "deepseek-chat"),
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
    }
    response = await client.post("/chat/completions", json=payload)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def _contains(text: str, value: str) -> bool:
    """忽略空格做包含判断，避免「11 月初」和「11月初」这类差异。"""
    return value.replace(" ", "") in text.replace(" ", "")


BUSINESS_TOOLS = {
    "search_products", "get_product", "list_orders", "get_order",
    "get_logistics", "list_after_sales",
}
ISSUE_KEYWORDS = ("未收到货", "质量问题", "发错货", "少件", "不喜欢", "商品与描述不符")


def _collect_evidence(turn: dict[str, Any]) -> tuple[set[str], set[float]]:
    """从本轮业务工具的入参和返回 data 里收集事实证据，复刻 validator 的口径。"""
    evidence_text: set[str] = set()
    evidence_number: set[float] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            evidence_text.add(value)
        elif isinstance(value, (int, float)):
            evidence_number.add(float(value))

    for step in turn["tools"]:
        if step["name"] not in BUSINESS_TOOLS:
            continue
        walk(step["arguments"])
        walk((step.get("result") or {}).get("data"))
    return evidence_text, evidence_number


def _fact_errors(text: str, turn: dict[str, Any]) -> list[str]:
    """检查客服话术里的订单号/数字/状态是否有本轮工具结果支撑。"""
    if not any(step["name"] in BUSINESS_TOOLS for step in turn["tools"]):
        # 纯知识/寒暄轮，validator 不做事实校验
        return []

    evidence_text, evidence_number = _collect_evidence(turn)
    evidence_lower = {value.lower() for value in evidence_text}
    errors: list[str] = []

    for resource_id in set(RESOURCE_ID_RE.findall(text)):
        if normalized_resource_id(resource_id) not in evidence_text:
            errors.append(f"未经验证的编号 {resource_id}")
    for number in set(NUMBER_RE.findall(text)):
        if float(number) not in evidence_number:
            errors.append(f"未经验证的数字 {number}")
    for label, code in STATUS_CODE_MAP.items():
        if (label in text or code in text) and code not in evidence_lower:
            errors.append(f"未经验证的状态 {code}")
    return errors


def _validate_dialogue(plan: dict[str, Any], users: list[str], assistants: list[str]) -> str:
    """检查生成话术与固定标签是否自洽，返回错误描述；空串表示通过。"""
    errors: list[str] = []
    banned = (
        "已为您取消", "已经为您取消", "已为您退款", "已经为您退款",
        "已为您修改", "已经为您修改", "已为您打开", "已经为您打开",
    )
    previous_slots: dict[str, Any] = {}
    derived_slots = set(plan.get("derived_slots") or [])
    issue_conflict_values = {
        value
        for turn in plan["turns"]
        for conflict in (turn["output"].get("conflicts") or [])
        if conflict["field"] == "issue_type"
        for value in conflict["values"]
    }

    for index, (turn, utterance) in enumerate(zip(plan["turns"], users), start=1):
        slots = turn["output"]["slots"]
        for key in ("order_id", "time", "address", "amount"):
            value = slots.get(key)
            # 只要求「本轮新引入的槽位」出现在用户话术里；工具推导槽位除外
            if key in derived_slots:
                continue
            if value and value != previous_slots.get(key) and not _contains(utterance, value):
                errors.append(f"第{index}轮用户话术缺少槽位 {key}={value}")
        issue_type = slots.get("issue_type")
        if issue_type and issue_type != previous_slots.get("issue_type") and not (
                _contains(utterance, issue_type) or len(set(issue_type) & set(utterance)) >= 2
        ):
            errors.append(f"第{index}轮用户话术没有表达问题类型 {issue_type}")
        if issue_type:
            # 一轮里只允许一个主要问题类型；问题类型冲突场景允许冲突值同时出现
            for other in ISSUE_KEYWORDS:
                if other != issue_type and other in utterance and other not in issue_conflict_values:
                    errors.append(f"第{index}轮用户话术同时出现两个问题类型：{issue_type} / {other}")
        previous_slots = slots

        # 只有 ANSWER 会走生产 validate_answer；CLARIFY/DECLINE/HANDOFF 不做事实校验
        if turn["output"]["reply_type"] == "ANSWER":
            fact_errors = _fact_errors(assistants[index - 1], turn)
            if fact_errors:
                errors.append(f"第{index}轮客服话术缺少工具支撑：{'、'.join(fact_errors)}")

        # 没有 page_action 时，不得引导用户点击不存在的按钮
        if not turn["output"].get("page_action"):
            if any(phrase in assistants[index - 1] for phrase in ("点击下方按钮", "点击下方", "下方按钮")):
                errors.append(f"第{index}轮没有 page_action，但话术引导用户点击下方按钮")

        # 本轮没有任何业务工具时，不得凭空提及订单状态（政策/寒暄轮常见）
        has_business_tool = any(step["name"] in BUSINESS_TOOLS for step in turn["tools"])
        if not has_business_tool:
            for label, code in STATUS_CODE_MAP.items():
                if label in assistants[index - 1] or code in assistants[index - 1]:
                    errors.append(f"第{index}轮没有业务工具，但话术出现订单状态「{label}」")
                    break

        # 不向用户暴露技术细节或内部商品编号
        for phrase in ("上游服务", "TOOL_CALL_FAILED", "超时堆栈", "接口报错"):
            if phrase in assistants[index - 1]:
                errors.append(f"第{index}轮话术暴露了技术细节「{phrase}」")
        if re.search(r"PRODUCT_[A-Z0-9]+", assistants[index - 1]):
            errors.append(f"第{index}轮话术输出了内部商品编号")

        # 多意图场景：物流工具已返回最新进展时，话术必须回答，而不是只复述用户问题
        for step in turn["tools"]:
            if step["name"] == "get_logistics":
                event = ((step.get("result") or {}).get("data") or {}).get("latest_event")
                if event and not _contains(assistants[index - 1], event):
                    errors.append(f"第{index}轮物流已返回「{event}」，但客服话术没有回答物流")

    write_intent = any(
        intent in {"refund", "modify"}
        for turn in plan["turns"]
        for intent in turn["output"]["intent"]
    )
    if write_intent:
        for text in assistants:
            if any(phrase in text for phrase in banned):
                errors.append("客服话术出现「已完成写操作」的错误承诺")

    checked_conflicts: set[str] = set()
    for turn in plan["turns"]:
        for conflict in turn["output"].get("conflicts") or []:
            for value in conflict["values"]:
                if value in checked_conflicts:
                    continue
                checked_conflicts.add(value)
                if conflict["field"] == "issue_type":
                    # issue_type 允许同义表达（如「没收到」对应「未收到货」）
                    grounded = any(
                        _contains(utterance, value) or len(set(value) & set(utterance)) >= 2
                        for utterance in users
                    )
                else:
                    grounded = any(_contains(utterance, value) for utterance in users)
                if not grounded:
                    errors.append(f"冲突值没有出现在任何用户话术中：{value}")

    return "；".join(errors)


async def generate_one(
        client: httpx.AsyncClient,
        spec: dict[str, Any],
        plan: dict[str, Any],
        semaphore: asyncio.Semaphore,
) -> dict[str, Any]:
    prompt = _plan_prompt(spec, plan)
    expected = len(plan["turns"])
    last_error = ""

    for attempt in range(3):
        async with semaphore:
            try:
                data = await _call_model(client, prompt, temperature=0.8 + attempt * 0.05)
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {exc}"
                await asyncio.sleep(1.5 * (attempt + 1))
                continue

        users = data.get("user_utterances") or []
        assistants = data.get("assistant_texts") or []
        fixed_users = spec.get("fixed_user_utterances")
        if fixed_users and len(fixed_users) == expected:
            users = list(fixed_users)
        if len(users) == expected and len(assistants) == expected and all(
                isinstance(item, str) and item.strip() for item in users + assistants
        ):
            validation_error = _validate_dialogue(plan, users, assistants)
            if not validation_error:
                return {
                    "scenario_id": spec["scenario_id"],
                    "model": os.environ.get("DATA_GEN_MODEL", "deepseek-chat"),
                    "user_utterances": users,
                    "assistant_texts": assistants,
                }
            last_error = validation_error
            prompt = prompt + f"\n\n上一次输出不合格：{validation_error}。请修正后重新输出合法 JSON。"
            continue

        last_error = f"返回数量不匹配：users={len(users)} assistants={len(assistants)} expected={expected}"
        prompt = prompt + f"\n\n上一次输出不合格：{last_error}。请重新输出合法 JSON。"

    raise RuntimeError(f"{spec['scenario_id']} 生成失败：{last_error}")


async def run(limit: int | None, concurrency: int, resume: bool) -> None:
    specs = json.loads((OUT_DIR / "scenarios.json").read_text(encoding="utf-8"))
    plans = {item["scenario_id"]: item for item in json.loads((OUT_DIR / "plans.json").read_text(encoding="utf-8"))}

    if limit:
        specs = select_preview(specs, limit)

    DIALOGUE_DIR.mkdir(parents=True, exist_ok=True)
    cached: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for spec in specs:
        path = DIALOGUE_DIR / f"{spec['scenario_id']}.json"
        if resume and path.exists():
            cached.append(json.loads(path.read_text(encoding="utf-8")))
        else:
            pending.append(spec)

    api_key = _read_env("LLM_API_KEY")
    base_url = _read_env("LLM_BASE_URL").rstrip("/")
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=180,
    ) as client:
        results = await asyncio.gather(
            *[generate_one(client, spec, plans[spec["scenario_id"]], semaphore) for spec in pending],
            return_exceptions=True,
        )

    dialogues: list[dict[str, Any]] = list(cached)
    failures: list[dict[str, str]] = []
    for spec, result in zip(pending, results):
        if isinstance(result, Exception):
            failures.append({"scenario_id": spec["scenario_id"], "error": str(result)})
            continue
        dialogues.append(result)
        (DIALOGUE_DIR / f"{spec['scenario_id']}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    (OUT_DIR / "dialogues.json").write_text(
        json.dumps(dialogues, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "dialogue_failures.json").write_text(
        json.dumps(failures, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"generated {len(dialogues)} dialogues, {len(failures)} failures")
    if failures:
        print(json.dumps(failures[:5], ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--resume", action="store_true", help="跳过已生成且通过校验的样本")
    args = parser.parse_args()
    asyncio.run(run(args.limit, args.concurrency, args.resume))


if __name__ == "__main__":
    main()
