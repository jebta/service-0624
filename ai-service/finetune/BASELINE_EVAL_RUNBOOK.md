# 基线评测 Runbook（Qwen3-32B base vs LoRA）

> 目标：用同一份 369 条 test，对比未微调 `qwen3-32b-base` 和微调后 `qwen3-32b-cs`。
>
> 训练已完成，GPU 上只需起 vLLM；本地只需 Python 环境 + PostgreSQL + SSH 隧道，不需要启动 8000/8001/8002/Redis/Jev。

## 0. 先确认 adapter 路径

GPU 上：

```bash
cd /root/ai-service
find /root/ai-service -name adapter_config.json | sort
```

正常应该是：

```text
/root/ai-service/finetune/outputs/qwen3-32b-cs-lora/adapter_config.json
```

如果不是这个路径，后面所有 `ADAPTER=...` 都换成实际路径。

确认 adapter 完整：

```bash
ls -lh /root/ai-service/finetune/outputs/qwen3-32b-cs-lora
```

应有 `adapter_model.safetensors` 和 `adapter_config.json`。

---

## 1. GPU 上：确认环境

```bash
conda activate base
cd /root/ai-service

python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_capability(0))"
```

期望：

```text
2.12.1 13.0 (12, 0)
```

确认没有训练进程占卡：

```bash
pgrep -af train_sft.py
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
```

---

## 2. GPU 上：安装 vLLM（已安装则跳过）

```bash
python -c "import vllm; print(vllm.__version__)"
```

如果报 `No module named 'vllm'`：

```bash
pip install --only-binary=:all: vllm \
  -i https://mirrors.cloud.tencent.com/pypi/simple
```

如果腾讯云慢，换：

```bash
pip install --only-binary=:all: vllm \
  -i https://pypi.org/simple
```

装完再次确认：

```bash
python -c "import torch, vllm; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_capability(0), vllm.__version__)"
```

注意：vLLM 可能改动 base 里的 torch/transformers。训练已经结束、adapter 已保存，所以现在可以接受；如果以后要重新训练，建议另建环境，或记录当前版本。

---

## 3. GPU 上：启动 vLLM（base + LoRA）

生成 API Key：

```bash
export API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
echo "$API_KEY"
```

把输出记下来，本地 `.env` 要用同一个值。

```bash
export MODEL=/root/autodl-tmp/models/Qwen3-32B
export ADAPTER=/root/ai-service/finetune/outputs/qwen3-32b-cs-lora
export MAX_MODEL_LEN=8192

cd /root/ai-service
nohup bash finetune/train/serve_vllm.sh > finetune/outputs/vllm.log 2>&1 &
echo $! > finetune/outputs/vllm.pid
```

首次加载 64GB 权重，等 2–5 分钟：

```bash
tail -f finetune/outputs/vllm.log
```

看到 vLLM 启动完成后，另开窗口验证：

```bash
curl -s http://127.0.0.1:8000/v1/models \
  -H "Authorization: Bearer $API_KEY" | python -m json.tool
```

必须看到两个 id：

```text
qwen3-32b-base
qwen3-32b-cs
```

只看到一个，检查 `ADAPTER` 路径和 `--enable-lora` 参数。

---

## 4. 本地：建 SSH 隧道

本地 PowerShell：

```powershell
ssh -p 22 -L 18000:127.0.0.1:8000 root@<GPU_IP>
```

窗口保持打开。关掉隧道，本地就连不上 vLLM。

如果 18000 被占用，换 18001，后面 `.env` 也改。

---

## 5. 本地：确认 Python 环境和数据库

```powershell
cd D:\Study\workspace\service\ai-service
.\.venv\Scripts\Activate.ps1
```

如果 PowerShell 禁止执行脚本，直接用：

```powershell
.\.venv\Scripts\python.exe -V
```

后面所有 `python` 都可以换成 `.\.venv\Scripts\python.exe`。

确认数据库通：

```powershell
Test-NetConnection 192.168.200.166 -Port 5432
```

`TcpTestSucceeded : True` 才能跑评测。不通就先启动 PostgreSQL，或改 `.env` 的 `AI_DATABASE_URL`。

不需要启动 8000/8001/8002/Redis/Jev。`run_eval.py` 在本地进程内直接调用 agent，只写 PostgreSQL。

