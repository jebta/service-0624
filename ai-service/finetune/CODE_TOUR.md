# 微调代码导览

这份文档按「数据集在哪 → 数据怎么来 → 微调在哪 → 工具调用怎么体现 → 评测在哪」的顺序，把 `finetune/` 和它依赖的生产代码串起来。所有行号以当前文件为准。

## 0. 先分清两条链路

```
数据生产链（一次性，产出 jsonl）
fixture/*.json → scenarios.py → planner.py → generate_dialogue.py → build_dataset.py → data/out/*.jsonl
                                                                                      ↓
训练链（在 GPU 上跑）                                                        tools.json
dataset.py 读 jsonl → 套 Qwen3 模板 → tokenize + loss mask → collator → train_sft.py → LoRA adapter
```

训练链**不依赖** ai-service 后端；只有数据生产里的 `planner/build_dataset` 会 import `atguigu` 的 schema 和工具定义，保证标签与线上一致。

## 1. 数据集在哪里

| 文件 | 内容 |
|---|---|
| `finetune/data/out/final/train.jsonl` | 1,817 条训练样本（最终） |
| `finetune/data/out/final/val.jsonl` | 184 条验证样本（最终） |
| `finetune/data/out/final/test.jsonl` | 369 条独立测试样本（最终） |
| `finetune/data/out/all.jsonl` | 原始 500 条全集（只读，扩展前基线） |
| `finetune/data/out/tools.json` | 9 个工具（8 业务 + `AgentOutput`）的 OpenAI function schema |
| `finetune/data/out/stats.json` | 分布统计 |

每行一个 JSON。以 `SC0001` 为例，顶层字段是：

```json
{
  "sample_id": "SC0001",
  "split": "train",
  "prompt_version": "customer-support-v2",
  "pattern": "product_search",
  "messages": [ ... 给模型看的完整轨迹 ... ],
  "supervision": { ... 给评测用的标签 ... }
}
```

`messages` 是训练真正消费的部分，`supervision` 不参与训练，只用于评测和校验。`messages` 的结构：

```json
[
  {"role": "system", "content": "你是电商平台的只读智能客服……"},
  {"role": "user", "content": "我想找点家居的东西，有什么推荐吗？"},
  {"role": "assistant", "content": "", "tool_calls": [
    {"id": "call_SC0001_0_0", "type": "function",
     "function": {"name": "load_skill", "arguments": "{\"skill_code\":\"product_service\"}"}}]},
  {"role": "tool", "tool_call_id": "call_SC0001_0_0", "content": "已加载到领域码product_service……"},
  {"role": "assistant", "tool_calls": [{"function": {"name": "search_products", "arguments": "{\"query\":\"家居\"}"}}]},
  {"role": "tool", "tool_call_id": "...", "content": "{\"success\":true,\"data\":[...]}"},
  {"role": "assistant", "tool_calls": [{"function": {"name": "get_product", "arguments": "{\"product_id\":\"PRODUCT_025\"}"}}]},
  {"role": "tool", "tool_call_id": "...", "content": "{\"success\":true,\"data\":{...}}"},
  {"role": "assistant", "tool_calls": [{"function": {
      "name": "AgentOutput",
      "arguments": "{\"intent\":[\"product\"],\"slots\":{...},\"conflicts\":[],\"reply_type\":\"ANSWER\",\"text\":\"...\",\"handoff_summary\":null,\"page_action\":null}"
  }}]}
]
```

三个关键点：

- **assistant 的每一轮都是工具调用**，没有纯文本 assistant 消息。这是 LangChain `ToolStrategy` 的约束（`tool_choice=required`），线上推理也是这个格式。
- **工具结果是独立的 `tool` 消息**，内容就是线上 `ToolExecutor` 返回的 `{"success","code","message","data"}`。
- **最后一轮一定调用 `AgentOutput`**，参数就是最终结构化输出。它不是普通工具，是 `ToolStrategy` 注册的「提交结果」工具。

