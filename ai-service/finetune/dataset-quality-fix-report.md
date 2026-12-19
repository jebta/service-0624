# 微调数据集质量修正报告

修正对象：`finetune/data/out/final/`。
原则：原始 500 条文件保持只读；修正只作用于最终合并副本、扩展批次和测试集补充分片。

---

## 1. 修正结果总览

| 项目 | 修正前 | 修正后 |
|---|---:|---:|
| 总样本 | 2,330 | **2,370** |
| train | 1,841 | **1,817** |
| val | 189 | **184** |
| test | 300 | **369** |
| 完全重复组 | 13 组 / 35 条 | **0** |
| Jaccard ≥0.85 | 30 对 / 36 条 | **0** |
| split 字段与文件不一致 | 89 条 | **0** |
| 无 page_action 却提示按钮 | 38 条 | **0** |
| 多轮 intent 跨轮残留 | 11 条 | **0** |
| 知识库转人工触发条件待复核 | 9 条 | **0（已补明确转人工信号）** |
| 工具/参数/页面动作/生产校验错误 | 0 | **0** |
| `validate_labels` / supervision 一致性错误 | 0 | **0** |

复审脚本结果：

- `audit_final.py`：train 1,817 / val 184 / test 369，**0 错误**；
- `quality_review.py`：format 0、labels 0、business 0、exact duplicate 0、Jaccard ≥0.85 0；
- 仅剩 P2 高度相似 198 对（0.70–0.85）。

---

## 2. P0 修正

### P0-01 split 字段与文件不一致（89 条）

**修正方式**：`finalize_dataset.py` 在按 90/10 重新切分后，统一回写 `sample["split"]` 为实际文件 split；test 全部写为 `test`。

**复审**：`quality_review.py` format_errors = 0；不存在“文件 train、字段 val/test”的样本。

---

## 3. P1 修正

### P1-01/P1-02 完全重复与 Jaccard ≥0.85

**修正方式**：在最终合并阶段做用户话术归一化 + 3-gram Jaccard ≥0.85 去重；每个重复簇保留信息量更高的一条（优先轮次多、assistant 文本更长），其余不进入最终 train/val。

**结果**：排除 29 条，明细在 `finetune/data/out/final/dedup_excluded.json`；最终 train/val 内 exact duplicate = 0，Jaccard ≥0.85 = 0。

**说明**：原始 `all.jsonl` / `train.jsonl` 等文件未修改；29 条只是不进入最终合并副本。

### P1-03 多轮 intent 跨轮残留（11 条）

**修正方式**：修改 `plans_batch10.py` 的 `a6_three_turn_supplement`：第二轮改标 `["product"]`，第三轮改标 `["policy"]`；重新生成 Batch 10（80 条，0 失败）。

**复审**：11 条样本逐轮 intent 为 `[order] -> [product] -> [policy]`，`quality_review.py` business_errors 中不再出现“order intent 但无订单类工具”。

### P1-04 无 page_action 却提示按钮（38 条）

**修正方式**：`finalize_dataset.py` 对最终副本统一改写：没有 `page_action` 的轮次，把“点击下方按钮/点击下方/下方按钮”替换为“在对应订单页面操作”。

**复审**：`quality_review.py` 中该问题 = 0；原始 500 条文件未修改。

### P1-05 知识库无结果转人工触发条件偏宽（9 条）

**修正方式**：对 9 条样本的最后一轮用户话术追加“，麻烦帮我转人工。”，让 handoff 有明确的用户请求信号，与 system prompt 的转人工规则一致。

**样本**：`EXP1725 EXP1726 EXP1727 EXP1728 EXP1729 EXP1731 EXP1732 EXP1733 EXP1741`。

**复审**：9 条均保留 `REQUEST_HANDOFF`，且用户话术明确包含“转人工”；业务规则检查 0 错误。

### P1-06 测试集覆盖不足

**修正方式**：新增测试集补充分片 Batch 23（69 条，`test/test23.jsonl`）：

| 补充能力 | 数量 |
|---|---:|
| T12 知识库无结果 | 10 |
| browse_orders | 15 |
| open_order_detail | 15 |
| view_after_sales | 15 |
| smalltalk | 14 |

**复审**：

- 测试集总 369 条；
- T12 合计 20 条（原 10 + 新 10）；
- 6 个页面动作在测试集中均有覆盖：apply 33 / browse 15 / open 15 / view 15 / edit 11 / cancel 10；
- smalltalk 测试 14 条；
- 测试集与 train/val 的 exact + Jaccard ≥0.85 交叉检查 = 0；
- 测试集难度 117 easy / 154 medium / 98 hard，比例约 31.7% / 41.7% / 26.6%，与计划的 30% / 43.3% / 26.7% 接近。

---

## 4. 剩余 P2（未自动修改，建议后续优化）

1. **0.70–0.85 高度相似 198 对**：主要集中在 logistics、tool_network_error、conflict_address、modify_cancel 等模板；不影响正确性，但表达多样性仍可提升。
2. **`apply_after_sale` + 仅 `after_sales` intent 10 条**（`REAL3065`–`REAL3074`）：售后申请到底归 `after_sales` 还是 `refund` 需要产品/标注口径确认，暂标人工复核。
3. **真实对话参考占比 100 / 2,370 = 4.2%**：已满足“有真实参考”的最低要求；若目标是线上鲁棒性，建议继续积累真实日志。
4. **原始 500 条中保留的 471 条仍无 difficulty/category 元数据**：不影响训练，影响按难度统计。
5. **T08/T09 子类型仍偏薄**：测试集 multi/conflict 各 20 条，但部分子类型只有 1–2 条；建议下一轮各补 3–5 条。
6. **handoff 占比仍偏高**（约 24%）：其中 A1/A9/A5/A11 本身要求转人工，需要和业务基线对比后再决定是否压缩。

---

## 5. 当前最终数据

| 文件 | 数量 |
|---|---:|
| `final/train.jsonl` | 1,817 |
| `final/val.jsonl` | 184 |
| `final/test.jsonl` | 369 |
| **合计** | **2,370** |

来源：`synthetic_original` 471（原始重复已排除 29）、`synthetic` 1,430、`real_reference` 100、`synthetic_test` 369。

配套文件：

- `final/stats.json`：最终分布；
- `final/audit_report.json`：逐条工具/页面动作/生产校验，0 错误；
- `final/dedup_excluded.json`：29 条排除明细；
- `finetune/data/out/quality_review.json`：修正后复审明细。

---

## 6. 结论

P0 与全部 P1 问题已修复并通过复审；工具 schema、页面动作、生产 `validate_answer` / `validate_page_action`、标签一致性均为 0 错误。剩余仅 P2 优化项和 10 条待确认的售后 intent 口径。

**可以进入下一阶段（数据修复完成，可开始训练准备）**；建议训练前先确认 `apply_after_sale` 的 intent 口径，并在训练后针对 0.70–0.85 高相似簇做一次错误分析。
