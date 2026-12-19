"""离线评测：在 fixture 模式下逐样本、逐轮跑真实 agent，并计算指标。

两种口径：
- `--mode raw`（默认）：直接调用 agent，绕过 Validator/Jev，测模型原生决策能力；
- `--mode executor`：走完整 AgentExecutor + Validator，测生产链路通过率。

用法（ai-service 根目录）：
    export PYTHONPATH=$PWD
    export AI_DATABASE_URL='postgresql+psycopg://.../ai_customer_service?sslmode=disable'
    python finetune/eval/run_eval.py --split test --limit 10 --label baseline-deepseek

说明：
- 默认 JEV_ENABLED=false、ECOMMERCE_MODE=fixture（见文件顶部的 env 设置）；
- 每轮都会在 agent_traces / agent_tool_calls 写入真实记录。
"""

from __future__ import annotations

import os

os.environ.setdefault("JEV_ENABLED", "false")
os.environ.setdefault("JEV_HANDOFF_ENABLED", "false")
os.environ.setdefault("ECOMMERCE_MODE", "fixture")

import argparse  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import jwt  # noqa: E402
from sqlalchemy import select  # noqa: E402

from atguigu.agent.agent import create_ai_agent  # noqa: E402
from atguigu.agent.harness.run.context import AgentRunContext, build_messages  # noqa: E402
from atguigu.agent.harness.run.executor import AgentExecutor  # noqa: E402
from atguigu.app.models.enums import AgentTraceStatus  # noqa: E402
from atguigu.app.models.models import AgentToolCall, AgentTrace  # noqa: E402
from atguigu.app.schemas import AgentRunRequest, CurrentUser  # noqa: E402
from atguigu.common.settings import get_settings  # noqa: E402
from atguigu.infrastructure.db import async_session_factory  # noqa: E402
from finetune.eval.metrics import MetricAccumulator  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
REPORT_DIR = OUT_DIR / "reports"
DATA_DIR = OUT_DIR.parents[0] / "data" / "out" / "final"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _user_texts(sample: dict[str, Any]) -> list[str]:
    return [message["content"] for message in sample["messages"] if message["role"] == "user"]


async def _tool_names(trace_id: str) -> list[str]:
    async with async_session_factory() as session:
        rows = (
            await session.scalars(
                select(AgentToolCall)
                .where(AgentToolCall.trace_id == trace_id)
                .order_by(AgentToolCall.created_at)
            )
        ).all()
    return [row.tool_name for row in rows if row.tool_name != "load_skill"]


def _dump_messages(messages: list[Any]) -> list[dict[str, Any]]:
    """把 LangChain 消息转成可 JSON 序列化的结构，用于诊断原始 tool_calls。"""
    dumped: list[dict[str, Any]] = []
    for message in messages:
        item: dict[str, Any] = {
            "type": getattr(message, "type", type(message).__name__),
            "content": getattr(message, "content", None),
        }
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls:
            item["tool_calls"] = [
                {
                    "id": call.get("id"),
                    "name": call.get("name"),
                    "args": call.get("args"),
                }
                for call in tool_calls
            ]
        tool_call_id = getattr(message, "tool_call_id", None)
        if tool_call_id:
            item["tool_call_id"] = tool_call_id
        dumped.append(item)
    return dumped


def _to_result_dict(structured: Any) -> dict[str, Any]:
    """把 AgentOutput 转成和 build_result 相近的结构，供指标计算。"""
    return {
        "reply_type": structured.reply_type,
        "text": structured.text,
        "page_action": structured.page_action.model_dump(mode="json") if structured.page_action else None,
        "decision": {
            "intent": [intent.value for intent in structured.intent],
            "slots": structured.slots.model_dump(mode="json"),
            "conflicts": [conflict.model_dump(mode="json") for conflict in structured.conflicts],
        },
    }


