# 微调数据集质量审查报告

> 本报告记录修正前的基线问题。修正执行结果与复审数据见 `finetune/dataset-quality-fix-report.md`；当前最终数据集已按本报告 P0/P1 建议修复。

审查对象：`finetune/data/out/final/` 最终数据集（原始 500 + 合成扩展 1,430 + 真实对话参考 100 + 独立测试 300）。
审查方式：只读审查，不修改原始数据、不删除样本、不自动修改标准答案。

审查脚本：

- `finetune/data/quality_review.py`：格式、标签、业务规则、重复、多样性、同质化统计；
- `finetune/data/audit_final.py`：工具名/参数、页面动作、订单/商品/用户存在性、生产 `validate_answer` / `validate_page_action`；
- `finetune/data/out/quality_review.json`：全部问题明细与重复对；
- `finetune/data/out/final/audit_report.json`：逐条审计汇总。

---

## 1. 数据集总量及审查结果

### 1.1 规模

| 文件 | 数量 |
|---|---:|
| `final/train.jsonl` | 1,841 |
| `final/val.jsonl` | 189 |
| `final/test.jsonl` | 300 |
| **合计** | **2,330** |

数据来源：

| 来源 | 数量 | 占比 |
|---|---:|---:|
| 原始 500 条（`synthetic_original`） | 500 | 21.5% |
| 自己构造的扩展数据（`synthetic`） | 1,430 | 61.4% |
| 真实对话参考（`real_reference`） | 100 | 4.3% |
| 独立测试集（`synthetic_test`） | 300 | 12.9% |

难度：easy 468 / medium 791 / hard 571；原始 500 条没有 difficulty 字段，统计为 `unknown` 500。
轮次：1 轮 1,428；2 轮 665；3 轮 119；4 轮 53；5 轮 65。
回复类型：ANSWER 1,555；CLARIFY 77；REQUEST_HANDOFF 580；DECLINE 118。

### 1.2 审查结论摘要

| 检查项 | 结果 |
|---|---|
| JSONL 解析 | 2,330 / 2,330 成功 |
| 顶层字段与类型 | 无缺失、无类型错误 |
| 消息角色顺序 | 无非法角色、无连续 user、无缺失 tool_call_id |
| System Prompt 一致性 | 2,330 条均等于 `build_system_prompt()`，prompt_version 均为 `customer-support-v2` |
| 工具名/参数 schema | 0 错误（全部来自 `tools.json` 白名单与参数定义） |
| 页面动作白名单/resource_id | 0 错误 |
| 生产 `validate_answer` / `validate_page_action` | 0 错误 |
| 标签自洽（`validate_labels`、supervision 与最后 AgentOutput） | 0 错误 |
| 格式一致性 | **89 条 split 字段与所在文件不一致（P0）** |
| 完全重复 | **13 组 / 35 条（P1，全部在原始 500 条内）** |
| 3-gram Jaccard ≥0.85 | **30 对 / 36 条（P1，全部在原始 500 条内）** |
| Jaccard 0.70–0.85 高度相似 | 约 174 条（P2） |
| 业务/上下文问题 | 11 条 intent 跨轮残留（P1）；38 条无 page_action 却提示按钮（P1）；9 条知识库转人工触发条件待复核（P1/待复核） |
| 测试集覆盖 | T12 只有 10 条；无 browse_orders / open_order_detail / view_after_sales / smalltalk（P1） |

说明：`audit_final.py` 不检查样本内 `split` 字段与文件名是否一致，因此其报告为 0 错误；本报告的 89 条 split 问题由 `quality_review.py` 单独检出。

---

## 2. 各类质量问题及数量

