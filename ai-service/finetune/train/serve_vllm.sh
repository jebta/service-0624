#!/usr/bin/env bash
# 用 vLLM 起 OpenAI 兼容服务，供 ai-service 通过 LLM_BASE_URL 接入。
#
# 用法：
#   MODEL=Qwen/Qwen3-32B ADAPTER=finetune/outputs/qwen3-32b-cs-lora bash finetune/train/serve_vllm.sh
#   不传 ADAPTER 则只起基座（用于评测对照组）。
set -euo pipefail

MODEL="${MODEL:-Qwen/Qwen3-32B}"
ADAPTER="${ADAPTER:-}"
PORT="${PORT:-8000}"
BASE_NAME="${BASE_NAME:-qwen3-32b-base}"
ADAPTER_NAME="${ADAPTER_NAME:-qwen3-32b-cs}"
API_KEY="${API_KEY:-}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-8192}"

ARGS=(
  --host 0.0.0.0
  --port "${PORT}"
  --max-model-len "${MAX_MODEL_LEN}"
  --enable-auto-tool-choice
  --tool-call-parser hermes
  --served-model-name "${BASE_NAME}"
)

# 公网机器务必设置 API_KEY，ai-service 的 LLM_API_KEY 要填同一个值
if [[ -n "${API_KEY}" ]]; then
  ARGS+=(--api-key "${API_KEY}")
fi

# 同时挂载基座和 LoRA：基座名用于对照评测，adapter 名用于微调后评测
if [[ -n "${ADAPTER}" ]]; then
  ARGS+=(--enable-lora --max-lora-rank 64 --lora-modules "${ADAPTER_NAME}=${ADAPTER}")
fi

echo "serving model=${MODEL} adapter=${ADAPTER:-none} base=${BASE_NAME} adapter_name=${ADAPTER_NAME} port=${PORT}"
vllm serve "${MODEL}" "${ARGS[@]}"
