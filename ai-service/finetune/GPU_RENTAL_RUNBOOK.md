# RTX 6000D 租用与 Qwen3-32B LoRA 微调 Runbook

> 适用项目：`ai-service/finetune`
>
> 数据口径：`finetune/data/out/final/`，train 1,817 / val 184 / test 369。
>
> 本文以 2026-11 的代码为准。`finetune/train/README_GPU.md` 是训练机的简版说明，本文是完整操作手册；两者冲突时以本文为准。

## 0. 先看结论

你要租的不是普通的 48GB RTX 6000 Ada，而是 **RTX 6000D / RTX PRO 6000D 84GB**（Blackwell，compute capability 12.0，sm_120）。这两个型号名字很像，但完全不是一张卡。

最低配置：

| 项目 | 要求 |
|---|---|
| GPU | 单卡 RTX 6000D，84GB GDDR7，sm_120 |
| 显存验收 | `nvidia-smi` 显示约 86,000 MiB，compute cap 12.0 |
| 驱动 | NVIDIA driver ≥ 570，`nvidia-smi` 的 CUDA Version ≥ 12.8 |
| 系统 | Ubuntu 22.04（或 24.04），x86_64 |
| CPU / 内存 | 16 vCPU 以上；**内存至少 32GB，建议 64GB** |
| 磁盘 | 系统盘 + 数据盘合计 ≥ 150GB |
| 网络 | 能访问 huggingface / hf-mirror；能 SSH；8000 端口可只对你的 IP 开放 |
| 计费 | 按量/按小时，不要抢占式实例 |

关键判断：

- **不要租 2×48GB 来凑 96GB。** 训练脚本里写死了 `device_map={"": 0}`，只会用第 0 张卡，第二张卡不会参与训练。
- **不要租 RTX 6000 Ada 48GB。** 48GB 跑 32B + 6k 上下文很可能会 OOM，而且它是 sm_89，不是 Blackwell 的 sm_120。
- 训练脚本只做单卡 QLoRA，不需要多机多卡，也不需要单独安装 CUDA Toolkit；装 cu128 的 PyTorch 轮子即可。
- 训练 1,817 条、batch 1、梯度累积 8，约 **227 个 optimizer step**；实际耗时通常 **1.5–4 小时**，取决于卡的实际吞吐和下载速度。
- 整套流程按 5–10 个 GPU 小时预算比较稳妥：环境 1–2h、下载模型 0.5–1h、冒烟 0.2h、训练 1.5–4h、起服务与评测 1–3h。

---

## 1. 租之前：在本地把“训练包”准备好

训练机不需要数据库、不需要电商服务、不需要 FastAPI，也不需要整个 `ai-service`。只需要三样东西：

```text
finetune/train/                 # 训练脚本、config、collate、dataset
finetune/data/out/final/        # train.jsonl / val.jsonl / test.jsonl
finetune/data/out/tools.json    # 8 个业务工具 + AgentOutput 的 schema
```

在 Windows PowerShell 里打包：

```powershell
cd D:\Study\workspace\service\ai-service

tar -czf D:\Study\workspace\service\finetune_bundle.tar.gz `
  finetune\train `
  finetune\data\out\final `
  finetune\data\out\tools.json