| 等级 | 问题 | 数量 | 影响 |
|---|---|---:|---|
| P0 | split 字段与文件不一致，存在评估切分泄漏风险 | 89 条 | 若下游按 `split` 字段切分，会把原 val/test 样本错误用于训练或评估 |
| P1 | 完全重复 | 13 组 / 35 条 | 降低有效样本量，重复样本会放大同一表达 |
| P1 | Jaccard ≥0.85 高度相似 | 30 对 / 36 条 | 与完全重复重叠，属于高相似簇 |
| P1 | 多轮 intent 跨轮残留 | 11 条 / 22 个 turn | 最后一轮只问 policy，却仍标 order/product，弱化“本轮意图”学习 |
| P1 | 无 page_action 却提示点击按钮 | 38 条 | 训练模型在没有页面动作时也提示点击，和前端 schema 不一致 |
| P1 | 知识库无结果转人工触发条件偏宽 | 9 条（待复核） | 部分用户未明确要求人工，和 system prompt“不得仅因查不到答案就转人工”存在张力 |
| P1 | 测试集覆盖不足 | T12 10 条；3 个页面动作 0 条 | 测试集不能覆盖全部能力和页面动作 |
| P2 | 0.70–0.85 高度相似 | 约 174 条 / 63 个簇 | 同质化，表达多样性不足 |
| P2 | `apply_after_sale` + 仅 `after_sales` intent | 10 条（待复核） | 售后申请到底标 after_sales 还是 refund，需要统一口径 |
| P2 | 真实对话参考占比偏低 | 100 / 2,330 = 4.3% | 真实表达覆盖有限 |
| P2 | 原始 500 条缺少 difficulty/category 元数据 | 500 条 | 影响按难度统计和分层采样 |
| P2 | handoff 占比偏高 | 580 / 2,330 = 24.9% | 需确认是否存在“过度转人工”倾向 |
| P2 | smalltalk 覆盖偏低 | 21 条（0.9%），测试集 0 条 | 寒暄/无关场景覆盖不足 |

---

## 3. 问题明细、原因与修改建议

### P0-01 split 字段与所在文件不一致（89 条）

**现象**：`final/train.jsonl` 中有 89 条样本的 `split` 字段仍为 `val` 或 `test`：38 条原 val、51 条原 test。文件按最终 90/10 哈希重新切分，但样本内的 `split` 字段没有同步更新。

**原因**：`finalize_dataset.py` 重新计算了文件归属，但没有回写 `sample["split"]`；原始 500 条的旧 split 被原样保留。

**影响**：当前训练脚本 `AgentSFTDataset` 只读取 `messages`，不读取 `split`，所以对训练本身没有直接影响；但评估、分层采样或数据管理脚本如果按 `split` 字段切分，会把这 89 条错误地当成验证/测试，构成评估泄漏风险。

**建议**：在合并/切分脚本中统一写回 `sample["split"] = 实际文件 split`，并在训练前加一条断言：文件内所有样本的 `split` 必须等于文件名。

**样本 ID（89 条）**：

```text
SC0010 SC0013 SC0027 SC0030 SC0036 SC0039 SC0041 SC0049 SC0055 SC0059
SC0062 SC0063 SC0064 SC0068 SC0076 SC0085 SC0087 SC0091 SC0093 SC0103
SC0109 SC0111 SC0112 SC0124 SC0126 SC0128 SC0148 SC0149 SC0150 SC0154
SC0160 SC0161 SC0162 SC0164 SC0176 SC0189 SC0193 SC0208 SC0213 SC0214
SC0224 SC0227 SC0229 SC0244 SC0251 SC0263 SC0266 SC0267 SC0271 SC0302
SC0304 SC0310 SC0311 SC0326 SC0330 SC0336 SC0337 SC0339 SC0342 SC0347
SC0362 SC0374 SC0376 SC0379 SC0383 SC0384 SC0386 SC0394 SC0401 SC0403
SC0404 SC0406 SC0415 SC0417 SC0420 SC0424 SC0427 SC0440 SC0448 SC0467
SC0472 SC0481 SC0484 SC0486 SC0489 SC0491 SC0494 SC0498 SC0500
```

### P1-01 完全重复（13 组 / 35 条）

**现象**：用户话术归一化后完全相同。全部位于原始 500 条，扩展数据和测试集没有检出完全重复。

**原因**：原始 500 条生成时没有做跨场景去重；部分模板只替换了订单号/措辞，归一化后等价。

**影响**：同一表达被重复训练，降低有效样本多样性；同一组内如果标签不同，还会造成标签冲突风险（本次未发现同组标签冲突）。

**建议**：训练前按用户话术归一化去重，每组保留 1 条；若需要保留不同标签，应改写用户话术而不是复制。不要直接删除原始文件，建议在合并阶段排除或标记。

**分组**：

```text
SC0011, SC0461
SC0012, SC0075, SC0232, SC0234, SC0441
SC0018, SC0152, SC0381
SC0045, SC0212, SC0316
SC0170, SC0085, SC0112
SC0185, SC0252
SC0200, SC0294, SC0297
SC0259, SC0379
SC0332, SC0126
SC0340, SC0399
SC0372, SC0472
SC0420, SC0452, SC0266
SC0460, SC0464, SC0394
```

### P1-02 Jaccard ≥0.85 高度相似（30 对 / 36 条）