async def run_turn_raw(payload: AgentRunRequest, current_user: CurrentUser, agent) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    settings = get_settings()
    async with async_session_factory() as session:
        trace = AgentTrace(
            conversation_id=payload.conversation_id,
            status=AgentTraceStatus.RUNNING,
            model_name=settings.llm_model,
            prompt_version=settings.prompt_version,
        )
        session.add(trace)
        await session.commit()
        trace_id = trace.id

    start = time.perf_counter()
    result: dict[str, Any]
    status = AgentTraceStatus.COMPLETED
    raw_messages: list[dict[str, Any]] = []
    try:
        messages = build_messages(payload, None)
        context = AgentRunContext(
            access_token=current_user.access_token,
            user_id=current_user.user_id,
            trace_id=trace_id,
        )
        output = await agent.ainvoke({"messages": messages}, context=context)
        raw_messages = _dump_messages(output.get("messages", []))
        structured = output.get("structured_response")
        if structured is None:
            raise ValueError("模型没有返回 structured_response")
        result = _to_result_dict(structured)
    except Exception as exc:  # noqa: BLE001
        status = AgentTraceStatus.FAILED
        result = {"error": f"{type(exc).__name__}: {exc}"}
    latency_ms = int((time.perf_counter() - start) * 1000)

    async with async_session_factory() as session:
        record = await session.get(AgentTrace, trace_id)
        if record is not None:
            record.status = status
            record.result = result
            record.latency_ms = latency_ms
            await session.commit()

    tools = await _tool_names(trace_id)
    return result, tools, raw_messages


async def run_turn_executor(payload: AgentRunRequest, current_user: CurrentUser, agent) -> tuple[dict[str, Any], list[str], list[dict[str, Any]] | None]:
    async with async_session_factory() as session:
        result = await AgentExecutor(session, agent).start_run(payload, current_user)
    async with async_session_factory() as session:
        trace = await session.scalar(
            select(AgentTrace)
            .where(AgentTrace.conversation_id == payload.conversation_id)
            .order_by(AgentTrace.created_at.desc())
            .limit(1)
        )
    tools = await _tool_names(trace.id) if trace is not None else []
    return result, tools, None