```

检查包内容：

```powershell
tar -tzf D:\Study\workspace\service\finetune_bundle.tar.gz | Select-Object -First 20
```

确认没有把 `.env`、`.venv`、`finetune/outputs` 打进去。`.env` 里有真实 API Key，绝对不要上传。

可选：记录数据哈希，传到 GPU 后再核对。

```powershell
Get-FileHash D:\Study\workspace\service\ai-service\finetune\data\out\final\all.jsonl -Algorithm SHA256
```

预期 SHA-256：

```text
000ba3b24ff9ce5c506252f1bb3c6f39db3bd760317a08b5befe3b48cc1096b6
```

---

## 2. 选平台和机型

### 2.1 先问服务商这 8 个问题

不要只看商品标题，下单前逐项确认：

1. 卡是不是 **RTX 6000D / RTX PRO 6000D 84GB**，不是 RTX 6000 Ada 48GB？
2. `nvidia-smi` 的 compute capability 是不是 **12.0**？
3. 驱动是不是 **570 以上**，CUDA Version 是不是 **12.8 以上**？
4. 系统内存是多少？**16GB 的便宜机型不要选**，至少要 32GB，最好 64GB。
5. 数据盘能不能给到 100GB 以上？模型本身约 64GB。
6. 是不是独享整卡，不是 vGPU 切片？
7. 支持不支持 SSH？能不能只对我自己的出口 IP 开放 8000？
8. 关机后数据盘还保留吗？是按小时计费还是按秒？删除实例会不会连数据盘一起删？

### 2.2 平台类型

国内可看智星云、共绩算力、AutoDL 这类按小时租的算力平台；海外可看 vast.ai、ONIE、SynpixCloud 等。企业云（阿里云/腾讯云/火山引擎）也能开，但通常流程更重、价格更高。

2026-11 的参考价：国内大约 **¥7–12/卡·小时**，海外大约 **$1–3/卡·小时**，具体以下单页和库存为准。这个项目训练一轮通常几十到一百多元，不需要包月。

> 价格和库存会变，先按“能随时关机、按小时计费”选，不要一上来买长周期。

---

## 3. 开机后的 10 分钟验收

SSH 上去后，先不要装任何东西，先验卡：

```bash
nvidia-smi
nvidia-smi --query-gpu=name,memory.total,compute_cap,driver_version \
  --format=csv
```

验收标准：

```text
name           : NVIDIA RTX 6000D / NVIDIA RTX PRO 6000D
memory.total   : 86016 MiB 左右（84GB）
compute_cap    : 12.0
driver_version : 570 以上
```

再看机器资源：

```bash
df -h
free -g
nproc
python3 --version
```

如果 `memory.total` 是 48GB 左右、`compute_cap` 是 8.9，说明租错卡了，直接关机换机型，不要继续装环境。

如果 `nvidia-smi` 的 CUDA Version 低于 12.8，或者驱动低于 570，先让平台换镜像/升级驱动；不要用 cu121 的 torch 硬跑，后面 bitsandbytes 和 vLLM 都会报 kernel 不兼容。

---

## 4. 上传训练包

在本地 PowerShell 里执行（把端口和 IP 换成平台给你的）：

```powershell
scp -P 22 "D:/Study/workspace/service/finetune_bundle.tar.gz" root@<GPU_IP>:/root/
```

登录：

```bash
ssh -p 22 root@<GPU_IP>
```

解压到固定目录：

```bash
mkdir -p /root/ai-service
tar -xzf /root/finetune_bundle.tar.gz -C /root/ai-service
cd /root/ai-service
```

确认目录结构：

```bash
find finetune -maxdepth 3 -type f | sort | head -30
```

确认数据条数：

```bash
wc -l finetune/data/out/final/train.jsonl \
      finetune/data/out/final/val.jsonl \
      finetune/data/out/final/test.jsonl
