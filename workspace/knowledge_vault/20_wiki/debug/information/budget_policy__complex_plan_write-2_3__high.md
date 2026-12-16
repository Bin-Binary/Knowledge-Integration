---
artifact_id: budget_policy__complex_plan_write-2_3__high
task_type: complex_plan/write|2_3
complexity: high
max_rounds: 16
max_step_relays: 30
max_replans: 3
max_concurrency: 6
confidence: 0.57
sample_size: 1
policy_version: v1.1
---

# 预算卡候选 · complex_plan/write|2_3 · high

## 挖掘依据

- 累计样本量：1（达到门禁门槛后才会被上层采纳）
- 当前置信度：0.57
- 数值来源：反思 agent 对验真任务消耗快照的确定性推导，非模型自由裁决
- 命中层级：level_2
- 关联会话：sess_rep3_20261217

## 治理约束

- 本卡仅落 `debug` 候选区，`gold` / `release` 为强制只读，晋升需三阶段人工审核。
- 数值口径与 `level_0` wiki 卡完全一致，通过门禁后即可被四级层级键解析直接采纳。