**现象**：除 13 组完全重复外，还有 1 对接近重复（SC0013 与 SC0038，相似度 0.852）。36 条唯一 ID 均来自原始 500 条。

**建议**：与 P1-01 一并处理；优先保留表达更自然、信息更完整的一条。

**涉及样本（唯一 ID）**：

```text
SC0011 SC0012 SC0013 SC0018 SC0024 SC0038 SC0045 SC0075 SC0085 SC0112
SC0152 SC0165 SC0179 SC0185 SC0200 SC0212 SC0232 SC0234 SC0252 SC0286
SC0294 SC0296 SC0297 SC0312 SC0316 SC0331 SC0340 SC0372 SC0381 SC0399
SC0420 SC0441 SC0452 SC0460 SC0461 SC0464
```

（完整 30 对见 `quality_review.json` 的 `duplicates_jaccard`。）

### P1-03 多轮 intent 跨轮残留（11 条 / 22 个 turn）

**现象**：`a6_three_turn_supplement` 的 11 条样本，第二轮只问商品，却仍标 `["order","product"]`；第三轮只问 policy，却仍标 `["order","product","policy"]`。同一样本内 turn2/turn3 均存在“上一轮 intent 被继续保留”。

**原因**：planner 为多轮样本统一使用了全量 `gold_intents`，没有按“本轮用户消息”收敛 intent；slots 的上下文继承是对的，但 intent 被错误继承。

**影响**：模型会学到“每轮都重复历史意图”，和 system prompt 中 `intent` 表示“本轮用户诉求”的定义不一致；评估时 intent 指标会被虚高。

**建议**：intent 改为逐轮独立标注；slots 可以继承，intent 只保留本轮用户实际表达的诉求。第三轮 policy 样本应标 `["policy"]`。

**样本 ID**：

```text
EXP1223 EXP1224 EXP1225 EXP1226 EXP1227 EXP1228 EXP1229 EXP1230 EXP1231 EXP1232 EXP1233
```

### P1-04 无 page_action 却提示点击按钮（38 条）

**现象**：assistant 文本出现“点击下方按钮/点击下方”，但该轮 `page_action` 为 `null`。全部位于原始 500 条。

**原因**：原始数据生成时没有执行“无 page_action 不得提示按钮”的约束；后续扩展到这批数据才加入该规则。

**影响**：模型会学到在没有页面动作时也让用户点击不存在的按钮，和前端 schema/页面动作规则不一致。

**建议**：二选一：补充对应 `page_action`，或把话术改为“您可以在订单页面操作/请前往订单详情”。不要直接删除样本。

**样本 ID（38 条）**：

```text
SC0008 SC0019 SC0056 SC0064 SC0077 SC0079 SC0092 SC0094 SC0100 SC0107
SC0128 SC0144 SC0171 SC0172 SC0182 SC0183 SC0190 SC0220 SC0241 SC0249
SC0250 SC0271 SC0300 SC0305 SC0307 SC0341 SC0350 SC0357 SC0367 SC0370
SC0378 SC0380 SC0411 SC0435 SC0444 SC0449 SC0456 SC0469
```

### P1-05 知识库无结果转人工触发条件偏宽（9 条，待人工复核）

**现象**：A11 知识库无结果的 `REQUEST_HANDOFF` 样本中，有 9 条用户没有明确说“转人工/投诉/监管/报警/争议”等信号，只是表达着急、问规则、或说“没人回”。system prompt 写的是“不得仅因查不到答案就转人工”。

**原因**：A11 handoff 子类型的 `generation_notes` 只要求“客服说明没有规则并转人工”，没有强制用户先表达转人工/投诉/情绪升级。

**影响**：模型可能把“知识库查不到”直接学成“转人工”，与 system prompt 的转人工边界冲突；也可能造成转人工召回偏高。

**建议**：逐条人工复核。若保留 handoff，应在用户话术中补明确的转人工/投诉/情绪升级信号；否则改为 `DECLINE`，只说明“暂无相关规则，建议咨询人工”，不直接转接。

**样本 ID**：

```text
EXP1725 EXP1726 EXP1727 EXP1728 EXP1729
EXP1731 EXP1732 EXP1733 EXP1741
```

### P1-06 测试集覆盖不足

**现象**：

- `T12_kb_no_result` 只有 10 条（`TEST0256`–`TEST0265`），低于计划“每个新增能力至少 15–20 条”；
- 测试集没有 `browse_orders`、`open_order_detail`、`view_after_sales` 页面动作（0 条）；
- 测试集没有 `smalltalk` 样本；
- `T08_multi_intent`、`T09_conflict` 各 20 条，但内部子类型只有 1–2 条/种，单种组合覆盖偏薄（如 `product_order_triple`、`issue_type_conflict_handoff` 各 1 条）。

