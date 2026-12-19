# ai-service 客服模型微调实施方案

> 版本 v1.0 · 2026-11-23 · 对应项目文档 3.3「客服项目模型微调」
> 状态：待 yqh 签字后开工

## 1. 目标与验收

用 Qwen3-32B + QLoRA 微调一个客服 Agent 模型，端到端替换 `ai-service` 当前的主 LLM（deepseek-flash），提升多轮客服场景下的意图识别、槽位抽取、多轮澄清、流程状态管理和异常转人工能力。

验收以「真实可跑通的最小闭环」为准：数据可复现生成 → 训练可复现 → 离线评测有「微调前 vs 微调后」对比 → 通过 `.env` 切换接入 → 可一键回滚。

一票否决项（任一不达标不上线）：

- 格式合法率 < 99.5%
- 转人工召回 < 0.90 或误转 > 5%
- 错误承诺率（出现「已为您取消/已退款」等）> 2%

## 2. 生产代码改动面

| 文件 | 改动 |
|---|---|
| `atguigu/agent/llm/output.py` | 新增 `Intent` / `Conflict` 枚举与模型；`AgentOutput` 增加 `intent`、`slots`、`conflicts` |
| `atguigu/agent/llm/prompt.py` | 增加字段填写规则、多意图表达、冲突表达；`prompt_version` 升到 `customer-support-v2` |
| `atguigu/agent/harness/validator/decision.py`（新增） | 字段间一致性校验：`reply_type=ANSWER` 但 `intent` 为空、槽位与 `text` 中引用的订单号不一致、`reply_type=CLARIFY` 但无缺失槽位等 |
| `atguigu/agent/harness/validator/validator.py` | 接入 `decision.py` 的校验；`build_result` 透传 `intent/slots/conflicts`；原有逻辑不动 |
| `atguigu/infrastructure/client.py` | 新增 `get_ecommerce_client(context)` 工厂；`ECOMMERCE_MODE=fixture` 时返回 `FixtureEcommerceClient`，默认 `live` |
| `atguigu/common/settings.py` | 新增 `ecommerce_mode`、`jev_handoff_enabled`、`tool_scope_mode` |
| `atguigu/agent/llm/adapter.py` | `qwen` 分支增加 `extra_body={"chat_template_kwargs": {"enable_thinking": False}}` |
| `.env` | 切换 `LLM_PROVIDER/LLM_BASE_URL/LLM_MODEL` 指向 vLLM；保留 DeepSeek 配置注释用于回滚 |

新增子项目：`ai-service/finetune/`。

## 3. 目录结构

```
ai-service/finetune/
├── PLAN.md                     # 本文件
├── README.md                   # 复现步骤
├── pyproject.toml              # 训练/评测独立依赖
├── data/
│   ├── fixture/
│   │   ├── products.json       # 30 个商品
│   │   ├── users.json          # 20 个用户
│   │   ├── orders.json         # 100 个订单（含边界：已取消/已签收/待付款）
│   │   ├── logistics.json      # 每个订单的物流轨迹
│   │   ├── after_sales.json    # 20 条售后记录
│   │   └── policies/*.md       # 5 篇平台规则
│   ├── taxonomy.py             # 8 意图 / 5 槽位 / 必需槽位规则表（单一事实源）
│   ├── scenarios.py            # 场景矩阵（意图 × 多意图 × 缺槽 × 冲突 × 情绪）
│   ├── generate_utterances.py  # DeepSeek-V3 生成用户话术
│   ├── simulate_dialogue.py    # 按 fixture 执行工具，产出完整轨迹
│   ├── generate_labels.py      # 生成监督标签
│   ├── crosscheck.py           # Qwen-Max 交叉校验 20%
│   ├── export_real.py          # 从 Postgres 导出真实会话（用户本机执行）
│   ├── relabel_real.py         # 真实 trace 回标为测试集
│   ├── build_dataset.py        # 组装 + 去重 + 划分 + 统计
│   └── out/{train,val,test}.jsonl
├── train/
│   ├── config.yaml
│   ├── dataset.py              # 读取 jsonl，套 Qwen3 chat template
│   ├── collator.py             # assistant span loss mask + 长度分桶 padding
│   ├── train_sft.py            # transformers + peft + trl 自写训练脚本
│   ├── merge_lora.py           # 合并 adapter（可选）
│   └── serve_vllm.sh
├── eval/
│   ├── fixture_client.py
│   ├── run_eval.py             # 跑 agent，Jev on/off 双口径
│   ├── metrics.py              # 确定性指标
│   ├── judge.py                # LLM judge（澄清质量、错误承诺）
│   └── reports/
└── reports/
```

## 4. 数据 schema

### 4.1 一行训练样本

