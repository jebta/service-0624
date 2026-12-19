# ai-service 客服模型微调（finetune）

用 Qwen3-32B + QLoRA 微调一个电商客服 Agent 模型，目标是通过 `.env` 切换替换
`ai-service` 当前的主 LLM（deepseek-flash）。本目录包含三条链路：

```
数据生产   fixture → scenarios → planner → generate_dialogue → build_dataset → data/out/final/*.jsonl
训练       data/out/final/*.jsonl + data/out/tools.json → dataset.py → train_sft.py → LoRA adapter
评测       data/out/final/test.jsonl → run_eval.py → eval/reports/*.json
```

训练链（`train/`）不依赖 `ai-service` 后端；只有数据生产中的 `planner`、`build_dataset`
会 import `atguigu` 的 schema 与工具定义，保证训练标签与线上一致。

## 当前状态（2026-11-25）

| 项目 | 状态 |
|---|---|
| 数据集 | 已定稿 2,370 条：train 1,817 / val 184 / test 369 |
| 训练 | 已在 RTX 6000D 上完成 4bit QLoRA，adapter 位于 GPU 机器的 `finetune/outputs/qwen3-32b-cs-lora` |
| 基线评测 | Qwen3-32B base，test 369 条，`mode=raw`，报告 `eval/reports/base-qwen32b-20261125-111416.json` |
| 微调评测 | Qwen3-32B + LoRA，test 369 条，`mode=raw`，报告 `eval/reports/sft-qwen32b-20261125-115511.json` |
| 结论 | 结构化字段显著提升，但**工具调用召回从 79.7% 掉到 20.8%**，当前模型不能直接替换生产 LLM |

关键对比（完整分析见 `eval/reports/base-vs-sft-analysis-20261125.md`）：

| 指标 | base | SFT |
|---|---:|---:|
| 格式合法率 | 98.98% | 100% |
| 意图 micro-F1 | 90.28 | 95.01 |
| 槽位五字段全对 | 49.69% | 92.90% |
| 冲突识别 | 93.28% | 97.57% |
| 转人工召回 | 70.21% | 95.74% |
| 工具集合完全一致 | 54.38% | 29.01% |
| 工具级 recall | 79.66% | **20.79%** |

## 目录速览

```
finetune/
├── README.md                    # 本文件：目录与文件说明、常用命令
├── PLAN.md                      # 微调实施方案 v1.0（目标、验收红线、生产代码改动面）
├── CODE_TOUR.md                 # 代码导览：数据怎么来 → 训练在哪 → 评测在哪
├── GPU_RENTAL_RUNBOOK.md        # GPU 租用 + 训练 + 起服务的完整操作手册
├── BASELINE_EVAL_RUNBOOK.md     # base vs LoRA 评测操作手册
├── dataset-gap-analysis.md      # 原始 500 条的覆盖缺口分析
├── dataset-expansion-plan.md    # A1–A15 扩展计划（规划文档）
├── dataset-quality-report.md    # 修正前的数据质量审查基线
├── dataset-quality-fix-report.md# 质量修正结果与复审（当前质量口径以此为准）
├── .gitignore                   # 忽略 __pycache__、data/out/、outputs/
├── data/                        # 数据生产链路
├── eval/                        # 离线评测
└── train/                       # 训练与推理服务
```

下文路径未特别说明时均相对 `finetune/`；`atguigu/...` 与命令中的 `finetune/...` 相对
`ai-service/` 根目录。

## data/：数据是怎么造出来的

### 顶层脚本

| 文件 | 作用 |
|---|---|
| `data/taxonomy.py` | 意图/槽位/技能映射的单一事实源。数据生成、校验、指标计算都从这里取规则；意图与槽位枚举直接复用生产 `atguigu.agent.llm.output`。 |
| `data/scenarios.py` | 确定性生成原始 500 条场景规格（14 种 pattern，seed=42），只描述意图、槽位、缺失、冲突、情绪、轮次，不含自然语言。 |
| `data/planner.py` | 把场景规格转成规则化的对话计划：每轮调哪些工具、fixture 返回什么、最终 `AgentOutput` 标签。标签不靠模型猜，这是数据可信的来源。 |
| `data/generate_dialogue.py` | 调 DeepSeek 只生成「用户话术」和「客服话术」，并校验槽位引用、禁止越权承诺；不合格重试。支持 `--resume`。 |
| `data/build_dataset.py` | 把场景 + 计划 + 话术拼成多轮 `messages` 与 `supervision`，输出 JSONL；同时从生产工具目录导出 `data/out/tools.json`。 |
| `data/finalize_dataset.py` | 合并原始 500 条与扩展数据，按 `sample_id` 去重、重新切分 90/10，写出 `data/out/final/`。缺少中间批次时会拒绝覆盖 final。 |
| `data/quality_review.py` | 只读质量审查：格式、标签、业务规则、完全重复、Jaccard 重复、同质化，输出 `data/out/quality_review.json`。 |
| `data/audit_final.py` | 最终数据集审计：工具名/参数、页面动作白名单、订单/商品/用户存在性、生产 `validate_answer`、supervision 一致性，输出 `data/out/final/audit_report.json`。 |
| `data/fixture_client.py` | 基于 fixture 的电商客户端，返回结构与线上 `ecommerce-service` 一致（`success/code/message/data`），供数据生成和离线评测使用。 |

