# 在租用 GPU 上训练 Qwen3-32B 客服 LoRA

这个包只包含**训练和推理服务**需要的东西，不包含 `ai-service` 后端代码。训练不需要数据库、不需要电商服务、不需要 FastAPI。

```
finetune_bundle/
├── finetune/
│   ├── train/            # 训练、合并、vLLM 服务脚本
│   ├── data/out/         # final/train.jsonl（1,817）、val.jsonl（184）、test.jsonl（369）、tools.json
│   └── outputs/          # 训练产物落这里
└── README_GPU.md
```

## 0. 机器要求

- 单卡 RTX 6000D（84GB GDDR7，Blackwell GB202，sm_120）或 A100 80G
- **CUDA 12.8 + torch 2.7+**（Blackwell 必须，旧 torch 会报 no kernel image）
- Linux（Windows 下这张卡通常跑在 TCC 纯计算模式）
- 磁盘：模型权重约 64GB + 环境约 15GB + 数据/输出几 GB
- 安全组放行 8000 端口（只对你的本地出口 IP 开放更好）

> RTX 6000D 显存 84GB，比 A100 80G 还宽裕，`max_seq_length: 6144` 可以原样跑。训练显存预计 50–60GB；如果开 `per_device_train_batch_size: 2` 可能到 75GB 左右，不建议一开始就开。
>
> 这台卡是 Blackwell 架构，`bitsandbytes` 必须 ≥0.46，`vllm` 必须 ≥0.10（cu128 轮子），否则会出现量化 kernel 或 attention kernel 不兼容。

训练和推理建议用两个独立 venv，避免 vLLM 和训练依赖打架。

## 1. 安装训练依赖

```bash
cd finetune_bundle
python3.12 -m venv .venv-train
source .venv-train/bin/activate
pip install -U pip
pip install -r finetune/train/requirements-train.txt
```

首次运行会从 HuggingFace 下载 `Qwen/Qwen3-32B`。国内机器可以先设置镜像：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

## 2. 10 步冒烟（必做）

```bash
PYTHONPATH=. python finetune/train/train_sft.py \
  --config finetune/train/config.yaml \
  --max-steps 10 \
  --output-dir finetune/outputs/smoke-10step
```

验收：

- 不 OOM；显存占用 75GB 以内
- loss 是有限值并开始下降（约 1.5–2.0 起）
- 10 步后 `finetune/outputs/smoke-10step/` 下有 adapter 文件

OOM 时不要直接把 `max_seq_length` 改成 4096：`dataset.py` 对超过上限的样本会抛 `ValueError`，当前数据最长 6,055 token，会直接失败。先确认是不是 84GB 卡、有没有别的进程占卡；确实要降到 4096，需先过滤掉长样本。loss 为 NaN 就把 `learning_rate` 降到 5e-5。

## 3. 正式训练

```bash
PYTHONPATH=. python finetune/train/train_sft.py --config finetune/train/config.yaml
```

当前最终训练集 1,817 条，约 227 个 optimizer step（batch 1 × 梯度累积 8）。RTX 6000D 84GB 上通常约 1.5–4 小时，具体看实际吞吐；先用 10 步冒烟测速再估算。产物在 `finetune/outputs/qwen3-32b-cs-lora/`。

如果之后扩到 3–5k 条，把新的 jsonl 覆盖 `finetune/data/out/final/`，直接重跑同一条命令，时间约 3–6 小时。

## 4. 起 vLLM（另一个 venv）

```bash
python3.12 -m venv .venv-serve
source .venv-serve/bin/activate
pip install -U vllm
```

```bash
API_KEY='换成你的强随机串' \
MODEL=Qwen/Qwen3-32B \
ADAPTER=finetune/outputs/qwen3-32b-cs-lora \
bash finetune/train/serve_vllm.sh
```

脚本会同时暴露两个模型名：

- `qwen3-32b-base`：未微调基座，用于对照评测
- `qwen3-32b-cs`：挂了 LoRA 的微调模型

本地验证：

```bash
curl http://<GPU公网IP>:8000/v1/models \
  -H "Authorization: Bearer <API_KEY>"
```

应该看到两个 model id。

## 5. 回到本地 ai-service 接入

改 `ai-service/.env`（评测阶段）：

```ini
LLM_PROVIDER=qwen
LLM_BASE_URL=http://<GPU公网IP>:8000/v1
LLM_MODEL=qwen3-32b-cs
LLM_API_KEY=<API_KEY>
ECOMMERCE_MODE=fixture
TOOL_SCOPE_MODE=static
JEV_ENABLED=false
JEV_HANDOFF_ENABLED=false
```

先跑一轮接口冒烟：

```bash
PYTHONPATH=. python finetune/eval/smoke_agent.py "我上周买的鞋还没到，顺便退了吧"
```

确认工具调用、`decision` 字段、没有 `<think>` 泄漏后，再跑评测：

```bash
PYTHONPATH=. python finetune/eval/run_eval.py --split test --mode raw --label base-qwen32b
# 把 .env 的 LLM_MODEL 改成 qwen3-32b-cs 后
PYTHONPATH=. python finetune/eval/run_eval.py --split test --mode raw --label sft-qwen32b
```

## 6. 生产切换与回滚

评测通过后：

```ini
ECOMMERCE_MODE=live
JEV_ENABLED=true
JEV_HANDOFF_ENABLED=true
```

回滚：把 `LLM_PROVIDER / LLM_BASE_URL / LLM_MODEL` 三行改回 DeepSeek，重启 ai-service。

## 常见问题

- **端口不通**：先看云厂商安全组，再看 `ss -lntp | grep 8000`，最后本地 `curl` 验证。
- **bitsandbytes 报 no kernel image / unsupported GPU**：升级 `pip install -U bitsandbytes>=0.46`，确认 torch 是 cu128 版本。
- **vLLM 起不来或 attention kernel 报错**：升级 vLLM；仍失败可加 `--enforce-eager` 绕开 CUDA graph。
- **vLLM OOM**：把 `MAX_MODEL_LEN` 从 8192 降到 6144；32B bf16 权重 64GB，84GB 卡上 8192 上下文大约占 75GB。
- **vLLM 报 tool parser 错误**：确认启动参数包含 `--enable-auto-tool-choice --tool-call-parser hermes`。
- **模型输出带 `<think>`**：确认 `adapter.py` 的 qwen 分支传了 `chat_template_kwargs={"enable_thinking": false}`。
- **LoRA 没生效**：`.env` 的 `LLM_MODEL` 必须是 `qwen3-32b-cs`，不是基座名。