---

## 6. 本地：备份并修改 `.env`

```powershell
cd D:\Study\workspace\service\ai-service
Copy-Item .env .env.bak-before-eval
```

改成：

```ini
LLM_PROVIDER=qwen
LLM_BASE_URL=http://127.0.0.1:18000/v1
LLM_MODEL=qwen3-32b-base
LLM_API_KEY=<第 3 步生成的 API_KEY>
LLM_TIMEOUT_SECONDS=120

ECOMMERCE_MODE=fixture
TOOL_SCOPE_MODE=static
JEV_ENABLED=false
JEV_HANDOFF_ENABLED=false
```

不需要重启 FastAPI，因为 `run_eval.py` 是独立脚本，每次启动都会重新读 `.env`。

---

## 7. 本地：先跑 10 条冒烟

```powershell
cd D:\Study\workspace\service\ai-service
$env:PYTHONPATH="."

python finetune/eval/run_eval.py `
  --split test --mode raw --label base-smoke --limit 10 --concurrency 1
```

检查：

- 没有大面积 `error`；
- 返回里有 `intent` / `slots` / `conflicts` / `reply_type`；
- 没有 `<think>` 泄漏；
- 报告写到 `finetune/eval/reports/`。

---

## 8. 本地：跑完整基线

```powershell
python finetune/eval/run_eval.py `
  --split test --mode raw --label base-qwen32b --concurrency 2
```

369 条，多轮，大约 20–60 分钟。

报告：

```text
finetune/eval/reports/base-qwen32b-<时间戳>.json
```

---

## 9. 本地：切 LoRA 跑对照

只改 `.env` 一行：

```ini
LLM_MODEL=qwen3-32b-cs
```

不用重启服务，直接新开一个进程跑：

```powershell
python finetune/eval/run_eval.py `
  --split test --mode raw --label sft-qwen32b --concurrency 2
```

两次必须用同一份 test、同一个 `--concurrency`，只改模型名。

报告：

```text
finetune/eval/reports/sft-qwen32b-<时间戳>.json
```

---

## 10. 对比两份报告

```powershell
@'
import glob, json
for p in sorted(glob.glob("finetune/eval/reports/*.json")):
    r = json.load(open(p, encoding="utf-8"))
    if "smoke" in r.get("label", ""):
        continue
    print("=" * 80)
    print(r["label"], "samples:", r["samples"])
    print(json.dumps(r["summary"], ensure_ascii=False, indent=2)[:1500])
'@ | python -
```

重点比较：

- intent / slots 准确率；
- 工具调用序列匹配；
- 页面动作正确率；
- 转人工召回与误转；
- 错误承诺/禁说内容；
- 多轮完成率。

---

## 11. 收尾

停止 vLLM：

```bash
kill $(cat /root/ai-service/finetune/outputs/vllm.pid)
```

下载报告和 adapter：

```powershell
scp -P 22 -r root@<GPU_IP>:/root/ai-service/finetune/outputs/qwen3-32b-cs-lora `
  "D:/Study/workspace/service/ai-service/finetune/outputs/"

scp -P 22 "root@<GPU_IP>:/root/ai-service/finetune/eval/reports/*.json" `
  "D:/Study/workspace/service/ai-service/finetune/eval/reports/"
```

确认下载完成后再关机/释放实例。

---

## 常见问题

| 现象 | 处理 |
|---|---|
| 本地 `connect refused` | 隧道没开、端口写错，或 vLLM 没监听 8000 |
| `/v1/models` 只有一个模型 | `ADAPTER` 路径不对，或启动没带 `--enable-lora` |
| 评测报数据库连接错误 | `AI_DATABASE_URL` 不通，先 `Test-NetConnection`，再检查 Postgres |
| 大量超时 | 把 `LLM_TIMEOUT_SECONDS` 调到 180，`--concurrency` 降到 1 |
| 输出带 `<think>` | 确认 `.env` 的 `LLM_MODEL` 是 qwen 分支，adapter 里 `enable_thinking=false` |
| 微调没生效 | `.env` 还写 `qwen3-32b-base`，或没重新跑 `run_eval.py` |
| 报告里 `error` 很多 | 先跑 `--limit 10` 看第一条错误，再全量 |