### data/fixture/：确定性的合成世界

| 文件 | 作用 |
|---|---|
| `data/fixture/build_fixture.py` | 生成 fixture 的脚本，固定 seed=42，重复执行结果一致。 |
| `data/fixture/_summary.json` | 脚本生成的规模统计与边界案例索引（如无物流订单、已取消订单、下架/售罄商品）。 |
| `data/fixture/products.json` | 30 个商品，含在售/下架/售罄状态。 |
| `data/fixture/users.json` | 20 个用户。 |
| `data/fixture/orders.json` | 100 个订单，覆盖待付款、已发货、已完成、已取消等状态。 |
| `data/fixture/logistics.json` | 68 条物流记录，故意留出无物流订单。 |
| `data/fixture/after_sales.json` | 20 条售后记录。 |
| `data/fixture/policies/*.md` | 5 篇平台规则：`七天无理由退货政策.md`、`售后申请条件.md`、`退款时效说明.md`、`运费承担规则.md`、`发票与优惠券规则.md`。 |

### data/real/：真实对话参考

| 文件 | 作用 |
|---|---|
| `data/real/reference_messages.json` | 从 `customer_service` 库提取的 4 个真实会话、47 条用户消息，作为 Batch 22（100 条真实话术参考）的来源。 |

### data/expansion/：扩展数据生成器

| 文件 | 作用 |
|---|---|
| `data/expansion/__init__.py` | 包声明。 |
| `data/expansion/build_expansion.py` | 按批次调度生成：spec → plan → dialogue → 审计 → 写 `data/out/expansion/batchNN/`。用法 `python -m finetune.data.expansion.build_expansion --batch N`。 |
| `data/expansion/audit_batch.py` | 对单个批次做完整审计，产出 `checks.json`、`accepted_index.json`、`REPORT.md`；`--test` 用于测试集批次。 |
| `data/expansion/specs.py` / `data/expansion/plans.py` | Batch 01：A1 明确转人工 + A2 工具失败/订单异常。 |
| `data/expansion/specs_batch2.py` / `data/expansion/plans_batch2.py` | Batch 02：A3 多意图组合（首批 3 种）。 |
| `data/expansion/specs_batch3.py` / `data/expansion/plans_batch3.py` | Batch 03：A3 剩余 3 种多意图组合。 |
| `data/expansion/specs_batch4.py` / `data/expansion/plans_batch4.py` | Batch 04：A3 补足到每种组合约 40 条。 |
| `data/expansion/specs_batch5.py` / `data/expansion/plans_batch5.py` | Batch 05：A4 金额冲突与时间冲突。 |
| `data/expansion/specs_batch6.py` / `data/expansion/plans_batch6.py` | Batch 06：A4 订单号/问题类型冲突 + A5 用户拒绝澄清。 |
| `data/expansion/specs_batch7.py` / `data/expansion/plans_batch7.py` | Batch 07：A5 收尾 + A1/A2 补足。 |
| `data/expansion/specs_batch8.py` / `data/expansion/plans_batch8.py` | Batch 08：A2 补足 + A6 多轮开场 + A1 收尾。 |
| `data/expansion/specs_batch9.py` / `data/expansion/plans_batch9.py` | Batch 09：A6 3–4 轮状态管理与改口。 |
| `data/expansion/specs_batch10.py` / `data/expansion/plans_batch10.py` | Batch 10：A6 收尾 + A7 页面动作首批。 |
| `data/expansion/specs_batch11.py` / `data/expansion/plans_batch11.py` | Batch 11：A7 页面动作 + A8 金额槽位首批。 |
| `data/expansion/specs_batch12.py` / `data/expansion/plans_batch12.py` | Batch 12：A8 金额查询/退款金额/订单金额。 |
| `data/expansion/specs_batch13.py` / `data/expansion/plans_batch13.py` | Batch 13：A9 情绪升级/辱骂/监管 + A8 收尾。 |
| `data/expansion/specs_batch14.py` / `data/expansion/plans_batch14.py` | Batch 14：A9 收尾 + A10 商品边界（下架/售罄/无结果）。 |
| `data/expansion/specs_batch15.py` / `data/expansion/plans_batch15.py` | Batch 15：A10 收尾 + A11 知识库无结果 + A12 跨领域。 |
| `data/expansion/specs_batch16.py` / `data/expansion/plans_batch16.py` | Batch 16：A12 收尾（含 3 轮跨域）+ A13 多消息合并。 |
| `data/expansion/specs_batch17.py` / `data/expansion/plans_batch17.py` | Batch 17：A13 收尾 + A14 错别字/方言/中英混说/长文本。 |
| `data/expansion/specs_batch18.py` / `data/expansion/plans_batch18.py` | Batch 18：A14 收尾 + A15 历史截断/超长会话。 |
| `data/expansion/specs_real.py` / `data/expansion/plans_real.py` | Batch 22：真实对话参考样本。 |
| `data/expansion/specs_test.py` / `data/expansion/plans_test.py` | 独立测试集 300 条（Batch 19–21），覆盖全部能力域。 |
| `data/expansion/specs_test_extra.py` / `data/expansion/plans_test_extra.py` | Batch 23：测试集补充 69 条，补 T12、browse/open/view、smalltalk。 |

