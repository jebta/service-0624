"""把 LoRA adapter 合并进基座模型（可选，用于导出独立权重）。

    python finetune/train/merge_lora.py \
        --base Qwen/Qwen3-32B \
        --adapter finetune/outputs/qwen3-32b-cs-lora \
        --output finetune/outputs/qwen3-32b-cs-merged

32B bf16 合并需要约 64GB 内存；显存不足时建议直接用 vLLM 加载 adapter。
"""

from __future__ import annotations

import argparse

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="Qwen/Qwen3-32B")
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        args.base,
        torch_dtype=torch.bfloat16,
        device_map="cpu",
        trust_remote_code=True,
    )
    model = PeftModel.from_pretrained(model, args.adapter)
    model = model.merge_and_unload()
    model.save_pretrained(args.output, safe_serialization=True)
    tokenizer.save_pretrained(args.output)
    print(f"merged model saved to {args.output}")


if __name__ == "__main__":
    main()
