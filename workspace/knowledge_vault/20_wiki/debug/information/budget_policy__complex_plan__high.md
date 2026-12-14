---
info_id: "budget_policy__complex_plan__high"
cognizer_id: "reflection_agent"
topic: "budget_policy"
source: "chat://reflection/e2e_plan_002#budget_card_coarse"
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

# 预算卡 · complex_plan · high（粗键 level_1）

## 核心摘要

> [!abstract] 一句话摘要
> 复杂长任务的粗键兜底预算：相位 1（plan 尚未生成，仅有裸 intent）按此卡收紧 planner 探测轮次，单棒 16 轮 × 3 棒 = 48 轮。

## 原始切片明细

### 卡面数值

与细键卡 budget_policy__complex_plan_write-2-3__high 同源同步：max_rounds=16、max_step_relays=3、max_replans=3、max_concurrency=6。

### 两相位作用

| 相位 | 键 | 作用 |
|---|---|---|
| 相位 1 | complex_plan（裸 intent） | plan 尚不存在，先用粗键收紧 planner 自身的探测轮次，避免规划阶段无限探索 |
| 相位 2 | complex_plan/write\|2-3（细键） | plan 生成后按执行器签名细化，运行期覆盖 worker 轮次；只收紧不放开 |

### 门禁状态

sample_size=4 未达 20 门禁，当前由 level_2 种子（config/budget_policy.json）兜底，取值同为 16/3。

## 遗留问题

- 粗键与细键需保持数值同步，避免相位 1 与相位 2 出现预算跳变