**影响**：测试集无法完整评估页面动作、知识库兜底、寒暄和多意图细分能力；对“每个 action_code ≥30”的训练集验收没有影响（训练集 6 个动作均 ≥30），但测试集覆盖不完整。

**建议**：在测试集补充 5–10 条 T12；为 browse/open/view 各补 15–20 条；补 15–20 条 smalltalk；T08/T09 各子类型至少补到 3–5 条。测试集扩充后再锁定。

**可追溯范围**：`test/test19.jsonl`（T01–T04）、`test/test20.jsonl`（T05–T09）、`test/test21.jsonl`（T10–T14）；T12 具体为 `TEST0256`–`TEST0265`。

### P2-01 0.70–0.85 高度相似（约 174 条 / 63 个簇）

**现象**：同 split 内 Jaccard 0.70–0.85 的样本约 174 条，形成 63 个相似簇。最大的几个簇：

```text
27 条：EXP0051 EXP0071 EXP0073 EXP0075 EXP0080 EXP1014 EXP1019 EXP1031
       EXP1033 EXP1034 EXP1035 EXP1041 EXP1042 SC0058 SC0128 SC0129
       SC0187 SC0189 SC0190 SC0259 SC0282 SC0364 SC0391 SC0407 SC0468
       SC0479 SC0495（logistics / tool_network_error 为主）

18 条：SC0072 SC0083 SC0086 SC0089 SC0140 SC0150 SC0180 SC0184 SC0218
       SC0238 SC0315 SC0323 SC0325 SC0333 SC0346 SC0356 SC0445 SC0488
       （conflict_address）

10 条：EXP0067 EXP0069 EXP0078 EXP0085 EXP0089 EXP1039 EXP1040 SC0052
       SC0145 SC0405（tool_network_error / logistics / unauthorized_order）

9 条：SC0007 SC0087 SC0131 SC0155 SC0165 SC0286 SC0331 SC0372 SC0490
      （modify_cancel）

9 条：TEST0031 TEST0032 TEST0037 TEST0038 TEST0044 TEST0050 TEST0051
      TEST0055 TEST0057（logistics_status）
```

**影响**：同一模板更换订单号/实体，表达多样性有限；不一定错误，但训练收益递减。

**建议**：优先处理最大簇和测试集同类簇；保留不同业务状态（未发货/运输中/已签收/异常）的样本，其余改写开场、句式和信息密度。P2 可在 P0/P1 之后再处理。

### P2-02 `apply_after_sale` + 仅 `after_sales` intent（10 条，待人工复核）

**现象**：真实对话参考的 `real_after_apply` 10 条，页面动作为 `apply_after_sale`，但 intent 只有 `after_sales`，没有 `refund`。

**原因**：真实用户话术是“申请售后”，planner 按“售后”标了 `after_sales`；但 taxonomy 中 `after_sales` 定义为“查询售后/退款进度”，`refund` 才是“申请退款、退货、换货”。

**影响**：申请售后到底应标 `after_sales` 还是 `refund`，当前口径不统一；10 条不足以形成系统性错误，但会影响 intent 指标。

**建议**：明确“申请售后”归类：若按页面动作 `apply_after_sale`，建议 intent 至少包含 `refund`（或定义 `after_sales` 覆盖申请）。在统一前标记人工复核。

**样本 ID**：

```text
REAL3065 REAL3066 REAL3067 REAL3068 REAL3069
REAL3070 REAL3071 REAL3072 REAL3073 REAL3074
```

### P2-03 真实对话参考占比偏低（100 / 2,330 = 4.3%）

**现象**：真实 `customer_service` 库只有 4 个会话、47 条带文本用户消息、27 种不同说法；Batch 22 生成 100 条：逐字 13、替换实体 85、参考改写 2。

**影响**：已满足“有一部分真实参考”的最低要求，但真实表达覆盖仍有限；模型对真实用户的口语、错别字、方言、长文本覆盖主要仍来自合成扩展。

**建议**：如果目标是真实线上鲁棒性，继续积累真实会话日志，优先补充真实用户原话（而不是复制真实客服答案，因为真实商品/订单世界与 fixture 不一致）。当前 100 条可作为第一批真实参考。

### P2-04 原始 500 条缺少 difficulty/category 元数据（500 条）

