"""Batch 07 计划调度：复用 Batch 01/06 的既有场景计划。"""

from __future__ import annotations

from typing import Any

from finetune.data.expansion.plans import build_plan as build_plan_batch1
from finetune.data.expansion.plans_batch6 import build_plan as build_plan_batch6

BATCH1_SUBTYPES = {"explicit_simple", "explicit_reject_ai", "unauthorized_order", "retry_then_handoff"}
BATCH6_SUBTYPES = {"refuse_order_id", "refuse_issue_type", "refuse_angry"}


def build_plan(spec: dict[str, Any]) -> dict[str, Any]:
    subtype = spec["subtype"]
    if subtype in BATCH1_SUBTYPES:
        return build_plan_batch1(spec)
    if subtype in BATCH6_SUBTYPES:
        return build_plan_batch6(spec)
    raise ValueError(f"unknown batch7 subtype: {subtype}")