> 批次的中间产物（`data/out/expansion/batchNN/`）已在定稿后删除，只保留生成脚本与
> `data/out/expansion/README.md` 的来源索引。脚本保留是为了记录每一批数据怎么来的，也能在
> 需要时重跑；但重跑需要重新调用生成模型并消耗额度。

### data/out/：数据产物

| 路径 | 作用 | 是否训练用 |
|---|---|---|
| `data/out/final/train.jsonl` | 最终训练集 1,817 条 | 是 |
| `data/out/final/val.jsonl` | 最终验证集 184 条 | 是（训练中评估） |
| `data/out/final/test.jsonl` | 独立测试集 369 条 | 评测用，不参与训练 |
| `data/out/final/all.jsonl` | train + val + test 全量 2,370 条 | 否，归档副本 |
| `data/out/final/stats.json` | 最终分布统计（难度、类别、轮次、意图、reply_type 等） | 否 |
| `data/out/final/audit_report.json` | 最终数据集审计汇总 | 否 |
| `data/out/final/dedup_excluded.json` | 合并阶段被去重排除的 29 条明细 | 否 |
| `data/out/final/manifest.json` | 定稿清单：样本数、保留/删除的文件列表、数据来源备注 | 否 |
| `data/out/final/README.md` | final 数据集说明与来源统计 | 否 |
| `data/out/all.jsonl` | 原始 500 条全集，只读基线 | 否 |
| `data/out/train.jsonl` / `data/out/val.jsonl` / `data/out/test.jsonl` | 原始 500 条的 411/38/51 切分，只读基线 | 否 |
| `data/out/tools.json` | 9 个工具的 OpenAI function schema（8 业务 + `AgentOutput`） | 是，训练时渲染进 chat template |
| `data/out/quality_review.json` | 质量审查明细（含 198 对高相似样本） | 否 |
| `data/out/expansion/README.md` | 扩展批次索引与来源说明（批次文件已删） | 否 |

`data/out/final/` 是唯一训练与评测数据源。`data/out/` 与 `outputs/` 都在 `.gitignore` 里，
不进 git，需要备份时请单独拷贝。

## eval/：离线评测

| 文件 | 作用 |
|---|---|
| `eval/run_eval.py` | 逐样本、逐轮跑真实 agent 并计算指标。`--mode raw` 绕过 Validator 测模型原生能力；`--mode executor` 走完整生产链路。支持 `--split/--limit/--pattern/--label/--concurrency`。 |
| `eval/metrics.py` | 指标定义：意图 micro-F1、槽位逐字段准确率、冲突、reply_type、page_action、工具集合、错误承诺、转人工 P/R。 |
| `eval/judge.py` | 可选的 LLM 质检：对客服话术打 on_task / clarify_specific / tone_ok。 |
| `eval/smoke_agent.py` | 不起 HTTP 服务，在进程内跑一轮真实 agent，验证 schema、prompt、工具、Validator、数据库写入是否贯通。会写 `agent_traces` 并消耗一次 LLM 额度。 |
| `eval/reports/base-qwen32b-20261125-111416.json` | base 模型 test 369 条评测报告。 |
| `eval/reports/sft-qwen32b-20261125-115511.json` | LoRA 模型 test 369 条评测报告。 |
| `eval/reports/base-vs-sft-analysis-20261125.md` | base vs SFT 对比分析，含显著性检验与 badcase 归因。 |