**现象**：原始 `all.jsonl` 没有 `difficulty`、`category`、`data_origin` 字段；最终合并时只能标为 `synthetic_original` 和 `unknown`。

**影响**：按难度分层统计、课程学习、难度平衡分析不完整；不影响训练本身。

**建议**：为原始 500 条补 difficulty（可用规则或人工抽检），或在报告中明确“难度统计只覆盖扩展 1,430 + 真实 100 + 测试 300”。

### P2-05 handoff 占比偏高（580 / 2,330 = 24.9%）

**现象**：REQUEST_HANDOFF 580 条，占 24.9%；其中 A1/A9/A5/A11 等场景本身要求转人工。

**影响**：如果真实业务转人工率远低于此，模型可能过度转人工；需要和业务基线对比。

**建议**：按能力域拆分统计（A1 明确转人工、A9 情绪/监管、A5 拒绝澄清、A11 知识库无结果），确认每类都是业务需要的；不要简单压低总量。

### P2-06 smalltalk 覆盖偏低（21 条 / 0.9%，测试集 0 条）

**现象**：8 个 intent 中 smalltalk 只有 21 条，测试集没有 smalltalk。

**影响**：模型对寒暄/无关输入的拒绝和引导能力评估不足；但 smalltalk 不是 3.3 的核心能力，优先级较低。

**建议**：补 20–30 条真实寒暄/无关输入，至少让测试集有 10–15 条。

---

## 4. 数据质量总体结论

1. **格式与工具约束整体合格**：2,330 条 JSONL 全部可解析；消息角色、AgentOutput 结构、工具名、工具参数、页面动作、订单/商品/用户存在性均通过审计；生产 `validate_answer` / `validate_page_action` 0 错误。
2. **存在 1 个必须先修的 P0**：89 条原始样本的 `split` 字段与文件不一致。它不是“答案错误”，但会造成评估切分泄漏风险，训练前必须修复。
3. **原始 500 条是主要质量问题来源**：13 组完全重复（35 条）、30 对高相似（36 条）、38 条“无 page_action 却提示按钮”全部来自原始 500 条；扩展数据和真实参考没有检出完全重复。
4. **扩展数据的标签一致性较好**：0 条 `validate_labels` / supervision 不一致 / 工具 schema 错误；唯一系统性标签问题是 11 条 A6 多轮 intent 跨轮残留。
5. **测试集覆盖不完整**：T12 只有 10 条，缺少 3 个页面动作和 smalltalk；测试集目前不能完整评估所有能力。
6. **真实数据比例偏低但已达标**：100 条真实参考（4.3%），有 `message_id/conversation_id/原文本` 可追溯；如果目标是真实线上鲁棒性，建议继续积累。

---

## 5. 是否建议进入下一阶段

**暂不建议直接进入训练阶段。**

建议按以下顺序处理：

1. **必须先修 P0-01**：统一回写 `split` 字段，并在训练/评估入口加断言；否则评估切分不可信。
2. **建议同批修 P1-01/P1-02**：对原始 500 条的 13 组完全重复和 30 对高相似做去重/改写；不要删除原始文件，在合并阶段排除或标记。
3. **建议同批修 P1-03/P1-04**：A6 多轮 intent 改为逐轮标注；38 条无 page_action 的按钮话术补 page_action 或改写。
4. **P1-05/P1-06 建议人工复核后再锁定测试集**：A11 转人工边界 9 条逐条确认；测试集补 T12、browse/open/view、smalltalk。
5. **P2 可在训练前一轮优化**：高相似簇、真实数据扩充、原始难度元数据、handoff 比例、smalltalk 覆盖。

完成 P0 + P1 后，可以进入下一阶段（数据修复/重新合并），再进入训练。当前数据“可用但不应直接锁定为最终训练集”。

---

## 附录：审查口径与可追溯文件

- `quality_review.json`：`issues.format`、`issues.labels`、`issues.business`、`issues.duplicates_exact`、`issues.duplicates_jaccard`、`issues.high_similar`、`stats`。
- `audit_report.json`：逐条工具/页面动作/生产校验结果。
- `final/train.jsonl`、`final/val.jsonl`、`final/test.jsonl`：本次审查对象。
- 原始文件 `out/all.jsonl`、`out/train.jsonl`、`out/val.jsonl`、`out/test.jsonl`：只读对照，未修改。
- Batch 22 真实参考来源：`finetune/data/real/reference_messages.json`（47 条真实用户消息，含 `message_id` / `conversation_id`）。
