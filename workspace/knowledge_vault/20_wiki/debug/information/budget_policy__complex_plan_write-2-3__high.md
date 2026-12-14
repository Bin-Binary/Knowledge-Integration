---
info_id: "budget_policy__complex_plan_write-2-3__high"
cognizer_id: "reflection_agent"
topic: "budget_policy"
source: "chat://reflection/e2e_plan_002#budget_card_fine"
trace_id: "tr_73d3928aaef7410d"
max_rounds: 16
max_step_relays: 3
max_replans: 3
max_concurrency: 6
confidence: 0.72
sample_size: 4
policy_version: "v1"
maturity: "debug"
---

# 预算卡 · complex_plan/write|2-3 · high（细键 level_0）

## 核心摘要

> [!abstract] 一句话摘要
> 知识库生成类写盘长任务的经验预算：单棒 16 轮 × 最多 3 棒接力 = 单步上限 48 轮；原 48×6=288 轮会导致验收已满足仍持续深挖的过度理解。

## 原始切片明细

### 卡面数值

| 字段 | 取值 | 依据 |
|---|---|---|
| `max_rounds` | 16 | 单棒 16 轮约 64 superstep，低于 `recursion_limit=120` 静态兜底，软熔断先于硬递归触发 |
| `max_step_relays` | 3 | 实测汇总类步骤最多用 4 棒才收敛，3 棒可覆盖且留出止损边界 |
| `max_replans` | 3 | 接力机制上线后重规划需求归零（run3/run4 均为 0 次），保留 3 次兜底 |
| `max_concurrency` | 6 | 22 步计划中实测仅 1 次双步并行，依赖链偏重，6 路并发为上限而非期望值 |

### 经验证据（4 轮端到端观测，session=e2e_plan_002，指令 /plan 生成sources\Langgraph的知识库）

| 轮次 | 预算 | 墙钟 | 完成步 | 写盘文件 | 硬递归崩溃 | 接力 | 重复读率 |
|---|---|---|---|---|---|---|---|
| run1 | 48×6 | 612s | 6 | 4 | 12 | 0 | 70% |
| run2 | 48×6 | 638s | 4 | 45 | 6 | 0 | — |
| run3 | 48×6 | 1200s | 12 | 79 | 0 | 8 | 78% |
| run4 | 48×6 | 2925s | 9 | 190 | 0 | 12 | 59% |

### 关键结论：轮次预算是行为天花板，不是需求

worker 缺少验收条件已满足即主动交卷的判据，唯一终止条件是硬熔断。因此预算给多少就用多少：

- Step #19（global-synthesis，纯汇总已有内容）在 48×6 预算下用了 4 棒才收敛；
- index.md 在 04:18:27 已写入，之后仍继续深挖 Step #22；
- 最终产物 252 篇 / 1142K 字符，远超 10 个 stage 的最低要求。

### 生效条件说明

本卡位于 debug 成熟度层，sample_size=4 低于门禁阈值 20，当前未过 level_0/level_1 门禁，解析器会继续回退到 level_2 种子（config/budget_policy.json，已同步为 16/3）。待样本累积到 20 且 confidence >= 0.7 后，本卡自动成为权威源。

## 遗留问题

- 需要新增验收即收卷信号：当步骤声明的 exists 条件通过时直接发 ProcessCulminationSignal，而不是跑满预算
- 接力棒缺少已读文件清单约束，导致重复读率 59%~78%