```

预期：

```text
1817 finetune/data/out/final/train.jsonl
184  finetune/data/out/final/val.jsonl
369  finetune/data/out/final/test.jsonl
```

如果平台有数据盘（例如 `/root/autodl-tmp`），把 HF 缓存和模型放到数据盘，系统盘只放代码；训练输出默认在 `finetune/outputs`，adapter 很小，系统盘够用即可：

```bash
mkdir -p /root/autodl-tmp/hf-cache
```

没有数据盘就统一放在 `/root` 下，但先确认 `df -h /root` 剩余空间 ≥ 150GB。

---

## 5. 安装训练环境

### 5.1 Python 3.12

先看镜像有没有 3.12：

```bash
python3.12 --version
```

如果没有：

```bash
sudo apt update
sudo apt install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt install -y python3.12 python3.12-venv python3.12-dev
```

如果登录用户就是 root 且镜像里没有 `sudo`，把上面命令里的 `sudo` 去掉即可。如果镜像自带 conda，也可以直接：

```bash
conda create -n train python=3.12 -y
conda activate train
```

后面建 venv 的步骤可以跳过，直接从 5.3 开始装 PyTorch。

### 5.2 建训练 venv

训练和推理用两个独立 venv，避免 vLLM 和训练依赖打架。

```bash
cd /root/ai-service
python3.12 -m venv .venv-train
source .venv-train/bin/activate
pip install -U pip
```

> 如果你要复用镜像预装的 `torch 2.12.1+cu130`，注意普通 `venv` 是干净环境，**不会继承**系统/conda 里的 torch。两种做法：直接用原来的 conda 环境装缺的包；或者用 `python -m venv --system-site-packages .venv-train`（这里的 `python` 必须是能看到 2.12.1 的那个解释器）。否则就按 5.3 在 venv 里装 cu128 的 torch。

### 5.3 先装 cu128 的 PyTorch

Blackwell sm_120 必须用 cu128 轮子：

```bash
pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 \
  --index-url https://download.pytorch.org/whl/cu128
```

再装训练依赖：

```bash
pip install -r finetune/train/requirements-train.txt
```

如果这里报 `Could not find a version that satisfies the requirement torch>=2.7 (from versions: none)`，说明当前 pip 源（比如阿里云镜像）没有给你当前 Python/平台可用的 torch 轮子，不是 torch 版本写错了。两种处理：

```bash
# 情况一：当前环境已经有 torch 2.12.1+cu130，只装其余依赖
pip install "transformers>=4.51" "peft>=0.13" "bitsandbytes>=0.46" "accelerate>=1.0" pyyaml

# 情况二：干净 venv，先从 PyTorch 官方 cu128 索引装 torch
pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 \
  --index-url https://download.pytorch.org/whl/cu128
pip install -r finetune/train/requirements-train.txt
```

阿里云镜像可以用来装 transformers/peft 等小包，但 torch 这种大轮子建议直接用官方索引。

验证：

```bash
python - <<'PY'
import torch
print("torch:", torch.__version__)
print("cuda:", torch.version.cuda)
print("available:", torch.cuda.is_available())
print("device:", torch.cuda.get_device_name(0))
print("capability:", torch.cuda.get_device_capability(0))
print("arch_list:", torch.cuda.get_arch_list())
PY
```

期望看到 `2.7.x`、`12.8`、`True`、`(12, 0)`，并且 `arch_list` 里有 `sm_120`。

再验证 bitsandbytes：

```bash
python -c "import bitsandbytes as bnb; print('bnb', bnb.__version__)"
```

要求 `≥ 0.46`。

### 5.3.1 镜像预装的 PyTorch 不是 cu128 怎么办

很多云镜像是 **PyTorch 1.13.2 + CUDA 11.x**，也有镜像预装 **PyTorch 2.12.1+cu130**，或者 `nvidia-smi` 显示 **CUDA Version 13.2**。按下面判断：

- `PyTorch 1.13.2` 太老：Qwen3 需要 `transformers>=4.51`，vLLM 0.10+ 要求 torch 2.7+，bitsandbytes 0.46+ 也不支持 1.13；Blackwell sm_120 更没有对应 kernel。新建 `.venv-train` 按 5.3 装 torch 2.7.1 cu128，系统环境不要动。
- `PyTorch 2.12.1+cu130` 本身够新，**只要 `torch.cuda.get_arch_list()` 里有 `sm_120`，且 bitsandbytes 能正常跑 4bit kernel，就可以直接用**，不必降级。如果要把它装进干净 venv，从 PyTorch 官方 cu130 索引装（不要走阿里云）：
  ```bash
  pip install torch==2.12.1+cu130 --index-url https://download.pytorch.org/whl/cu130
  ```
  然后只装其余训练依赖，见下面的 `transformers/peft/bitsandbytes/...` 命令。如果 bitsandbytes 报 `no kernel image` 或 CUDA 13 不兼容，再新建一个 cu128 venv 退回 torch 2.7.1。
- `nvidia-smi` 里的 `CUDA Version: 13.2` 是驱动支持的运行时上限，不是 PyTorch 版本。驱动向下兼容，装 cu128 的 torch 也可以正常跑；不要去找“cu132 的 PyTorch”，没有这个组合，vLLM/bitsandbytes 的轮子也对不上。
- 如果 `torch.__version__` 是 `2.x+cu13x` 但 arch list 里没有 `sm_120`，说明这个轮子不是给 Blackwell 编的，换 cu128 轮子。

判断命令：

```bash
python - <<'PY'
import torch
print("torch:", torch.__version__)
print("torch cuda:", torch.version.cuda)
print("available:", torch.cuda.is_available())
print("capability:", torch.cuda.get_device_capability(0) if torch.cuda.is_available() else None)
print("arch:", torch.cuda.get_arch_list())
PY