## 2. 数据是怎么来的（为什么标签可信）

| 步骤 | 文件 | 关键函数 | 作用 |
|---|---|---|---|
| 1 | `data/fixture/build_fixture.py` | `main` | 生成 30 商品/20 用户/100 订单/68 物流/20 售后/5 政策，seed=42 |
| 2 | `data/fixture_client.py` | `FixtureEcommerceClient.get` | 按线上接口的形状返回 fixture 数据 |
| 3 | `data/scenarios.py` | `build_scenarios`（89 行） | 生成 500 条场景规格（14 种 pattern、意图、槽位、缺失、冲突、情绪） |
| 4 | `data/planner.py` | `build_plan`（154 行） | 规则化地决定每轮调哪些工具、返回什么、最终 `AgentOutput` 标签 |
| 5 | `data/generate_dialogue.py` | `generate_one`（180 行）、`_validate_dialogue`（137 行） | 让 DeepSeek 只写「用户话术」和「客服话术」，标签和工具调用不允许改；生成后做一致性校验，不合格重试 |
| 6 | `data/build_dataset.py` | `build_sample`（50 行） | 把场景 + 计划 + 话术拼成上面的 `messages`，并写 `supervision` |
| 7 | 同上 | `export_tools`（180 行） | 从生产工具目录导出 `tools.json` |

因为意图/槽位/工具序列是 `planner.py` 按规则算出来的，不是模型猜的，所以标签天然自洽；`generate_dialogue.py` 只负责自然语言表达，`_validate_dialogue` 还会检查「用户话术必须包含本轮新引入的槽位」「客服话术不得声称已完成写操作」，不合格就重试。

## 3. 微调代码在哪里

### 3.1 `finetune/train/dataset.py`：把 JSONL 变成 token + labels

- `render_text`（28 行）：调 `tokenizer.apply_chat_template(messages, tools=..., tokenize=False, enable_thinking=False)`。这一步会把 `tools.json` 里的 9 个 schema 渲染进 system 的 `<tools>` 标签，把 assistant 的 `tool_calls` 渲染成 `<tool_call>{"name":...,"arguments":...}</tool_call>`，把 `tool` 消息渲染成 `<tool_response>`。**训练看到的文本和线上 vLLM 看到的完全一致。**
- `build_labels`（47 行）：核心的 loss mask。用正则找所有 `<|im_start|>assistant\n` 到 `<|im_end|>` 的字符区间，再用 tokenizer 的 `offset_mapping` 把落在区间内的 token 保留，其余置 `-100`。Qwen3 模板没有 `{% generation %}`，所以不能用 `return_assistant_tokens_mask`，必须自己算。
- `AgentSFTDataset.__getitem__`（82 行）：返回 `input_ids` / `labels` / `attention_mask`。超过 `max_seq_length` 直接报错，避免悄悄截断 system/tools。

### 3.2 `finetune/train/collator.py`：batch 内 padding

`DataCollatorForAgentSFT`（10 行）把 batch 内序列 pad 到最长长度的 8 的倍数；`input_ids` 用 `pad_token_id`，`labels` 用 `-100`，`attention_mask` 用 0。

### 3.3 `finetune/train/train_sft.py`：真正的训练循环

`main`（43 行）按顺序做：

1. 读 `config.yaml`，加载 tokenizer（`pad_token = eos_token`）。
2. 读 `tools.json`，构造 train/val 两个 `AgentSFTDataset`。
3. `BitsAndBytesConfig`：4bit、NF4、double quant、compute dtype bf16。
4. `AutoModelForCausalLM.from_pretrained(..., device_map={"":0})` 加载 Qwen3-32B。
5. `prepare_model_for_kbit_training`：冻结原权重、开梯度检查点。
6. `LoraConfig`：r=64、alpha=128、dropout=0.05、七个投影层、`task_type=CAUSAL_LM`。
7. `TrainingArguments`：lr 1e-4、cosine、warmup 3%、bf16、gradient checkpointing、paged_adamw_8bit、max_len 6144。
8. `Trainer(...).train()`，保存 adapter。