async def run_sample(sample: dict[str, Any], user_id: str, agent, mode: str) -> list[dict[str, Any]]:
    settings = get_settings()
    access_token = jwt.encode(
        {"user_id": user_id, "role": "user"},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    current_user = CurrentUser(user_id=user_id, role="user", access_token=access_token)
    conversation_id = f"eval-{sample['sample_id']}"

    results: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    runner = run_turn_raw if mode == "raw" else run_turn_executor

    for index, (user_text, gold) in enumerate(zip(_user_texts(sample), sample["supervision"]["turns"])):
        payload = AgentRunRequest(
            conversation_id=conversation_id,
            messages=[{"role": "user", "content": {"text": user_text}}],
            history=history,
        )
        try:
            result, tools, raw_messages = await runner(payload, current_user, agent)
        except Exception as exc:  # noqa: BLE001
            results.append({"index": index, "gold": gold, "error": f"{type(exc).__name__}: {exc}"})
            break

        results.append({
            "index": index,
            "gold": gold,
            "result": result,
            "tools": tools,
            "raw_messages": raw_messages,
        })
        if "error" in result:
            break
        history.append({"role": "USER", "content": {"text": user_text}})
        history.append({"role": "ASSISTANT", "content": result})

    return results


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="test", choices=["train", "val", "test"])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--pattern", default=None)
    parser.add_argument("--label", default="eval")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--mode", default="raw", choices=["raw", "executor"])
    parser.add_argument("--tool-scope", default=None, choices=["static", "skill"],
                        help="覆盖 TOOL_SCOPE_MODE，用于对照训练/推理工具可见范围")
    parser.add_argument("--jev", default=None, choices=["on", "off"], help="覆盖 JEV_ENABLED")
    parser.add_argument("--jev-handoff", default=None, choices=["on", "off"], help="覆盖 JEV_HANDOFF_ENABLED")
    parser.add_argument("--dump-raw", action="store_true",
                        help="额外保存每轮模型的原始 messages/tool_calls，用于诊断工具调用")
    args = parser.parse_args()

    if args.tool_scope:
        os.environ["TOOL_SCOPE_MODE"] = args.tool_scope
    if args.jev:
        os.environ["JEV_ENABLED"] = "true" if args.jev == "on" else "false"
    if args.jev_handoff:
        os.environ["JEV_HANDOFF_ENABLED"] = "true" if args.jev_handoff == "on" else "false"
    get_settings.cache_clear()

    data_file = DATA_DIR / f"{args.split}.jsonl"
    samples = _load_jsonl(data_file)
    scenarios_path = DATA_DIR / "scenarios.json"
    scenarios = (
        {item["scenario_id"]: item for item in json.loads(scenarios_path.read_text(encoding="utf-8"))}
        if scenarios_path.exists() else {}
    )

    if args.pattern:
        samples = [sample for sample in samples if sample["pattern"] == args.pattern]
    if args.limit:
        samples = samples[: args.limit]

    agent = create_ai_agent()
    semaphore = asyncio.Semaphore(args.concurrency)
    accumulator = MetricAccumulator()
    failures: list[dict[str, str]] = []
    raw_turns: list[dict[str, Any]] = []

    async def evaluate(sample: dict[str, Any]) -> None:
        async with semaphore:
            user_id = (
                sample.get("user_id")
                or scenarios.get(sample["sample_id"], {}).get("user_id")
                or "USER_001"
            )
            try:
                turn_results = await run_sample(sample, user_id, agent, args.mode)
            except Exception as exc:  # noqa: BLE001
                failures.append({"sample_id": sample["sample_id"], "error": f"{type(exc).__name__}: {exc}"})
                return

        if args.dump_raw:
            for turn in turn_results:
                raw_turns.append({
                    "sample_id": sample["sample_id"],
                    "pattern": sample["pattern"],
                    "turn_index": turn.get("index"),
                    "gold": turn.get("gold"),
                    "result": turn.get("result"),
                    "tools": turn.get("tools"),
                    "raw_messages": turn.get("raw_messages"),
                })

        for turn in turn_results:
            gold = turn["gold"]
            meta = {"sample_id": sample["sample_id"], "turn_index": turn.get("index")}
            if "error" in turn:
                accumulator.add(sample["pattern"], gold, {}, [], "", error=turn["error"], meta=meta)
                failures.append({"sample_id": sample["sample_id"], "error": turn["error"]})
                continue
            result = turn["result"]
            if "error" in result:
                accumulator.add(sample["pattern"], gold, {}, [], "", error=result["error"], meta=meta)
                failures.append({"sample_id": sample["sample_id"], "error": result["error"]})
                continue
            accumulator.add(
                sample["pattern"],
                gold,
                result,
                turn["tools"],
                result.get("text", ""),
                meta=meta,
            )

    await asyncio.gather(*(evaluate(sample) for sample in samples))

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_label = re.sub(r"[^0-9a-zA-Z_.-]+", "-", args.label)
    report_path = REPORT_DIR / f"{safe_label}-{stamp}.json"
    settings = get_settings()
    report = {
        "label": args.label,
        "split": args.split,
        "mode": args.mode,
        "samples": len(samples),
        "config": {
            "llm_model": settings.llm_model,
            "tool_scope_mode": settings.tool_scope_mode,
            "jev_enabled": settings.jev_enabled,
            "jev_handoff_enabled": settings.jev_handoff_enabled,
        },
        "summary": accumulator.summary(),
        "failures": failures,
        "details": accumulator.details,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    if args.dump_raw:
        raw_path = REPORT_DIR / f"raw-{safe_label}-{stamp}.json"
        raw_path.write_text(
            json.dumps(raw_turns, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        print(f"raw -> {raw_path}")

    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"report -> {report_path}")
    if failures:
        print(f"failures: {len(failures)}")
        for failure in failures[:5]:
            print(" -", failure)


if __name__ == "__main__":
    if sys.platform == "win32":
        # psycopg async 不支持 Windows 默认的 ProactorEventLoop
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
