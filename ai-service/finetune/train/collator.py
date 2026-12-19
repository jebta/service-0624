"""动态 padding 的 DataCollator。"""

from __future__ import annotations

from typing import Any

import torch


class DataCollatorForAgentSFT:
    def __init__(self, tokenizer, pad_to_multiple_of: int | None = 8):
        self.pad_token_id = tokenizer.pad_token_id
        self.pad_to_multiple_of = pad_to_multiple_of

    def __call__(self, features: list[dict[str, Any]]) -> dict[str, torch.Tensor]:
        max_length = max(len(feature["input_ids"]) for feature in features)
        if self.pad_to_multiple_of:
            max_length = (
                (max_length + self.pad_to_multiple_of - 1)
                // self.pad_to_multiple_of
                * self.pad_to_multiple_of
            )

        batch_input_ids = []
        batch_labels = []
        batch_attention = []

        for feature in features:
            pad_length = max_length - len(feature["input_ids"])
            batch_input_ids.append(
                torch.cat([
                    feature["input_ids"],
                    torch.full((pad_length,), self.pad_token_id, dtype=torch.long),
                ])
            )
            batch_labels.append(
                torch.cat([
                    feature["labels"],
                    torch.full((pad_length,), -100, dtype=torch.long),
                ])
            )
            batch_attention.append(
                torch.cat([
                    feature["attention_mask"],
                    torch.zeros(pad_length, dtype=torch.long),
                ])
            )

        return {
            "input_ids": torch.stack(batch_input_ids),
            "labels": torch.stack(batch_labels),
            "attention_mask": torch.stack(batch_attention),
        }
