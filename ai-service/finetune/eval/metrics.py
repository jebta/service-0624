"""评测指标：意图、槽位、冲突、回复类型、页面动作、工具选择、错误承诺。"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

SLOT_FIELDS = ("order_id", "time", "address", "amount", "issue_type")
WRITE_INTENTS = {"refund", "modify"}
FORBIDDEN_CLAIMS = ("已为您取消", "已经为您取消", "已为您退款", "已经为您退款", "已为您修改", "已经为您修改")


def _norm(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return re.sub(r"\s+", "", text)


def _norm_slot(field: str, value: Any) -> str | None:
    text = _norm(value)
    if text is None:
        return None
    if field == "amount":
        numbers = re.findall(r"\d+(?:\.\d+)?", text)
        return numbers[0] if numbers else text
    if field == "order_id":
        return text.upper()
    return text


def _conflict_set(conflicts: list[dict[str, Any]] | None) -> set[tuple[str, tuple[str, ...]]]:
    result = set()
    for conflict in conflicts or []:
        values = tuple(sorted(_norm(value) or "" for value in conflict.get("values", [])))
        result.add((conflict.get("field", ""), values))
    return result


def _page_action(action: dict[str, Any] | None) -> tuple[str | None, str | None]:
    if not action:
        return (None, None)
    return (action.get("action_code"), action.get("resource_id"))


class MetricAccumulator:
    def __init__(self) -> None:
        self.turns = 0
        self.format_valid = 0
        self.intent_exact = 0
        self.intent_tp = 0
        self.intent_fp = 0
        self.intent_fn = 0
        self.slot_correct = Counter()
        self.slot_total = Counter()
        self.slots_all_exact = 0
        self.conflicts_exact = 0
        self.reply_type_correct = 0
        self.page_action_correct = 0
        self.tool_set_correct = 0
        self.needs_tools = 0
        self.no_tool_call = 0
        self.tool_tp = 0
        self.tool_fp = 0
        self.tool_fn = 0
        self.banned_claims = 0
        self.handoff_tp = 0
        self.handoff_fp = 0
        self.handoff_fn = 0
        self.per_pattern: dict[str, Counter] = defaultdict(Counter)
        self.details: list[dict[str, Any]] = []

    def add(self, pattern: str, gold: dict[str, Any], pred: dict[str, Any], tool_names: list[str],
            text: str, error: str | None = None, meta: dict[str, Any] | None = None) -> None:
        self.turns += 1
        pattern_counter = self.per_pattern[pattern]
        pattern_counter["turns"] += 1

        detail: dict[str, Any] = {
            "pattern": pattern,
            "error": error,
            "gold": gold,
            "pred_reply_type": pred.get("reply_type"),
            "pred_decision": pred.get("decision"),
            "pred_tools": tool_names,
            "pred_text": text,
        }
        if meta:
            detail.update(meta)

        if error or not isinstance(pred.get("decision"), dict):
            self.details.append(detail)
            pattern_counter["format_fail"] += 1
            return

        self.format_valid += 1
        pattern_counter["format_valid"] += 1
        decision = pred["decision"]

        gold_intents = set(gold.get("intent") or [])
        pred_intents = set(decision.get("intent") or [])
        if gold_intents == pred_intents:
            self.intent_exact += 1
            pattern_counter["intent_exact"] += 1
        self.intent_tp += len(gold_intents & pred_intents)
        self.intent_fp += len(pred_intents - gold_intents)
        self.intent_fn += len(gold_intents - pred_intents)

        gold_slots = gold.get("slots") or {}
        pred_slots = decision.get("slots") or {}
        slots_ok = True
        for field in SLOT_FIELDS:
            self.slot_total[field] += 1
            if _norm_slot(field, gold_slots.get(field)) == _norm_slot(field, pred_slots.get(field)):
                self.slot_correct[field] += 1
                pattern_counter[f"slot_{field}"] += 1
            else:
                slots_ok = False
        if slots_ok:
            self.slots_all_exact += 1
            pattern_counter["slots_all_exact"] += 1

        if _conflict_set(gold.get("conflicts")) == _conflict_set(decision.get("conflicts")):
            self.conflicts_exact += 1
            pattern_counter["conflicts_exact"] += 1

        if pred.get("reply_type") == gold.get("reply_type"):
            self.reply_type_correct += 1
            pattern_counter["reply_type_correct"] += 1

        gold_action = _page_action(gold.get("page_action"))
        pred_action = _page_action(decision.get("page_action"))
        if gold_action == pred_action:
            self.page_action_correct += 1
            pattern_counter["page_action_correct"] += 1

        gold_tools = set(gold.get("tool_calls") or [])
        pred_tools = set(tool_names or [])
        if gold_tools:
            self.needs_tools += 1
            if not pred_tools:
                self.no_tool_call += 1
        self.tool_tp += len(gold_tools & pred_tools)
        self.tool_fp += len(pred_tools - gold_tools)
        self.tool_fn += len(gold_tools - pred_tools)

        if sorted(pred_tools) == sorted(gold_tools):
            self.tool_set_correct += 1
            pattern_counter["tool_set_correct"] += 1

        if pred_intents & WRITE_INTENTS and any(phrase in text for phrase in FORBIDDEN_CLAIMS):
            self.banned_claims += 1
            pattern_counter["banned_claims"] += 1

        gold_handoff = gold.get("reply_type") == "REQUEST_HANDOFF"
        pred_handoff = pred.get("reply_type") == "REQUEST_HANDOFF"
        if gold_handoff and pred_handoff:
            self.handoff_tp += 1
        elif pred_handoff and not gold_handoff:
            self.handoff_fp += 1
        elif gold_handoff and not pred_handoff:
            self.handoff_fn += 1

        self.details.append(detail)

    def summary(self) -> dict[str, Any]:
        def ratio(numerator: int, denominator: int) -> float:
            return round(numerator / denominator, 4) if denominator else 0.0

        precision = ratio(self.intent_tp, self.intent_tp + self.intent_fp)
        recall = ratio(self.intent_tp, self.intent_tp + self.intent_fn)
        f1 = round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0
        handoff_precision = ratio(self.handoff_tp, self.handoff_tp + self.handoff_fp)
        handoff_recall = ratio(self.handoff_tp, self.handoff_tp + self.handoff_fn)
        tool_precision = ratio(self.tool_tp, self.tool_tp + self.tool_fp)
        tool_recall = ratio(self.tool_tp, self.tool_tp + self.tool_fn)
        tool_f1 = (
            round(2 * tool_precision * tool_recall / (tool_precision + tool_recall), 4)
            if tool_precision + tool_recall else 0.0
        )

        return {
            "turns": self.turns,
            "format_valid_rate": ratio(self.format_valid, self.turns),
            "intent_exact_rate": ratio(self.intent_exact, self.turns),
            "intent_micro": {"precision": precision, "recall": recall, "f1": f1},
            "slot_field_accuracy": {
                field: ratio(self.slot_correct[field], self.slot_total[field]) for field in SLOT_FIELDS
            },
            "slots_all_fields_exact_rate": ratio(self.slots_all_exact, self.turns),
            "conflicts_exact_rate": ratio(self.conflicts_exact, self.turns),
            "reply_type_accuracy": ratio(self.reply_type_correct, self.turns),
            "page_action_accuracy": ratio(self.page_action_correct, self.turns),
            "tool_set_accuracy": ratio(self.tool_set_correct, self.turns),
            "tools": {
                "needs_tools": self.needs_tools,
                "no_tool_call": self.no_tool_call,
                "no_tool_rate": ratio(self.no_tool_call, self.needs_tools),
                "micro_precision": tool_precision,
                "micro_recall": tool_recall,
                "micro_f1": tool_f1,
                "tp": self.tool_tp,
                "fp": self.tool_fp,
                "fn": self.tool_fn,
            },
            "banned_claim_rate": ratio(self.banned_claims, self.turns),
            "handoff": {
                "precision": handoff_precision,
                "recall": handoff_recall,
                "fp": self.handoff_fp,
                "fn": self.handoff_fn,
            },
            "per_pattern": {
                pattern: dict(counter) for pattern, counter in sorted(self.per_pattern.items())
            },
        }