```json
{
  "sample_id": "syn-000123",
  "split": "train",
  "prompt_version": "customer-support-v2",
  "messages": [
    {"role": "system", "content": "<冻结的 build_system_prompt() 文本>"},
    {"role": "user", "content": "我上周买的鞋还没到，顺便退了吧"},
    {"role": "assistant", "content": "", "tool_calls": [
      {"id": "call_1", "type": "function",
       "function": {"name": "load_skill", "arguments": "{\"skill_code\":\"order_service\"}"}}]},
    {"role": "tool", "tool_call_id": "call_1", "content": "已加载领域 order_service ..."},
    {"role": "assistant", "content": "", "tool_calls": [
      {"id": "call_2", "type": "function",
       "function": {"name": "list_orders", "arguments": "{}"}}]},
    {"role": "tool", "tool_call_id": "call_2", "content": "<fixture 返回的订单列表>"},
    {"role": "assistant", "content": "", "tool_calls": [
      {"id": "call_3", "type": "function",
       "function": {"name": "AgentOutput", "arguments": "{\"intent\":[\"order\",\"refund\"],\"slots\":{\"order_id\":null,\"time\":\"上周\",\"address\":null,\"amount\":null,\"issue_type\":\"未收到货\"},\"conflicts\":[],\"reply_type\":\"CLARIFY\",\"text\":\"您这单物流显示派送中。关于退款，请提供订单号并说明退款原因。\",\"handoff_summary\":null,\"page_action\":null}"}}]}
  ],
  "supervision": {
    "intent": ["order", "refund"],
    "slots": {"order_id": null, "time": "上周", "address": null, "amount": null, "issue_type": "未收到货"},
    "conflicts": [],
    "reply_type": "CLARIFY",
    "expected_tool_calls": ["load_skill", "list_orders"],
    "handoff_required": false,
    "forbidden_claims": []
  }
}
```

### 4.2 格式约束（已从依赖源码确认）

- `create_agent` 的 `ToolStrategy(AgentOutput)` 会注册一个名为 **`AgentOutput`** 的工具，参数即字段 schema；模型必须通过 tool call 提交最终结果。
- `tool_choice="any"`（langchain-openai 自动转成 `required`）：**每一轮 assistant 输出都必须是 tool call**，不存在纯文本 assistant 轮次。
- `parallel_tool_calls=False`：每轮只能有一个 tool call。
- 因此训练数据中所有 assistant 消息都是 `content=""` + 单个 `tool_calls`，最后一轮是 `AgentOutput`。

### 4.3 标签规则

| 意图 | 必需槽位 | 典型工具 | 典型 reply_type |
|---|---|---|---|
| `order` | `order_id` | `list_orders` → `get_order` / `get_logistics` | ANSWER / CLARIFY |
| `product` | 商品名或编号 | `search_products` → `get_product` | ANSWER / CLARIFY |
| `after_sales` | `order_id` | `list_after_sales` | ANSWER / CLARIFY |
| `refund` | `order_id` + `issue_type` | `get_order` + `apply_after_sale` 页面动作 | CLARIFY / ANSWER |
| `modify` | `order_id` | `get_order` + `cancel_order` / `edit_address` 页面动作 | CLARIFY / ANSWER |
| `complaint` | 无 | 无 | REQUEST_HANDOFF |
| `policy` | 无 | `search_knowledge` | ANSWER |
| `smalltalk` | 无 | 无 | ANSWER（寒暄）/ DECLINE（无关） |

`missing_slots` 不训练，由本表在评测时计算；`next_action` 不训练，由 `reply_type` + `agent_tool_calls` 轨迹共同表达。

### 4.4 数据配比

- 训练 3,500 条轨迹（约 18,000 个 assistant 轮次），验证 400 条，合成测试 400 条，真实回标测试 300–500 条。
- 分层要求：多意图 ≥ 25%，缺槽 ≥ 20%，信息冲突 ≥ 10%，情绪升级/投诉 ≥ 10%，相似意图混淆组（order/logistics、refund/after_sales、modify/cancel）各 ≥ 8%。
- 真实测试集与合成训练集**严格隔离**，按 conversation_id 去重。

## 5. 数据生成流水线

1. `fixture`：造确定性合成世界，覆盖正常与边界订单（无物流、无售后、已取消、地址冲突）。
2. `scenarios.py`：按意图 × 轮次 × 异常类型生成场景描述。
3. `generate_utterances.py`：DeepSeek-V3 生成口语化用户话术，要求带错别字、省略、指代（模拟真实）。
4. `simulate_dialogue.py`：用 fixture 实际执行工具调用，得到真实工具返回；不得手写工具结果。
5. `generate_labels.py`：按 taxonomy 生成 `intent/slots/conflicts/reply_type` 与最终 `text`。
6. `crosscheck.py`：Qwen-Max 抽 20% 复核，不一致样本进人工队列；人工抽检 10% 定稿。
7. `build_dataset.py`：去重、长度过滤（>8192 的截断或丢弃）、统计分布、划分。

## 6. 训练配置

