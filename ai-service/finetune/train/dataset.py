"""Agent 轨迹 SFT 数据集。

一条样本 = 完整多轮轨迹。用 Qwen3 官方 chat template 渲染（含 tools），
只在 assistant 片段上计算 loss；user / system / tool_response 全部 mask 为 -100。

Qwen3 的 chat template 没有 `{% generation %}` 标记，无法用
`return_assistant_tokens_mask`，因此这里用 `<|im_start|>assistant\\n` ...
`<|im_end|>` 的字符区间配合 offset mapping 计算 mask。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from torch.utils.data import Dataset

ASSISTANT_START = re.compile(r"<\|im_start\|>assistant\n")
IM_END = "<|im_end|>"


def load_tools(path: str | Path) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def render_text(tokenizer, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> str:
    try:
        return tokenizer.apply_chat_template(
            messages,
            tools=tools,
            tokenize=False,
            add_generation_prompt=False,
            enable_thinking=False,
        )
    except TypeError:
        return tokenizer.apply_chat_template(
            messages,
            tools=tools,
            tokenize=False,
            add_generation_prompt=False,
            chat_template_kwargs={"enable_thinking": False},
        )


def build_labels(offsets: list[tuple[int, int]], input_ids: list[int], text: str) -> list[int]:
    spans: list[tuple[int, int]] = []
    for match in ASSISTANT_START.finditer(text):
        end = text.find(IM_END, match.end())
        if end == -1:
            continue
        spans.append((match.start(), end + len(IM_END)))

    labels: list[int] = []
    for (start, end), token_id in zip(offsets, input_ids):
        inside = any(start >= span_start and end <= span_end for span_start, span_end in spans)
        labels.append(token_id if inside else -100)
    return labels


class AgentSFTDataset(Dataset):
    def __init__(
            self,
            data_file: str | Path,
            tokenizer,
            tools: list[dict[str, Any]],
            max_seq_length: int = 6144,
    ):
        self.samples = [
            json.loads(line)
            for line in Path(data_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.tokenizer = tokenizer
        self.tools = tools
        self.max_seq_length = max_seq_length

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int) -> dict[str, Any]:
        import torch

        sample = self.samples[index]
        text = render_text(self.tokenizer, sample["messages"], self.tools)
        encoded = self.tokenizer(
            text,
            add_special_tokens=False,
            return_offsets_mapping=True,
            truncation=False,
        )
        input_ids = encoded["input_ids"]
        labels = build_labels(encoded["offset_mapping"], input_ids, text)

        if len(input_ids) > self.max_seq_length:
            # 当前数据最长约 5.5k token；超长样本直接跳过，避免破坏 system/tools 前缀
            raise ValueError(
                f"{sample['sample_id']} 长度 {len(input_ids)} 超过 max_seq_length={self.max_seq_length}，请先裁剪数据"
            )

        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
            "attention_mask": torch.ones(len(input_ids), dtype=torch.long),
            "sample_id": sample["sample_id"],
        }