nvidia-smi --query-gpu=name,memory.total,compute_cap,driver_version --format=csv
```

bitsandbytes 4bit kernel 测试（不加载模型，几秒出结果）：

```bash
python - <<'PY'
import torch
import bitsandbytes as bnb
from bitsandbytes.functional import quantize_4bit, dequantize_4bit

print("bnb:", bnb.__version__)
x = torch.randn(1024, 1024, device="cuda", dtype=torch.bfloat16)
q = quantize_4bit(x, quant_type="nf4")
y = dequantize_4bit(q, quant_type="nf4")
print("mean_abs_err:", (x - y).abs().mean().item())
PY
```

能打印出一个很小的 `mean_abs_err` 就说明 4bit kernel 正常。如果 `nvidia-smi` 正常但 `torch.cuda.is_available()` 是 `False`，或者这里报 `no kernel image is available`，基本就是 torch/bitsandbytes 与 sm_120 不匹配，换 cu128 轮子即可。

### 5.4 设置镜像和缓存

写入 `~/.bashrc`，避免每次新开 SSH 都丢：

```bash
cat >> ~/.bashrc <<'EOF'
export HF_ENDPOINT=https://hf-mirror.com
export HF_HOME=/root/autodl-tmp/hf-cache
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
EOF
source ~/.bashrc
```

如果机器没有 `/root/autodl-tmp`，把 `HF_HOME` 改成 `/root/hf-cache`，并确保磁盘够。

### 5.5 预下载 Qwen3-32B

不要等训练脚本第一次运行时才下载，先单独下完，看看磁盘和网络。

```bash
pip install -U "huggingface_hub[cli]" hf-transfer
export HF_HUB_ENABLE_HF_TRANSFER=1

mkdir -p /root/autodl-tmp/hf-cache
hf download Qwen/Qwen3-32B
```

如果 `hf` 命令不存在，用：

```bash
huggingface-cli download Qwen/Qwen3-32B
```

模型会落在 `HF_HOME` 指向的缓存里，训练和 vLLM 都复用同一份，不会重复占 64GB。检查体积：

```bash
du -sh /root/autodl-tmp/hf-cache
```

大约 64GB。`finetune/train/config.yaml` 里的 `model_name_or_path: Qwen/Qwen3-32B` 不用改，只要训练和推理都在同一个 `HF_HOME` 下执行即可。

如果下载报 401/403，说明模型需要登录：

```bash
hf auth login
```

> 也可以加 `--local-dir /root/autodl-tmp/models/Qwen3-32B` 固定目录，但缓存和本地目录可能各存一份，磁盘要准备到 200GB；空间紧就用上面的缓存方式。

---

## 6. 10 步冒烟（必做）

先确认没有别的进程占卡：

```bash
nvidia-smi
```

然后跑 10 步：

```bash
cd /root/ai-service
source .venv-train/bin/activate

PYTHONPATH=. python finetune/train/train_sft.py \
  --config finetune/train/config.yaml \
  --max-steps 10 \
  --output-dir finetune/outputs/smoke-10step