## train/：训练与推理服务

| 文件 | 作用 |
|---|---|
| `train/config.yaml` | 训练超参：Qwen3-32B、4bit NF4 QLoRA、r=64/alpha=128、max_len 6144、batch 1 × grad_accum 8、lr 1e-4、1 epoch、cosine、bf16。 |
| `train/dataset.py` | `AgentSFTDataset`：用 Qwen3 chat template（含 tools）渲染多轮轨迹，只在 assistant 片段计算 loss；Qwen3 没有 `{% generation %}`，用字符区间 + offset mapping 自算 mask。 |
| `train/collator.py` | `DataCollatorForAgentSFT`：batch 内动态 padding 到 8 的倍数，labels 用 `-100`。 |
| `train/train_sft.py` | 训练入口：加载 tokenizer/模型、量化、LoRA、TrainingArguments、Trainer。支持 `--config/--max-steps/--output-dir/--resume-from-checkpoint`。 |
| `train/merge_lora.py` | 可选：把 LoRA adapter 合并进基座，导出独立权重。vLLM 直接挂 adapter 时不需要。 |
| `train/serve_vllm.sh` | 用 vLLM 起 OpenAI 兼容服务，可同时挂基座和 LoRA（`--enable-lora`），供 ai-service 通过 `LLM_BASE_URL` 接入。 |
| `train/requirements-train.txt` | 训练依赖：torch≥2.7、transformers 4.51–5、peft、bitsandbytes≥0.46、accelerate、pyyaml。 |
| `train/requirements-serve.txt` | 推理依赖：vllm≥0.10（Blackwell 需 cu128 轮子）。 |
| `train/README_GPU.md` | 训练机简版说明（打包含义、机器要求、安装与启动）。完整操作以 `GPU_RENTAL_RUNBOOK.md` 为准。 |

## 常用命令

均默认在 `ai-service` 根目录、`PYTHONPATH=$PWD` 下执行。

重建 fixture（输出固定，md5 不变）：

```bash
python finetune/data/fixture/build_fixture.py
```

原始 500 条数据链路（会调用生成模型）：

```bash
python finetune/data/scenarios.py
python finetune/data/planner.py
python finetune/data/generate_dialogue.py --concurrency 6 --resume
python finetune/data/build_dataset.py --full
```

重新合并最终数据集：

```bash
python finetune/data/finalize_dataset.py
```

> 注意：`data/out/expansion/batchNN/` 已删除，`data/finalize_dataset.py` 在缺少中间批次时
> 会拒绝覆盖 `data/out/final/`。要重跑合并，必须先用 `data/expansion/build_expansion.py`
> 重新生成各批次。

质量复审与审计：

```bash
python finetune/data/quality_review.py
python finetune/data/audit_final.py
```

训练（GPU，依赖见 `train/requirements-train.txt`）：

```bash
python finetune/train/train_sft.py --config finetune/train/config.yaml
```

起服务：

```bash
MODEL=Qwen/Qwen3-32B \
ADAPTER=finetune/outputs/qwen3-32b-cs-lora \
bash finetune/train/serve_vllm.sh
```

离线评测：

```bash
# 模型原生能力（主指标）
python finetune/eval/run_eval.py --split test --mode raw --label my-run

# 生产链路通过率
python finetune/eval/run_eval.py --split test --mode executor --label my-run-exec

# 话术质检（可选）
python finetune/eval/judge.py --report finetune/eval/reports/<report>.json --limit 50
```

完整评测步骤（包括 adapter 路径确认、vLLM 启停、SSH 隧道、报告对比）见
`BASELINE_EVAL_RUNBOOK.md`；完整训练步骤见 `GPU_RENTAL_RUNBOOK.md`。

## 维护约定

- **不要手改 `data/out/final/`**。它是脚本产物；要改数据请改 `data/expansion/` 下的 specs/plans 或质量修正逻辑后重跑。
- 改工具签名或新增工具后，必须重跑 `data/build_dataset.py` 重新导出 `data/out/tools.json`，否则训练看到的 schema 与线上不一致。
- 改意图/槽位时，顺序是：生产 `atguigu/agent/llm/output.py` → `atguigu/agent/llm/prompt.py` → `data/taxonomy.py` → 重新生成数据 → 重新训练。
- `data/finalize_dataset.py` 有防覆盖保护；不要在缺少中间批次时强行删除 `data/out/final/`。
- `__pycache__` 和早期冒烟评测报告已于 2026-11-25 清理；保留的 `eval/reports/` 只有最终 base/sft 报告和对比分析。
- 数据文件、训练产物（`outputs/`）都不在 git 中，迁移或备份请直接拷贝目录。