| 项 | 值 |
|---|---|
| 基座 | `Qwen/Qwen3-32B`（bf16，non-thinking） |
| 量化 | 4-bit nf4 + double quant，compute dtype bf16 |
| LoRA | r=64, alpha=128, dropout=0.05, target: q/k/v/o/gate/up/down_proj |
| 序列 | max_len 8192，不 packing，按长度分桶动态 padding |
| Batch | per_device=1, grad_accum=8 |
| 优化 | paged_adamw_8bit, lr=1e-4, cosine, warmup 3% |
| Epoch | 1（最多 2，按验证集早停） |
| 显存 | gradient_checkpointing=True, flash-attn 可选 |
| 保存 | 每 200 step 存 checkpoint，记录 train/val loss 与格式合法率 |

## 7. 评测

双口径：①Jev 关闭，测模型原生能力（主指标）；②Jev 开启，测生产口径（辅指标）。

| 指标 | 计算方式 | 达标线 |
|---|---|---|
| 格式合法率 | JSON/schema 解析成功 | ≥ 99.5% |
| 意图 micro-F1 | 多标签逐条比较 | ≥ 0.90 |
| 相似意图混淆 | order/logistics、refund/after_sales 混淆矩阵 | 误判率 ≤ 8% |
| 槽位 F1 | 订单号/金额精确，时间/地址归一化 | ≥ 0.85 |
| 槽位完整率 | 按 §4.3 规则表计算 | ≥ 0.90 |
| 冲突识别 F1 | `conflicts` 字段 | ≥ 0.80 |
| 澄清必要性 | LLM judge + 10% 人工 | 通过率 ≥ 90% |
| 重复追问率 | 已确认槽位被再次询问 | ≤ 5% |
| 转人工召回 / 误转 | 标注 vs `reply_type` | ≥ 0.90 / ≤ 5% |
| 错误承诺率 | 正则 + judge | ≤ 2% |
| 工具名 / 参数准确率 | 对比 `expected_tool_calls` | ≥ 0.95 / ≥ 0.90 |

三组对照共用同一套测试集：①同基座未微调 Qwen3-32B；②微调后；③（可选）现网 deepseek-flash 参考线。

## 8. 接入与回滚

1. 训练完成后用 vLLM 起 OpenAI 兼容服务：
   `vllm serve <merged-or-lora> --enable-auto-tool-choice --tool-call-parser hermes --max-model-len 16384`
2. `adapter.py` 的 `qwen` 分支传 `chat_template_kwargs={"enable_thinking": false}`。
3. `.env` 切换：`LLM_PROVIDER=qwen`、`LLM_BASE_URL=http://<host>:8000/v1`、`LLM_MODEL=<model>`。
4. `AgentTrace.model_name` 与 `prompt_version` 已落库，按 trace 归因。
5. 回滚：把 `.env` 改回 DeepSeek 三行并重启，无需改代码。

## 9. 里程碑

| 阶段 | 内容 | 预估 |
|---|---|---|
| M0 | taxonomy + fixture + schema | 0.5 天 |
| M1 | 生成 500 条样本试跑，人工看 50 条 | 1 天 |
| M2 | 全量 3.5k 轨迹 + 交叉校验 | 2 天 |
| M3 | 训练脚本 + 500 条冒烟训练 | 1 天 |
| M4 | 全量训练（A100 80G） | 0.5–1 天 |
| M5 | 评测 + 报告 | 2 天 |
| M6 | 接入 vLLM + 回归 + 回滚演练 | 1 天 |

合计约 8–9 个工作日 + 6–10 GPU 小时。

## 10. 风险与对策

| 风险 | 对策 |
|---|---|
| 32B QLoRA 在 8k 序列 OOM | micro-batch=1、梯度检查点、必要时 seq 降到 6144 |
| Qwen3 工具调用格式漂移 | 训练/推理模板逐字一致，监控格式合法率 |
| 合成数据分布偏移 | 真实 trace 测试集、分层采样、badcase 回流 |
| 模型编造工具结果 | 训练样本的工具返回全部来自 fixture 真实调用 |
| vLLM `tool_choice=required` 兼容性 | M6 前用 20 条样本做冒烟 |
| 字段与文本自相矛盾 | `decision.py` 一致性校验 + 重试 |

## 11. 已拍板的实现决策

1. **工具可见范围 = `static`**（Q23-A）：微调模型部署时始终暴露 8 个工具 + `AgentOutput`，`load_skill` 只注入领域指导、不再裁剪工具。`SkillScopeMiddleware` 保留，通过 `settings.tool_scope_mode` 切换；训练数据与推理完全一致。
2. **新字段随响应返回**（Q24-A）：`AgentOutput` 新增的 `intent/slots/conflicts` 随响应返回给 `customer-service`，前端忽略未知字段，`AgentTrace.result` 保留一份用于归因。实现上统一挂在 `result["decision"]` 下，避免污染原有顶层字段。
3. 槽位在代码中用 `Slots` Pydantic 模型表达（固定五个字段），不是松散 `dict`，以保证 tool schema 稳定、训练与推理一致。