## 4. 工具调用在哪

生产侧（训练数据的「事实来源」）：

| 文件 | 内容 |
|---|---|
| `atguigu/agent/harness/tools/definitions.py` | 8 个 `@tool` 函数：`search_products`、`get_product`、`list_orders`、`get_order`、`get_logistics`、`list_after_sales`、`load_skill`、`search_knowledge` |
| `atguigu/agent/harness/tools/catalog.py` | `TOOL_CATALOG` 把工具分成 BUSINESS / KNOWLEDGE / GUIDANCE |
| `atguigu/agent/agent.py` | `create_agent(tools=TOOL_CATALOG.get_agent_tools(), response_format=ToolStrategy(AgentOutput), ...)` |
| `atguigu/agent/llm/output.py` | `AgentOutput`（51 行）就是最后那个「提交结果」工具的 schema |
| `atguigu/agent/harness/middleware/scope.py` | 决定模型这一轮能看到哪些工具，`static` 模式全给 |

训练数据里工具调用的三种形态：

1. **业务工具**：`search_products` / `get_order` 等，有独立的 `tool` 结果消息。
2. **`load_skill`**：也是工具调用，结果是领域指导文本；它更新 `skill_code` 状态，但训练数据里就是普通的 assistant + tool 两条消息。
3. **`AgentOutput`**：最后一轮的特殊工具，没有 tool 结果，它的参数就是最终答案。

`tools.json` 是 `export_tools`（`build_dataset.py` 180 行）从生产 `TOOL_CATALOG` + `AgentOutput.model_json_schema()` 导出的，训练时 `render_text` 直接把它塞进模板。所以改工具签名后必须重新跑 `build_dataset.py`，否则训练看到的 schema 和线上不一致。

## 5. 评测代码在哪里

| 文件 | 作用 |
|---|---|
| `finetune/eval/run_eval.py` | 逐样本逐轮跑 agent。`run_sample`（145 行）负责拼 history；`run_turn_raw`（86 行）绕过 Validator 测模型原生能力；`run_turn_executor`（131 行）走完整生产链路 |
| `finetune/eval/metrics.py` | `MetricAccumulator.add` 计算意图 micro-F1、槽位逐字段准确率、冲突、reply_type、page_action、工具集合、错误承诺、转人工 P/R |
| `finetune/eval/judge.py` | 对客服话术做 LLM 质检（on_task / clarify_specific / tone_ok） |

## 6. 推荐阅读顺序（约 30 分钟）

1. 打开 `finetune/data/out/final/train.jsonl`，只看第一行，对照本文第 1 节认字段。
2. 看 `atguigu/agent/llm/output.py`，理解 `AgentOutput` 的 8 个字段。
3. 看 `finetune/train/dataset.py` 的 `render_text` 和 `build_labels`，这是整个微调最「非标准」的地方。
4. 看 `finetune/train/train_sft.py` 的 67–120 行，量化 + LoRA + TrainingArguments。
5. 看 `finetune/eval/run_eval.py` 的 `run_sample`，理解多轮 history 怎么拼。
6. 最后回头看 `finetune/data/planner.py` 的 `build_plan`，理解标签为什么是可信的。

## 7. 常见改动点

| 想改什么 | 改哪里 |
|---|---|
| 加/删意图或槽位 | `atguigu/agent/llm/output.py` → `prompt.py` → `finetune/data/taxonomy.py` → 重新生成数据 |
| 改 loss mask | `finetune/train/dataset.py` 的 `build_labels` |
| 改训练超参 | `finetune/train/config.yaml` |
| 改工具 | `definitions.py` → `catalog.py` → 重跑 `build_dataset.py --full` 更新 `tools.json` |
| 换基座 | `config.yaml` 的 `model_name_or_path`，并确认 chat template 支持 tools |
| 换评测集 | `data/out/test.jsonl` 与 `scenarios.json` |