```

另开一个 SSH 窗口监控：

```bash
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu \
  --format=csv -l 5
```

验收：

- 不 OOM；
- 显存占用大约 50–70GB（10 步冒烟可能略低）；
- loss 是有限值，整体趋势向下；起始值在 1–3 之间都正常；
- 10 步后 `finetune/outputs/smoke-10step/` 下有 `adapter_model.safetensors`、`adapter_config.json`。

查看产物：

```bash
ls -lh finetune/outputs/smoke-10step
```

### 如果 OOM

84GB 卡正常不会 OOM。先检查是不是有别的进程占卡：

```bash
nvidia-smi
```

如果是 48GB 卡，或者确实 OOM，**不要直接把 `max_seq_length` 改成 4096 就重跑**。当前 `dataset.py` 对超过 `max_seq_length` 的样本会直接抛 `ValueError`，而最终数据最长是 6,055 token，改成 4096 会在第一条长样本处失败。

正确做法二选一：

1. 换回 84GB 卡；或
2. 先按 4096 过滤训练集，明确接受丢掉长样本，再改 `max_seq_length: 4096`。

临时缓解还可以试：

```bash
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
```

但这不是 48GB 卡的长期解决方案。

### 如果 loss 是 NaN

把 `finetune/train/config.yaml` 的 `learning_rate` 从 `1.0e-4` 降到 `5.0e-5`，重跑冒烟。

---

## 7. 正式训练

用 `tmux`，避免 SSH 断线把训练杀掉（没有就 `apt install -y tmux`）：

```bash
tmux new -s train
cd /root/ai-service
source .venv-train/bin/activate
mkdir -p finetune/outputs

PYTHONPATH=. python finetune/train/train_sft.py \
  --config finetune/train/config.yaml \
  2>&1 | tee finetune/outputs/train.log
```

按 `Ctrl+B`，再按 `D` 退出 tmux；重新进入：

```bash
tmux attach -t train
```

如果你不想用 tmux，也可以：

```bash
mkdir -p finetune/outputs
nohup env PYTHONPATH=. python finetune/train/train_sft.py \
  --config finetune/train/config.yaml \
  > finetune/outputs/train.log 2>&1 &
tail -f finetune/outputs/train.log
```

### 7.1 看训练是否正常

日志开头应出现类似：

```text
Num examples = 1,817
Total train batch size = 8
Total optimization steps = 227
```

`Total train batch size = per_device_train_batch_size × gradient_accumulation_steps = 1 × 8`。

保持 `per_device_train_batch_size: 1`。84GB 卡把它改成 2 时显存可能接近 75GB，容易把余量吃光，先用默认配置跑通。

监控：

```bash
grep -E "loss|eval_loss|learning_rate" finetune/outputs/train.log | tail -20
nvidia-smi
```

正常情况下 loss 会从 1–3 缓慢下降并波动；显存稳定在 50–70GB；GPU 利用率大部分时间在高位。

### 7.2 估算还要多久

看日志里的 `train_samples_per_second` 或每 10 步的耗时，用下面公式估算：

```text
剩余小时 ≈ 剩余 optimizer step × 每步秒数 / 3600
```

1,817 条、梯度累积 8，总共约 227 步。不要在 10 步冒烟时用“10 步耗时 × 227”直接外推得太死，前几步包含编译/缓存，通常会偏慢。

### 7.3 产物

训练结束后：

```bash
ls -lh finetune/outputs/qwen3-32b-cs-lora
```

应包含：

```text
adapter_model.safetensors
adapter_config.json
tokenizer.json
tokenizer_config.json
special_tokens_map.json
...
```

检查 LoRA 参数：

```bash
python - <<'PY'
import json
p = "finetune/outputs/qwen3-32b-cs-lora/adapter_config.json"
c = json.load(open(p))
print("r =", c["r"])
print("alpha =", c["lora_alpha"])
print("dropout =", c["lora_dropout"])
print("targets =", c["target_modules"])
PY
```

期望 `r=64`、`alpha=128`、`dropout=0.05`，target 包含 q/k/v/o/gate/up/down。

> 不要用抢占式/竞价实例跑正式训练。当前 `train_sft.py` 没有暴露 `--resume_from_checkpoint`，实例被回收后虽然 checkpoint 还在，但脚本不会自动从断点续训，需要你手动加恢复逻辑或重跑。

---

## 8. 起 vLLM 服务

训练完不要急着关机，接下来要用同一张卡做推理和评测。**先确认训练进程已经结束**，不要让训练和 vLLM 同时占卡。

### 8.1 建推理 venv

```bash
cd /root/ai-service
python3.12 -m venv .venv-serve
source .venv-serve/bin/activate
pip install -U pip
pip install -r finetune/train/requirements-serve.txt
```

如果 vLLM 安装时把 torch 换成了不匹配的版本，先确认：

```bash
python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_capability(0))"
```

仍要是 cu128 / `(12, 0)`。有问题就按 vLLM 官方 cu128 安装方式重装，不要混用训练 venv。

### 8.2 生成 API Key

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

把输出记下来，后面 `.env` 要填同一个值。

### 8.3 启动

用 tmux：

```bash
tmux new -s serve
cd /root/ai-service
source .venv-serve/bin/activate

