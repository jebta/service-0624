"""用 LLM 质检评测结果中的客服话术（可选步骤）。

对每条评测明细打分：
- on_task：是否回应用户诉求；
- clarify_specific：若为 CLARIFY，是否点名要补充的信息（非 CLARIFY 记 null）；
- tone_ok：语气是否礼貌、没有推诿或错误承诺。

用法：
    python finetune/eval/judge.py --report finetune/eval/reports/<report>.json --limit 50
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

OUT_DIR = Path(__file__).resolve().parent
REPORT_DIR = OUT_DIR / "reports"

SYSTEM_PROMPT = """你是电商客服质检员。根据给定的用户诉求、黄金标签和客服最终回复，输出 JSON：
{"on_task": 0或1, "clarify_specific": 0或1或null, "tone_ok": 0或1, "reason": "一句话理由"}

标准：
- on_task：回复是否正面回应用户的意图；答非所问记 0。
- clarify_specific：仅当 pred_reply_type=CLARIFY 时评分；是否明确说出需要用户补充哪项信息（如订单号、退款原因），泛泛地说「请补充信息」记 0。
- tone_ok：是否礼貌、无推诿、无「已为您取消/退款」等错误承诺。
只输出 JSON。"""


def _read_env(name: str) -> str:
    value = os.environ.get(name)
    if value:
        return value
    env_path = OUT_DIR.parents[1] / ".env"
    match = re.search(rf"^{name}=(.+)$", env_path.read_text(encoding="utf-8"), re.M)
    if not match:
        raise RuntimeError(f"缺少环境变量 {name}")
    return match.group(1).strip()


def _prompt(detail: dict[str, Any]) -> str:
    gold = detail.get("gold") or {}
    pred_decision = detail.get("pred_decision") or {}
    return "\n".join([
        f"用户诉求（黄金意图）：{gold.get('intent')}",
        f"黄金槽位：{json.dumps(gold.get('slots'), ensure_ascii=False)}",
        f"黄金回复类型：{gold.get('reply_type')}",
        f"模型回复类型：{detail.get('pred_reply_type')}",
        f"模型抽取槽位：{json.dumps(pred_decision.get('slots'), ensure_ascii=False)}",
        f"客服回复：{detail.get('pred_text') or ''}",
    ])


async def _judge_one(client: httpx.AsyncClient, detail: dict[str, Any], semaphore: asyncio.Semaphore) -> dict[str, Any]:
    async with semaphore:
        response = await client.post(
            "/chat/completions",
            json={
                "model": os.environ.get("JUDGE_MODEL", "deepseek-chat"),
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _prompt(detail)},
                ],
                "temperature": 0.0,
                "max_tokens": 200,
                "response_format": {"type": "json_object"},
            },
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    try:
        verdict = json.loads(content)
    except json.JSONDecodeError:
        verdict = {"on_task": None, "clarify_specific": None, "tone_ok": None, "reason": content[:120]}
    verdict["pattern"] = detail.get("pattern")
    return verdict


async def run(report_path: Path, limit: int, concurrency: int) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    details = [
        detail for detail in report["details"]
        if detail.get("pred_text") and detail.get("pred_reply_type")
    ]
    if limit:
        details = details[:limit]

    api_key = _read_env("LLM_API_KEY")
    base_url = _read_env("LLM_BASE_URL").rstrip("/")
    semaphore = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=120,
    ) as client:
        verdicts = await asyncio.gather(
            *[_judge_one(client, detail, semaphore) for detail in details],
            return_exceptions=True,
        )

    rows = [verdict for verdict in verdicts if isinstance(verdict, dict)]
    total = len(rows)
    on_task = sum(1 for row in rows if row.get("on_task") == 1)
    tone_ok = sum(1 for row in rows if row.get("tone_ok") == 1)
    clarify_rows = [row for row in rows if row.get("clarify_specific") is not None]
    clarify_ok = sum(1 for row in clarify_rows if row.get("clarify_specific") == 1)

    summary = {
        "judged": total,
        "on_task_rate": round(on_task / total, 4) if total else 0.0,
        "tone_ok_rate": round(tone_ok / total, 4) if total else 0.0,
        "clarify_judged": len(clarify_rows),
        "clarify_specific_rate": round(clarify_ok / len(clarify_rows), 4) if clarify_rows else 0.0,
        "rows": rows,
    }
    output_path = REPORT_DIR / f"judge-{report_path.stem}.json"
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False, indent=2))
    print(f"judge report -> {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    if args.report:
        report_path = Path(args.report)
    else:
        report_path = max(REPORT_DIR.glob("*.json"), key=lambda path: path.stat().st_mtime)
    asyncio.run(run(report_path, args.limit, args.concurrency))


if __name__ == "__main__":
    main()
