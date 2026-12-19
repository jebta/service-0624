"""合并原始 500 条与扩展 1,430 条，锁定独立测试集 300 条。

产物：
    finetune/data/out/final/train.jsonl
    finetune/data/out/final/val.jsonl
    finetune/data/out/final/test.jsonl
    finetune/data/out/final/stats.json

原始 all.jsonl / train.jsonl / val.jsonl / test.jsonl 只读，不修改。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent
OUT_DIR = DATA_DIR / "out"
EXPANSION_DIR = OUT_DIR / "expansion"
FINAL_DIR = OUT_DIR / "final"
FIXTURE_DIR = DATA_DIR / "fixture"

PUNCT_RE = re.compile(r"[\s　，。！？、,.!?;；:：\"'“”‘’（）()【】\[\]…—\-]+")
BUTTON_PHRASES = ("点击下方按钮", "点击下方", "下方按钮")
A11_HANDOFF_FIX_IDS = {
    "EXP1725", "EXP1726", "EXP1727", "EXP1728", "EXP1729",
    "EXP1731", "EXP1732", "EXP1733", "EXP1741",
}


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


def _quality_score(sample: dict[str, Any]) -> tuple[int, int, int]:
    assistant_chars = sum(
        len(message.get("content") or "")
        for message in sample["messages"] if message["role"] == "assistant"
    )
    return (len(sample["supervision"]["turns"]), assistant_chars, len(_user_text(sample)))


def _deduplicate(samples: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按用户话术归一化 + 3-gram Jaccard 去重，保留信息量更高的一条。"""
    parent = list(range(len(samples)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    normalized = [_normalize(_user_text(sample)) for sample in samples]
    gram_sets = [_grams(_user_text(sample)) for sample in samples]
    for left in range(len(samples)):
        for right in range(left + 1, len(samples)):
            if normalized[left] == normalized[right]:
                union(left, right)
            elif gram_sets[left] and gram_sets[right]:
                score = len(gram_sets[left] & gram_sets[right]) / len(gram_sets[left] | gram_sets[right])
                if score >= 0.85:
                    union(left, right)

    groups: dict[int, list[int]] = {}
    for index in range(len(samples)):
        groups.setdefault(find(index), []).append(index)

    kept: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for indices in groups.values():
        if len(indices) == 1:
            kept.append(samples[indices[0]])
            continue
        best = max(indices, key=lambda index: _quality_score(samples[index]))
        kept.append(samples[best])
        for index in indices:
            if index == best:
                continue
            excluded.append({
                "sample_id": samples[index]["sample_id"],
                "kept_sample_id": samples[best]["sample_id"],
                "reason": "exact_or_jaccard_0.85_duplicate",
            })
    kept.sort(key=lambda sample: samples.index(sample))
    return kept, excluded


def _rewrite_button_wording(sample: dict[str, Any]) -> None:
    for message in sample["messages"]:
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        function = message["tool_calls"][0]["function"]
        if function["name"] != "AgentOutput":
            continue
        arguments = json.loads(function["arguments"])
        if arguments.get("page_action"):
            continue
        text = arguments.get("text") or ""
        for phrase in BUTTON_PHRASES:
            text = text.replace(phrase, "在对应订单页面操作")
        arguments["text"] = text
        function["arguments"] = json.dumps(arguments, ensure_ascii=False)


def _append_handoff_signal(sample: dict[str, Any]) -> None:
    for message in reversed(sample["messages"]):
        if message.get("role") == "user":
            if "转人工" not in message["content"]:
                message["content"] = message["content"].rstrip("。！？!?") + "，麻烦帮我转人工。"
            return

# 原始 500 条中有 5 条政策回答把「已发货」当规则条件使用，生产校验器会误判为
# 无工具证据的订单状态。合并时仅把这 5 条的措辞改为同义的「商品已发出」，
# 原始 all.jsonl / train.jsonl 等文件仍保持只读。
POLICY_REWRITE_IDS = {"SC0011", "SC0266", "SC0420", "SC0452", "SC0461"}


def _rewrite_policy_wording(sample: dict[str, Any]) -> None:
    for message in sample["messages"]:
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        function = message["tool_calls"][0]["function"]
        if function["name"] != "AgentOutput":
            continue
        arguments = json.loads(function["arguments"])
        text = arguments.get("text") or ""
        arguments["text"] = text.replace("已发货", "商品已发出")
        function["arguments"] = json.dumps(arguments, ensure_ascii=False)


def _load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _split(sample_id: str) -> str:
    bucket = int(hashlib.md5(sample_id.encode()).hexdigest(), 16) % 100
    return "train" if bucket < 90 else "val"


def _actions(sample: dict[str, Any]) -> list[str]:
    codes: list[str] = []
    for message in sample["messages"]:
        if message["role"] != "assistant" or not message.get("tool_calls"):
            continue
        function = message["tool_calls"][0]["function"]
        if function["name"] != "AgentOutput":
            continue
        action = json.loads(function["arguments"]).get("page_action")
        if action:
            codes.append(action["action_code"])
    return codes


def _stats(samples: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "samples": len(samples),
        "difficulty": dict(Counter(sample.get("difficulty", "original_unknown") for sample in samples)),
        "category": dict(Counter(sample.get("category", "original") for sample in samples)),
        "data_origin": dict(Counter(sample.get("data_origin", "unknown") for sample in samples)),
        "reply_types": dict(Counter(sample["supervision"]["reply_type"] for sample in samples)),
        "turns": dict(Counter(len(sample["supervision"]["turns"]) for sample in samples)),
        "intents": dict(Counter(i for sample in samples for i in sample["supervision"]["intent"])),
        "action_codes": dict(Counter(code for sample in samples for code in _actions(sample))),
        "amount_samples": sum(1 for sample in samples if sample["supervision"]["slots"].get("amount")),
        "with_conflicts": sum(1 for sample in samples if sample["supervision"]["conflicts"]),
        "handoff": sum(1 for sample in samples if sample["supervision"]["handoff_required"]),
        "multi_intent": sum(1 for sample in samples if len(set(sample["supervision"]["intent"])) > 1),
    }


def _user_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    scenarios_path = OUT_DIR / "scenarios.json"
    if scenarios_path.exists():
        for item in json.loads(scenarios_path.read_text(encoding="utf-8")):
            mapping[item["scenario_id"]] = item["user_id"]
    for path in sorted(EXPANSION_DIR.glob("batch*/specs.json")):
        for item in json.loads(path.read_text(encoding="utf-8")):
            mapping[item["scenario_id"]] = item["user_id"]
    test_specs = EXPANSION_DIR / "test" / "specs.json"
    if test_specs.exists():
        for item in json.loads(test_specs.read_text(encoding="utf-8")):
            mapping[item["scenario_id"]] = item["user_id"]
    try:
        from finetune.data.expansion.specs_test import build_all as build_all_test

        for item in build_all_test():
            mapping[item["scenario_id"]] = item["user_id"]
    except Exception:  # noqa: BLE001
        pass
    orders_path = FIXTURE_DIR / "orders.json"
    if orders_path.exists():
        order_users = {
            item["id"]: item["user_id"]
            for item in json.loads(orders_path.read_text(encoding="utf-8"))
        }
        for sample in _load(OUT_DIR / "all.jsonl"):
            order_id = sample["supervision"]["slots"].get("order_id")
            if order_id and order_id in order_users:
                mapping.setdefault(sample["sample_id"], order_users[order_id])
    return mapping


def main() -> None:
    if not (EXPANSION_DIR / "batch01").exists() and not (EXPANSION_DIR / "test").exists():
        raise SystemExit(
            "中间扩展批次已清理，final/ 是最终数据；不要重新运行 finalize_dataset.py，"
            "否则会用缺失的扩展数据覆盖最终数据集。"
        )
    original = _load(OUT_DIR / "all.jsonl")
    expansion: list[dict[str, Any]] = []
    for path in sorted(EXPANSION_DIR.glob("batch*/batch*.jsonl")):
        expansion.extend(_load(path))
    test = []
    for path in sorted((EXPANSION_DIR / "test").glob("test*.jsonl")):
        test.extend(_load(path))

    for sample in original:
        sample["data_origin"] = "synthetic_original"
        if sample["sample_id"] in POLICY_REWRITE_IDS:
            _rewrite_policy_wording(sample)
    for sample in expansion:
        sample["data_origin"] = sample.get("data_origin", "synthetic")
    for sample in test:
        sample["data_origin"] = "synthetic_test"

    # 修复审查发现的问题：按钮话术、知识库转人工触发条件
    for sample in original + expansion + test:
        _rewrite_button_wording(sample)
        if sample["sample_id"] in A11_HANDOFF_FIX_IDS:
            _append_handoff_signal(sample)

    train_pool, dedup_excluded = _deduplicate(original + expansion)
    for sample in train_pool:
        sample["split"] = _split(sample["sample_id"])
    for sample in test:
        sample["split"] = "test"

    seen: set[str] = set()
    user_map = _user_map()
    orders_path = FIXTURE_DIR / "orders.json"
    order_users = {
        item["id"]: item["user_id"]
        for item in json.loads(orders_path.read_text(encoding="utf-8"))
    }
    for sample in train_pool + test:
        sample["user_id"] = user_map.get(sample["sample_id"])
        if not sample["user_id"]:
            order_id = sample["supervision"]["slots"].get("order_id")
            sample["user_id"] = order_users.get(order_id)
        if sample["sample_id"] in seen:
            raise SystemExit(f"duplicate sample_id: {sample['sample_id']}")
        seen.add(sample["sample_id"])

    train = [sample for sample in train_pool if sample["split"] == "train"]
    val = [sample for sample in train_pool if sample["split"] == "val"]
    for sample in test:
        sample["split"] = "test"

    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("val", val), ("test", test)):
        with (FINAL_DIR / f"{name}.jsonl").open("w", encoding="utf-8") as handle:
            for sample in rows:
                handle.write(json.dumps(sample, ensure_ascii=False) + "\n")

    (FINAL_DIR / "dedup_excluded.json").write_text(
        json.dumps(dedup_excluded, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    stats = {
        "total": len(train) + len(val) + len(test),
        "train_val": len(train_pool),
        "dedup_excluded": len(dedup_excluded),
        "train": len(train),
        "val": len(val),
        "test": len(test),
        "original": len(original),
        "expansion": len(expansion),
        "train_stats": _stats(train),
        "val_stats": _stats(val),
        "test_stats": _stats(test),
        "all_train_val_stats": _stats(train_pool),
    }
    (FINAL_DIR / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if not k.endswith("_stats")}, ensure_ascii=False, indent=2))
    print(json.dumps(stats["all_train_val_stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
