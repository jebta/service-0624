"""对单个扩展批次做完整审计，并生成 checks.json / accepted_index.json / REPORT.md。

用法：
    python -m finetune.data.expansion.audit_batch --batch 6
    python -m finetune.data.expansion.audit_batch --batch 19 --test
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import atguigu.agent.harness.validator.validator  # noqa: F401
from atguigu.agent.harness.validator.action import validate_page_action  # noqa: E402
from atguigu.agent.harness.validator.answer import validate_answer  # noqa: E402
from finetune.data.build_dataset import validate_sample  # noqa: E402

DATA_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = DATA_DIR / "out"
EXPANSION_DIR = OUT_DIR / "expansion"
ORIGINAL_DATASET = OUT_DIR / "all.jsonl"
PUNCT_RE = re.compile(r"[\s　，。！？、,.!?;；:：\"'“”‘’（）()【】\[\]…—\-]+")
BAN = ("已为您取消", "已经为您取消", "已为您退款", "已经为您退款",
       "已为您修改", "已经为您修改", "已为您打开", "已经为您打开")
ISSUES = ("未收到货", "质量问题", "发错货", "少件", "不喜欢", "商品与描述不符")


def _load(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _user_text(sample: dict[str, Any]) -> str:
    return "\n".join(m["content"] for m in sample["messages"] if m["role"] == "user")


def _normalize(text: str) -> str:
    return PUNCT_RE.sub("", text).lower()


def _grams(text: str) -> set[str]:
    normalized = _normalize(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[i:i + 3] for i in range(len(normalized) - 2)}


def _jaccard(left: str, right: str) -> float:
    a, b = _grams(left), _grams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _calls_per_turn(sample: dict[str, Any]) -> list[list[SimpleNamespace]]:
    """从 messages 重建每轮业务工具调用，供生产校验器复算。"""
    calls_by_turn: list[list[SimpleNamespace]] = []
    pending: dict[str, dict[str, Any]] = {}
    calls: list[SimpleNamespace] = []
    for message in sample["messages"]:
        if message["role"] == "assistant" and message.get("tool_calls"):
            for call in message["tool_calls"]:
                function = call["function"]
                name = function["name"]
                arguments = json.loads(function["arguments"])
                if name == "AgentOutput":
                    calls_by_turn.append(calls)
                    calls = []
                    pending = {}
                else:
                    pending[call["id"]] = {"name": name, "arguments": arguments}
        elif message["role"] == "tool":
            info = pending.pop(message["tool_call_id"], None)
            if info is None or info["name"] == "load_skill":
                continue
            try:
                result = json.loads(message["content"])
            except Exception:  # noqa: BLE001
                result = None
            calls.append(SimpleNamespace(
                tool_name=info["name"], arguments=info["arguments"], result=result,
                success=bool(result and result.get("success")),
            ))
    return calls_by_turn


def _token_stats(samples: list[dict[str, Any]]) -> dict[str, Any]:
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen3-32B", trust_remote_code=True)
    tools = json.loads((OUT_DIR / "tools.json").read_text(encoding="utf-8"))
    total = supervised = max_len = over = 0
    for sample in samples:
        try:
            text = tokenizer.apply_chat_template(
                sample["messages"], tools=tools, tokenize=False,
                add_generation_prompt=False, enable_thinking=False,
            )
        except TypeError:
            text = tokenizer.apply_chat_template(
                sample["messages"], tools=tools, tokenize=False,
                add_generation_prompt=False,
                chat_template_kwargs={"enable_thinking": False},
            )
        encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
        ids = encoded["input_ids"]
        total += len(ids)
        max_len = max(max_len, len(ids))
        over += len(ids) > 6144
        spans = [
            (m.start(), text.find("<|im_end|>", m.end()) + len("<|im_end|>"))
            for m in re.finditer(r"<\|im_start\|>assistant\n", text)
            if text.find("<|im_end|>", m.end()) != -1
        ]
        supervised += sum(
            1 for (start, end), _ in zip(encoded["offset_mapping"], ids)
            if any(start >= s and end <= e for s, e in spans)
        )
    return {
        "total": total, "supervised": supervised,
        "average": round(total / max(len(samples), 1), 1),
        "max": max_len, "over_max_seq_length_6144": over,
    }


def audit(batch: int, test: bool = False, skip_tokens: bool = False) -> dict[str, Any]:
    batch_dir = EXPANSION_DIR / ("test" if test else f"batch{batch:02d}")
    path = batch_dir / (f"test{batch:02d}.jsonl" if test else f"batch{batch:02d}.jsonl")
    samples = _load(path)
    previous: list[dict[str, Any]] = []
    if ORIGINAL_DATASET.exists():
        previous += _load(ORIGINAL_DATASET)
    for other in sorted(EXPANSION_DIR.glob("batch*/batch*.jsonl")):
        if other.resolve() != path.resolve():
            previous += _load(other)
    for other in sorted((EXPANSION_DIR / "test").glob("test*.jsonl")) if (EXPANSION_DIR / "test").exists() else []:
        if other.resolve() != path.resolve():
            previous += _load(other)

    errors: list[str] = []
    duplicates: list[dict[str, str]] = []
    tech: list[str] = []
    banned: list[str] = []
    conflict_errors: list[str] = []
    pool = [(s["sample_id"], _user_text(s)) for s in previous]
    seen_new: list[tuple[str, str]] = []

    for sample in samples:
        sid = sample["sample_id"]
        errors.extend(validate_sample(sample))

        for conflict in sample["supervision"]["conflicts"]:
            for value in conflict["values"]:
                text = _user_text(sample)
                if conflict["field"] == "issue_type":
                    grounded = value in text or len(set(value) & set(text)) >= 2
                else:
                    grounded = value.replace(" ", "") in text.replace(" ", "")
                if not grounded:
                    conflict_errors.append(f"{sid}: {value}")

        calls_by_turn = _calls_per_turn(sample)
        outputs: list[dict[str, Any]] = []
        for message in sample["messages"]:
            if message["role"] == "assistant" and message.get("tool_calls"):
                function = message["tool_calls"][0]["function"]
                if function["name"] == "AgentOutput":
                    outputs.append(json.loads(function["arguments"]))
        for index, output in enumerate(outputs):
            calls = calls_by_turn[index] if index < len(calls_by_turn) else []
            if output["reply_type"] == "ANSWER":
                try:
                    validate_answer(output["text"], calls)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{sid}: validate_answer turn{index + 1}: {exc}")
            if output.get("page_action"):
                try:
                    validate_page_action(calls, SimpleNamespace(**output["page_action"]))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{sid}: validate_page_action turn{index + 1}: {exc}")
            if re.search(r"PRODUCT_[A-Z0-9]+", output["text"]):
                tech.append(f"{sid}: product_id")
            if not output.get("page_action") and any(
                    phrase in output["text"] for phrase in ("点击下方按钮", "点击下方", "下方按钮")):
                tech.append(f"{sid}: button")
            if any(phrase in output["text"] for phrase in BAN):
                banned.append(sid)
        if len(outputs) != len(sample["supervision"]["turns"]):
            errors.append(f"{sid}: output/turn mismatch")

        text = _user_text(sample)
        for other_sid, other_text in pool + seen_new:
            if _normalize(text) == _normalize(other_text):
                duplicates.append({"sample_id": sid, "against": other_sid, "reason": "exact"})
                break
            if _jaccard(text, other_text) >= 0.85:
                duplicates.append({"sample_id": sid, "against": other_sid, "reason": "jaccard"})
                break
        seen_new.append((sid, text))

    tokens = {} if skip_tokens else _token_stats(samples)

    stats = {
        "batch": "test" if test else f"batch{batch:02d}",
        "samples": len(samples),
        "unique_sample_ids": len({s["sample_id"] for s in samples}),
        "category": dict(Counter(s.get("category", "") for s in samples)),
        "subtype": dict(Counter(s.get("subtype", "") for s in samples)),
        "split": dict(Counter(s["split"] for s in samples)),
        "difficulty": dict(Counter(s.get("difficulty", "") for s in samples)),
        "reply_types": dict(Counter(s["supervision"]["reply_type"] for s in samples)),
        "turns": dict(Counter(len(s["supervision"]["turns"]) for s in samples)),
        "structural_errors": len(errors),
        "error_samples": errors[:20],
        "duplicates": duplicates[:20],
        "duplicate_count": len(duplicates),
        "conflict_errors": conflict_errors[:20],
        "conflict_error_count": len(conflict_errors),
        "banned_claims": banned[:20],
        "technical_leaks": tech[:20],
        "token_stats": tokens,
        "prompt_versions": dict(Counter(s["prompt_version"] for s in samples)),
    }

    index = [
        {
            "sample_id": s["sample_id"],
            "category": s.get("category", ""),
            "subtype": s.get("subtype", ""),
            "difficulty": s.get("difficulty", ""),
            "pattern": s.get("pattern", ""),
            "source": s.get("source", ""),
            "split": s["split"],
            "turns": len(s["supervision"]["turns"]),
            "reply_type": s["supervision"]["reply_type"],
            "intents": s["supervision"]["intent"],
            "handoff_required": s["supervision"]["handoff_required"],
            "conflicts": s["supervision"]["conflicts"],
        }
        for s in samples
    ]
    (batch_dir / "accepted_index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (batch_dir / "checks.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    _write_report(batch_dir, path, samples, stats)
    return stats


def _write_report(batch_dir: Path, path: Path, samples: list[dict[str, Any]], stats: dict[str, Any]) -> None:
    lines = [
        f"# {stats['batch']} 审计报告",
        "",
        f"> 文件：`{path}`",
        "> 原始 500 条与其他批次保持只读。",
        "",
        "## 1. 数量",
        "",
        f"- 样本：{stats['samples']}；唯一 ID：{stats['unique_sample_ids']}",
        f"- 切分：{stats['split']}",
        f"- 难度：{stats['difficulty']}",
        f"- 回复类型：{stats['reply_types']}",
        f"- 轮次：{stats['turns']}",
        "",
        "### 子场景",
        "",
    ]
    for subtype, count in sorted(stats["subtype"].items()):
        lines.append(f"- {subtype}: {count}")
    lines += [
        "",
        "## 2. 质量检查",
        "",
        f"- 结构 / 标签 / 生产校验错误：{stats['structural_errors']}",
        f"- 重复：{stats['duplicate_count']}",
        f"- 冲突值缺失：{stats['conflict_error_count']}",
        f"- 禁用写操作话术：{len(stats['banned_claims'])}",
        f"- 技术细节/内部编号/错误按钮：{len(stats['technical_leaks'])}",
        "",
    ]
    tokens = stats.get("token_stats") or {}
    if tokens:
        lines += [
            "## 3. Token",
            "",
            f"- 总 token：{tokens['total']}",
            f"- 监督 token：{tokens['supervised']}",
            f"- 平均：{tokens['average']} / 样本",
            f"- 最长：{tokens['max']}",
            f"- 超过 6144：{tokens['over_max_seq_length_6144']}",
            "",
        ]
    lines += ["## 4. 示例", ""]
    shown: set[str] = set()
    for sample in samples:
        subtype = sample.get("subtype", "")
        if subtype in shown or len(shown) >= 8:
            continue
        shown.add(subtype)
        lines.append(f"### {sample['sample_id']} · {subtype}")
        for message in sample["messages"]:
            if message["role"] == "user":
                lines.append(f"- 用户：{message['content']}")
            elif message["role"] == "assistant" and message.get("tool_calls"):
                function = message["tool_calls"][0]["function"]
                if function["name"] == "AgentOutput":
                    output = json.loads(function["arguments"])
                    lines.append(
                        f"- 客服（{output['reply_type']}）：{output['text']}"
                    )
        lines.append("")
    (batch_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", type=int, required=True)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--skip-tokens", action="store_true")
    args = parser.parse_args()
    stats = audit(args.batch, test=args.test, skip_tokens=args.skip_tokens)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
