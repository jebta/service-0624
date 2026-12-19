"""扩展数据生成入口（按批次调度）。

用法（ai-service 根目录，PYTHONPATH=.）：
    python -m finetune.data.expansion.build_expansion --batch 1
    python -m finetune.data.expansion.build_expansion --batch 2

产物写入 `finetune/data/out/expansion/batchNN/`，原始 500 条文件只读。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

import atguigu.agent.harness.validator.validator  # noqa: F401  解决循环导入
from atguigu.agent.harness.validator.action import validate_page_action  # noqa: E402
from atguigu.agent.harness.validator.answer import validate_answer  # noqa: E402
from finetune.data.build_dataset import build_sample, validate_sample  # noqa: E402
from finetune.data.expansion.plans import build_plan as build_plan_batch1  # noqa: E402
from finetune.data.expansion.plans_batch2 import build_plan as build_plan_batch2  # noqa: E402
from finetune.data.expansion.plans_batch3 import build_plan as build_plan_batch3  # noqa: E402
from finetune.data.expansion.plans_batch4 import build_plan as build_plan_batch4  # noqa: E402
from finetune.data.expansion.plans_batch5 import build_plan as build_plan_batch5  # noqa: E402
from finetune.data.expansion.plans_batch6 import build_plan as build_plan_batch6  # noqa: E402
from finetune.data.expansion.plans_batch7 import build_plan as build_plan_batch7  # noqa: E402
from finetune.data.expansion.plans_batch8 import build_plan as build_plan_batch8  # noqa: E402
from finetune.data.expansion.plans_batch9 import build_plan as build_plan_batch9  # noqa: E402
from finetune.data.expansion.plans_batch10 import build_plan as build_plan_batch10  # noqa: E402
from finetune.data.expansion.plans_batch11 import build_plan as build_plan_batch11  # noqa: E402
from finetune.data.expansion.plans_batch12 import build_plan as build_plan_batch12  # noqa: E402
from finetune.data.expansion.plans_batch13 import build_plan as build_plan_batch13  # noqa: E402
from finetune.data.expansion.plans_batch14 import build_plan as build_plan_batch14  # noqa: E402
from finetune.data.expansion.plans_batch15 import build_plan as build_plan_batch15  # noqa: E402
from finetune.data.expansion.plans_batch16 import build_plan as build_plan_batch16  # noqa: E402
from finetune.data.expansion.plans_batch17 import build_plan as build_plan_batch17  # noqa: E402
from finetune.data.expansion.plans_batch18 import build_plan as build_plan_batch18  # noqa: E402
from finetune.data.expansion.plans_real import build_plan as build_plan_real  # noqa: E402
from finetune.data.expansion.plans_test import build_plan as build_plan_test  # noqa: E402
from finetune.data.expansion.plans_test_extra import build_plan as build_plan_test_extra  # noqa: E402
from finetune.data.expansion.specs import build_batch1, summarize  # noqa: E402
from finetune.data.expansion.specs_batch2 import build_batch2  # noqa: E402
from finetune.data.expansion.specs_batch3 import build_batch3  # noqa: E402
from finetune.data.expansion.specs_batch4 import build_batch4  # noqa: E402
from finetune.data.expansion.specs_batch5 import build_batch5  # noqa: E402
from finetune.data.expansion.specs_batch6 import build_batch6  # noqa: E402
from finetune.data.expansion.specs_batch7 import build_batch7  # noqa: E402
from finetune.data.expansion.specs_batch8 import build_batch8  # noqa: E402
from finetune.data.expansion.specs_batch9 import build_batch9  # noqa: E402
from finetune.data.expansion.specs_batch10 import build_batch10  # noqa: E402
from finetune.data.expansion.specs_batch11 import build_batch11  # noqa: E402
from finetune.data.expansion.specs_batch12 import build_batch12  # noqa: E402
from finetune.data.expansion.specs_batch13 import build_batch13  # noqa: E402
from finetune.data.expansion.specs_batch14 import build_batch14  # noqa: E402
from finetune.data.expansion.specs_batch15 import build_batch15  # noqa: E402
from finetune.data.expansion.specs_batch16 import build_batch16  # noqa: E402
from finetune.data.expansion.specs_batch17 import build_batch17  # noqa: E402
from finetune.data.expansion.specs_batch18 import build_batch18  # noqa: E402
from finetune.data.expansion.specs_real import build_batch22  # noqa: E402
from finetune.data.expansion.specs_test import (  # noqa: E402
    build_test19,
    build_test20,
    build_test21,
)
from finetune.data.expansion.specs_test_extra import build_test23  # noqa: E402
from finetune.data.generate_dialogue import _read_env, generate_one  # noqa: E402

BATCH_REGISTRY = {
    1: (build_batch1, build_plan_batch1),
    2: (build_batch2, build_plan_batch2),
    3: (build_batch3, build_plan_batch3),
    4: (build_batch4, build_plan_batch4),
    5: (build_batch5, build_plan_batch5),
    6: (build_batch6, build_plan_batch6),
    7: (build_batch7, build_plan_batch7),
    8: (build_batch8, build_plan_batch8),
    9: (build_batch9, build_plan_batch9),
    10: (build_batch10, build_plan_batch10),
    11: (build_batch11, build_plan_batch11),
    12: (build_batch12, build_plan_batch12),
    13: (build_batch13, build_plan_batch13),
    14: (build_batch14, build_plan_batch14),
    15: (build_batch15, build_plan_batch15),
    16: (build_batch16, build_plan_batch16),
    17: (build_batch17, build_plan_batch17),
    18: (build_batch18, build_plan_batch18),
    22: (build_batch22, build_plan_real),
}

TEST_REGISTRY = {
    19: (build_test19, build_plan_test),
    20: (build_test20, build_plan_test),
    21: (build_test21, build_plan_test),
    23: (build_test23, build_plan_test_extra),
}

DATA_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = DATA_DIR / "out"
ORIGINAL_DATASET = OUT_DIR / "all.jsonl"
PUNCT_RE = re.compile(r"[\s　，。！？、,.!?;；:：\"'“”‘’（）()【】\[\]…—\-]+")
VARIATION_HINTS = [
    "换一种更口语、更短的说法，不要复用常见模板句",
    "换一种带情绪的说法，句式和用词都要与上一条明显不同",
    "换一种更委婉或更直接的说法，禁止只替换同义词",
    "换一种生活化的表达，加入具体细节但不得新增订单/金额事实",
]


# ---------- 去重 ----------

def _normalize(text: str) -> str:
    return PUNCT_RE.sub("", text).lower()


def _grams(text: str) -> set[str]:
    normalized = _normalize(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[index:index + 3] for index in range(len(normalized) - 2)}


def _jaccard(left: str, right: str) -> float:
    left_grams, right_grams = _grams(left), _grams(right)
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def _user_text(sample: dict[str, Any]) -> str:
    return "\n".join(message["content"] for message in sample["messages"] if message["role"] == "user")


def _load_original_signatures() -> list[dict[str, str]]:
    if not ORIGINAL_DATASET.exists():
        return []
    signatures: list[dict[str, str]] = []
    with ORIGINAL_DATASET.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            sample = json.loads(line)
            signatures.append({"sample_id": sample["sample_id"], "text": _user_text(sample)})
    return signatures


def _load_existing_signatures(exclude: Path) -> list[dict[str, str]]:
    """加载原始数据和其他已完成批次，避免跨批次重复。"""
    signatures = _load_original_signatures()
    for pattern in ("batch*/batch*.jsonl", "test/test*.jsonl"):
        for path in sorted((OUT_DIR / "expansion").glob(pattern)):
            if path.resolve() == exclude.resolve():
                continue
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    sample = json.loads(line)
                    signatures.append({"sample_id": sample["sample_id"], "text": _user_text(sample)})
    return signatures


def _find_duplicate(text: str, pool: list[dict[str, str]]) -> dict[str, str] | None:
    normalized = _normalize(text)
    for item in pool:
        if normalized == _normalize(item["text"]):
            return {"reason": "exact", "against": item["sample_id"]}
        if _jaccard(text, item["text"]) >= 0.85:
            return {"reason": "jaccard", "against": item["sample_id"]}
    return None


# ---------- 生产校验 ----------

def _successful_calls(turn: dict[str, Any]) -> list[SimpleNamespace]:
    calls: list[SimpleNamespace] = []
    for step in turn["tools"]:
        if step["name"] == "load_skill":
            continue
        result = step.get("result") or {}
        if result.get("success") is True:
            calls.append(SimpleNamespace(
                tool_name=step["name"],
                arguments=step["arguments"],
                result=result,
                success=True,
            ))
    return calls


def _production_errors(plan: dict[str, Any], dialogue: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for index, turn in enumerate(plan["turns"]):
        output = turn["output"]
        calls = _successful_calls(turn)
        if output["reply_type"] == "ANSWER":
            try:
                validate_answer(dialogue["assistant_texts"][index], calls)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"turn{index + 1} validate_answer: {exc}")
        if output.get("page_action"):
            try:
                validate_page_action(calls, SimpleNamespace(**output["page_action"]))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"turn{index + 1} validate_page_action: {exc}")
    return errors


# ---------- 生成 ----------

def _split(sample_id: str) -> str:
    bucket = int(hashlib.md5(sample_id.encode()).hexdigest(), 16) % 100
    return "train" if bucket < 90 else "val"


def _decorate(sample: dict[str, Any], spec: dict[str, Any], *, test: bool = False) -> dict[str, Any]:
    sample["split"] = "test" if test else _split(sample["sample_id"])
    sample["category"] = spec["category"]
    sample["subtype"] = spec["subtype"]
    sample["difficulty"] = spec["difficulty"]
    sample["source"] = spec["source"]
    sample["data_origin"] = spec.get("data_origin", "synthetic")
    if spec.get("reference"):
        sample["reference"] = spec["reference"]
    return sample


async def _generate_one_safe(
        client: httpx.AsyncClient,
        spec: dict[str, Any],
        plan: dict[str, Any],
        semaphore: asyncio.Semaphore,
        cache_path: Path | None = None,
) -> dict[str, Any]:
    if cache_path is not None and cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    last_error: Exception | None = None
    for _ in range(2):
        try:
            result = await generate_one(client, spec, plan, semaphore)
            if cache_path is not None:
                cache_path.write_text(
                    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            return result
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            await asyncio.sleep(1.0)
    assert last_error is not None
    raise last_error


async def _generate_batch(batch: int, concurrency: int, *, test: bool = False) -> None:
    registry = TEST_REGISTRY if test else BATCH_REGISTRY
    if batch not in registry:
        raise ValueError(f"unknown batch: {batch}")
    builder, planner = registry[batch]
    split_name = "test" if test else f"batch{batch:02d}"
    batch_dir = OUT_DIR / "expansion" / split_name
    output_path = batch_dir / (f"test{batch:02d}.jsonl" if test else f"batch{batch:02d}.jsonl")
    dialogue_dir = batch_dir / "dialogues"
    dialogue_dir.mkdir(parents=True, exist_ok=True)

    specs = builder()
    plans = {spec["scenario_id"]: planner(spec) for spec in specs}
    target = len(specs)
    (batch_dir / "specs.json").write_text(
        json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (batch_dir / "plans.json").write_text(
        json.dumps(list(plans.values()), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    api_key = _read_env("LLM_API_KEY")
    base_url = _read_env("LLM_BASE_URL").rstrip("/")
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=180,
    ) as http_client:
        results = await asyncio.gather(
            *[_generate_one_safe(
                http_client, spec, plans[spec["scenario_id"]], semaphore,
                dialogue_dir / f"{spec['scenario_id']}.json",
            ) for spec in specs],
            return_exceptions=True,
        )

        original_pool = _load_existing_signatures(output_path)
        pool = list(original_pool)
        accepted: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        dropped: list[dict[str, str]] = []
        generation_failures: list[dict[str, str]] = []
        duplicates: list[dict[str, str]] = []

        pending: list[tuple[dict[str, Any], dict[str, Any], Exception | dict[str, Any]]] = []
        for spec, result in zip(specs, results):
            pending.append((spec, plans[spec["scenario_id"]], result))

        def accept(spec: dict[str, Any], plan: dict[str, Any], dialogue: dict[str, Any]) -> bool:
            sample = _decorate(build_sample(spec, plan, dialogue), spec, test=test)
            errors = validate_sample(sample) + _production_errors(plan, dialogue)
            if errors:
                dropped.append({"scenario_id": spec["scenario_id"], "reason": "；".join(errors)})
                return False
            text = _user_text(sample)
            duplicate = _find_duplicate(text, pool)
            if duplicate:
                duplicates.append({
                    "scenario_id": spec["scenario_id"],
                    "reason": duplicate["reason"],
                    "against": duplicate["against"],
                })
                return False
            pool.append({"sample_id": spec["scenario_id"], "text": text})
            accepted.append((spec, plan, dialogue))
            return True

        for spec, plan, result in pending:
            if isinstance(result, Exception):
                generation_failures.append({"scenario_id": spec["scenario_id"], "error": str(result)})
                continue
            accept(spec, plan, result)

        # 被去重/失败/校验拦下的样本，换一种表达补生成，直到本批目标数量
        retry_queue = [item for item in pending if item[0]["scenario_id"] not in {
            spec["scenario_id"] for spec, _, _ in accepted
        }]
        if test:
            # 测试集补充样本使用独立高位编号，避免与后续 test 批次的正式编号冲突
            next_index = 9000 + batch * 100
        else:
            next_index = max(
                int(re.search(r"(\d+)$", spec["scenario_id"]).group(1)) for spec in specs
            ) + 1
        id_prefix = "TEST" if test else "EXP"
        while len(accepted) < target and retry_queue:
            spec, plan, result = retry_queue.pop(0)
            for attempt in range(3):
                if len(accepted) >= target:
                    break
                retry_spec = {
                    **spec,
                    "scenario_id": f"{id_prefix}{next_index:04d}",
                    "generation_notes": (
                        f"{spec.get('generation_notes', '')}。这是补充生成的第 {attempt + 1} 次改写，"
                        f"{VARIATION_HINTS[(next_index + attempt) % len(VARIATION_HINTS)]}"
                    ),
                }
                retry_plan = planner(retry_spec)
                try:
                    dialogue = await _generate_one_safe(
                        http_client, retry_spec, retry_plan, semaphore,
                        dialogue_dir / f"{retry_spec['scenario_id']}.json",
                    )
                except Exception as exc:  # noqa: BLE001
                    generation_failures.append({
                        "scenario_id": retry_spec["scenario_id"], "error": str(exc),
                    })
                    next_index += 1
                    continue
                if accept(retry_spec, retry_plan, dialogue):
                    next_index += 1
                    break
                # 未通过校验时也换新编号，避免复用不同轮次样本的缓存
                next_index += 1

    # ---------- 落盘 ----------
    samples = []
    for spec, _plan, dialogue in accepted:
        sample = _decorate(build_sample(spec, _plan, dialogue), spec, test=test)
        samples.append(sample)
        (dialogue_dir / f"{spec['scenario_id']}.json").write_text(
            json.dumps(dialogue, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    with output_path.open("w", encoding="utf-8") as handle:
        for sample in samples:
            handle.write(json.dumps(sample, ensure_ascii=False) + "\n")

    (batch_dir / "dialogues.json").write_text(
        json.dumps([dialogue for _, _, dialogue in accepted], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    stats = {
        **summarize([spec for spec, _, _ in accepted]),
        "accepted": len(samples),
        "split": dict(Counter(sample["split"] for sample in samples)),
        "reply_types": dict(Counter(sample["supervision"]["reply_type"] for sample in samples)),
        "duplicates_dropped": len(duplicates),
        "validation_dropped": len(dropped),
        "generation_failures": len(generation_failures),
        "duplicates": duplicates[:20],
        "dropped": dropped[:20],
        "failures": generation_failures[:20],
    }
    (batch_dir / "summary.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    preview_lines = [f"# Batch {batch:02d} 抽检", ""]
    for sample in samples[:12]:
        preview_lines.append(f"## {sample['sample_id']} · {sample['category']}/{sample['subtype']} · "
                             f"{sample['difficulty']} · {sample['split']}")
        for message in sample["messages"]:
            if message["role"] == "user":
                preview_lines.append(f"- 用户：{message['content']}")
            elif message["role"] == "assistant" and message.get("tool_calls"):
                call = message["tool_calls"][0]["function"]
                if call["name"] == "AgentOutput":
                    arguments = json.loads(call["arguments"])
                    preview_lines.append(
                        f"- 客服：{arguments['text']}（{arguments['reply_type']}，"
                        f"{','.join(arguments['intent'])}）"
                    )
        preview_lines.append("")
    (batch_dir / "preview.md").write_text("\n".join(preview_lines), encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"samples -> {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--test", action="store_true", help="生成独立测试集（test/testNN.jsonl）")
    args = parser.parse_args()
    asyncio.run(_generate_batch(args.batch, args.concurrency, test=args.test))


if __name__ == "__main__":
    main()