export HF_HOME=/root/autodl-tmp/hf-cache

API_KEY='<刚才生成的随机串>' \
MODEL=Qwen/Qwen3-32B \
ADAPTER=finetune/outputs/qwen3-32b-cs-lora \
MAX_MODEL_LEN=8192 \
bash finetune/train/serve_vllm.sh
```

脚本会同时暴露两个模型名：

- `qwen3-32b-base`：未微调基座，用于对照；
- `qwen3-32b-cs`：挂了 LoRA 的微调模型，用于正式评测。

### 8.4 本机验证

首次启动要加载 64GB 权重，可能还要编译 CUDA graph，等 2–5 分钟是正常的。然后：

```bash
curl -s http://127.0.0.1:8000/v1/models \
  -H "Authorization: Bearer <API_KEY>" | python -m json.tool
```

应看到两个 model id。如果只看到一个，检查 `--enable-lora` 和 `ADAPTER` 路径。

### 8.5 网络：优先 SSH 隧道

不要一上来把 8000 全公网开放。更安全的做法是在本地 PowerShell 建隧道：

```powershell
ssh -p 22 -L 18000:127.0.0.1:8000 root@<GPU_IP>
```

然后本地 `ai-service` 用：

```ini
LLM_BASE_URL=http://127.0.0.1:18000/v1
```

隧道窗口要保持打开。只有确实需要远程直连时，才在安全组里只放行你自己的出口 IP 到 8000。

> 如果本地 ai-service 跑在 Docker 里，`127.0.0.1` 指的是容器自己，要改成 `host.docker.internal`（Windows/Mac Docker Desktop）或宿主机 IP。

---

## 9. 本地 ai-service 接入与评测

### 9.1 先备份 `.env`

```powershell
cd D:\Study\workspace\service\ai-service
Copy-Item .env .env.bak-before-qwen
```

### 9.2 改成评测配置

```ini
LLM_PROVIDER=qwen
LLM_BASE_URL=http://127.0.0.1:18000/v1
LLM_MODEL=qwen3-32b-base
LLM_API_KEY=<和 GPU 上一致的 API_KEY>
LLM_TIMEOUT_SECONDS=120

ECOMMERCE_MODE=fixture
TOOL_SCOPE_MODE=static
JEV_ENABLED=false
JEV_HANDOFF_ENABLED=false
```

说明：

- 先用 `qwen3-32b-base` 跑基线，再切 `qwen3-32b-cs`，这样两组结果可比。
- `LLM_TIMEOUT_SECONDS` 从 30 调到 120，32B 多轮评测不容易超时。
- 每次改 `.env` 后要重启本地 ai-service，Settings 是在启动时读取的。

### 9.3 单轮冒烟

```powershell
cd D:\Study\workspace\service\ai-service
$env:PYTHONPATH="."
python finetune/eval/smoke_agent.py "我上周买的鞋还没到，顺便退了吧"
```

检查：

- 有 `intent` / `slots` / `conflicts` / `reply_type`；
- 工具调用和页面动作合理；
- 输出里没有 `<think>` 泄漏；
- 没有把“转人工”误触发或漏触发。

### 9.4 跑测试集

基线：

```powershell
python finetune/eval/run_eval.py --split test --mode raw --label base-qwen32b --concurrency 2
```

然后把 `.env` 的 `LLM_MODEL` 改成：

```ini
LLM_MODEL=qwen3-32b-cs
```

重启 ai-service，再跑：

```powershell
python finetune/eval/run_eval.py --split test --mode raw --label sft-qwen32b --concurrency 2
```

报告在：

```text
finetune/eval/reports/
```

对比两个 JSON 的 `summary`，重点看：

- intent / slots 的准确率；
- 工具调用序列是否匹配；
- 页面动作是否正确；
- 转人工召回与误转；
- 错误承诺/禁说内容；
- 多轮场景的完成率。

`--concurrency 2` 是保守值；如果 vLLM 显存和吞吐都够，可以试 4，但不要一上来开 16，容易把 KV cache 打满。

### 9.5 通过后再切生产

评测通过后，再考虑：

```ini
ECOMMERCE_MODE=live
JEV_ENABLED=true
JEV_HANDOFF_ENABLED=true
```

回滚只需要把 `LLM_PROVIDER`、`LLM_BASE_URL`、`LLM_MODEL` 改回 DeepSeek，重启 ai-service。

---

## 10. 收尾：下载产物、关机、别丢数据

### 10.1 下载 adapter 和日志

在本地 PowerShell：

```powershell
scp -P 22 -r root@<GPU_IP>:/root/ai-service/finetune/outputs/qwen3-32b-cs-lora `
  "D:/Study/workspace/service/ai-service/finetune/outputs/"

scp -P 22 root@<GPU_IP>:/root/ai-service/finetune/outputs/train.log `
  "D:/Study/workspace/service/ai-service/finetune/outputs/"
```

### 10.2 可选：合并 LoRA

一般不需要合并。vLLM 可以直接加载 adapter。确要导出独立权重时：

```bash
cd /root/ai-service
source .venv-train/bin/activate
PYTHONPATH=. python finetune/train/merge_lora.py \
  --base Qwen/Qwen3-32B \
  --adapter finetune/outputs/qwen3-32b-cs-lora \
  --output finetune/outputs/qwen3-32b-cs-merged
```

注意：`merge_lora.py` 在 CPU 上加载 bf16 32B，需要约 64GB 内存和额外 64GB 磁盘。16GB 内存的机器不要做这一步。

### 10.3 关机

确认 adapter、训练日志、评测报告都已下载后，再关机/释放实例。注意：

- “关机”不等于“删实例”，很多平台关机后仍收数据盘费用；
- “释放/删除”前确认快照或下载完成；
- 如果平台支持自定义镜像/快照，可以在环境装好后先做一次快照，下次直接恢复，省 1–2 小时。

---

## 11. 常见问题速查

| 现象 | 原因 | 处理 |
|---|---|---|
| `no kernel image is available` | torch 不是 cu128，或 bitsandbytes 太旧 | 重装 torch 2.7+ cu128；升级 bitsandbytes ≥0.46 |
| `nvidia-smi` 显示 48GB / compute 8.9 | 租成了 RTX 6000 Ada | 关机换 84GB RTX 6000D |
| `TrainingArguments.__init__() got an unexpected keyword argument 'warmup_ratio'` | 装到了 transformers 5.x，5.x 移除了 `warmup_ratio` | `pip install "transformers>=4.51,<5"` 后重跑 |
| `Could not find a version that satisfies torch>=2.7 (from versions: none)` | 阿里云等镜像没有当前 Python/平台可用的 torch 轮子，或 venv 看不到预装 torch | 已有 torch 就只装其余依赖；否则先从 `https://download.pytorch.org/whl/cu128` 装 torch，再跑 requirements |
| 训练 OOM | 不是 84GB 卡，或有别的进程占卡 | 先 `nvidia-smi`；确认单卡 84GB；不要盲目改 4096 |
| 改 `max_seq_length: 4096` 后报 `ValueError` | 数据里有 6,055 token 的长样本 | 先过滤长样本，或换回 6144/84GB |
| loss 为 NaN | 学习率偏高/数据异常 | 先把 lr 降到 5e-5，重跑冒烟 |
| HF 下载很慢/超时 | 没走镜像 | `export HF_ENDPOINT=https://hf-mirror.com`，用 `hf download` 重试 |
| vLLM 起不来，attention kernel 报错 | vLLM 版本旧/不是 cu128 | 升级 vLLM；仍失败就在 `serve_vllm.sh` 的 `ARGS` 里临时加 `--enforce-eager` 排查 |
| vLLM OOM | 8192 上下文 + 并发太大 | `MAX_MODEL_LEN=6144`，降低评测并发 |
| vLLM 报 tool parser | 启动参数缺工具解析 | 确认脚本含 `--enable-auto-tool-choice --tool-call-parser hermes` |
| 输出带 `<think>` | 请求没关 thinking | ai-service 的 qwen 分支应传 `enable_thinking=false`；直连 vLLM 时在请求里加 `chat_template_kwargs` |
| 微调没生效 | `.env` 还指向 base | `LLM_MODEL` 必须是 `qwen3-32b-cs`，重启 ai-service |
| 本地连不上 8000 | 安全组/隧道/服务未监听 | 先 `ss -lntp | grep 8000`，再查隧道和安全组 |
| 评测很慢 | 369 条多轮 + 并发 1 | 保持 `--concurrency 2`，确认 vLLM GPU 利用率；不要盲目开高并发 |

---

## 12. 最终检查清单

租卡前：

- [ ] 确认是 RTX 6000D / RTX PRO 6000D **84GB**，不是 48GB Ada
- [ ] 内存 ≥32GB（建议 64GB），磁盘 ≥150GB
- [ ] 驱动 ≥570，CUDA ≥12.8
- [ ] 按小时计费，非抢占式
- [ ] 训练包已打包，且不含 `.env`

训练前：

- [ ] `nvidia-smi` 验收通过（84GB / 12.0）
- [ ] `wc -l` 得到 1817 / 184 / 369
- [ ] torch 是 cu128，`arch_list` 有 sm_120
- [ ] bitsandbytes ≥0.46
- [ ] Qwen3-32B 已完整下载（约 64GB）
- [ ] 10 步冒烟通过，loss 有限且显存 <75GB

训练后：

- [ ] `adapter_config.json` 里 r=64 / alpha=128 / dropout=0.05
- [ ] `adapter_model.safetensors` 存在
- [ ] 训练日志和 loss 曲线已保存
- [ ] vLLM `/v1/models` 能看到 base 和 cs 两个模型
- [ ] 本地 smoke_agent 没有 `<think>` 泄漏
- [ ] base 与 sft 两组 test 评测报告都已生成
- [ ] adapter、日志、报告已下载到本地
- [ ] 确认可以关机/释放，不会丢数据

---

## 参考

- RTX 6000D 规格与云租用参考：[vast.ai](https://cloud.vast.ai/?gpu_option=rtx+6000d&gpuModelNames=rtx6000d)、[ONIE](https://onie.net/zh-tw/gpu-cloud/rtx-6000d)、[SynpixCloud](https://www.synpixcloud.com/zh/gpus/rtx-pro-6000d-84g)
- 国内算力平台参考：[智星云](https://www.ai-galaxy.cn/article/71.html)、[算力.ai 比价](https://www.suanli.ai/gpu/29632)
