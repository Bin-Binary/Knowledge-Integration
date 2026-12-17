# Langgraph 知识库生成会话耗时分析与优化报告

> **会话 ID**: `sess_26s7xweimxo4ftty`
> **日志文件**: `workspace/data/logs/sessions/sess_26s7xweimxo4ftty.log`（2813 行，507.2 KB）
> **时间范围**: 2026-12-15 11:08:08 ~ 14:28:09（共 200 分钟）
> **任务意图**: `complex_plan`（conf=1.00），路由至 `plan_solve_agent`
> **目标仓库**: `sources/Langgraph`（243 .py 文件，~19,861 行，~1.3 MB）
> **生成日期**: 2026-12-15

---

## 一、会话总览

| 指标 | 数值 |
|------|------|
| 会话总时长 | 200 分钟（11:08 ~ 14:28） |
| 计划版本 | v1 → v2 → v3（2 次重规划） |
| 规划步骤数 | 10（v1）→ 6（v2）→ 10（v3） |
| Worker 执行次数 | 13 次（含 5 次失败重试） |
| 成功完成步骤 | 4 / 10 |
| 失败类型 | TEMPORAL_TIMEOUT × 3，模型 400 错误 × 2，StreamTimeout × 1 |
| 有效工作时长 | 71.1 分钟（35.5%） |
| 浪费时长 | 128.9 分钟（64.5%） |
| 最终状态 | **未完成** — Step #7 backlinks 审计阶段 StreamTimeout 终止 |

---

## 二、阶段耗时分解

### 2.1 Plan v1（11:10:39，10 步，replan=False）

| 步骤 | 阶段 | 起止时间 | 耗时 | 状态 |
|------|------|----------|------|------|
| 计划生成 | BudgetResolve + Plan | 11:08:08 → 11:10:39 | 2.5 min | OK |
| #1 | terrain（overview + architecture） | 11:10:39 → 11:20:17 | **9.6 min** | OK |
| #2 (第1次) | submodules（23 个 topic） | 11:20:17 → 11:39:04 | 18.8 min | **TEMPORAL_TIMEOUT** |
| #2 (第2次) | submodules 重试 | 11:39:04 → 12:11:59 | **32.9 min** | OK |
| #3 | candidate-flows（25 条流程） | 12:11:59 → 12:25:36 | **13.6 min** | OK |
| #4 | repo-usecases（10 个场景） | 12:25:36 → 12:40:35 | **15.0 min** | OK |
| #5 (第1次) | supplements（contracts 契约页） | 12:40:35 → 12:56:02 | 15.5 min | **模型 400 错误** |

### 2.2 Plan v2（12:57:50，replan #1，6 个剩余步骤）

| 步骤 | 阶段 | 起止时间 | 耗时 | 状态 |
|------|------|----------|------|------|
| 重规划 | replan | 12:56:02 → 12:57:50 | 1.6 min | OK |
| #5 (第2次) | supplements + deep-dive | 12:57:50 → 13:32:15 | 34.4 min | **TEMPORAL_TIMEOUT** |
| #5 (第3次) | 重试 | 13:32:15 → 13:59:41 | 27.4 min | **TEMPORAL_TIMEOUT** |
| #5 (第4次) | 重试 | 13:59:41 → 14:23:14 | 23.5 min | **模型 400 错误** |

### 2.3 Plan v3（14:24:54，replan #2）

| 步骤 | 阶段 | 起止时间 | 耗时 | 状态 |
|------|------|----------|------|------|
| 重规划 | replan | 14:23:14 → 14:24:54 | 1.7 min | OK |
| #7 | backlinks 审计 | 14:24:54 → 14:28:09 | 3.3 min | **STREAM TIMEOUT**（会话终止） |

### 2.4 时间构成汇总

| 类别 | 分钟 | 占比 |
|------|------|------|
| **有效工作**（4 个成功步骤） | **71.1** | **35.5%** |
| TEMPORAL_TIMEOUT 浪费（3 次） | 80.6 | 40.3% |
| 模型 400 错误浪费（2 次） | 39.0 | 19.5% |
| 重规划开销（3 次计划生成） | 5.8 | 2.9% |
| StreamTimeout（会话过期） | 3.3 | 1.7% |
| **总浪费** | **128.9** | **64.5%** |

> **核心发现**：200 分钟会话中 64.5% 的时间浪费在重试、超时和错误上。Pipeline 最终未完成。

---

## 三、失败根因分析

### 3.1 TEMPORAL_TIMEOUT（80.6 分钟，3 次）

| 发生点 | 耗时 | 原因 |
|--------|------|------|
| Step #2 第 1 次（submodules） | 18.8 min | 单 worker 串行生成 23 个子模块目录（84 篇 md），超出 relay 超时阈值 |
| Step #5 第 2 次（supplements+deep-dive） | 34.4 min | 单 worker 承担契约页 + 7 条 P0 流程深挖（42 篇 md），任务过重 |
| Step #5 第 3 次（重试） | 27.4 min | 同上，恢复 memory refs 后继续超时 |

**根因**：单个 DeepAgent worker 承载的任务量过大（23 个 topic / 7 条流程），在串行执行模式下无法在 relay 超时窗口内完成。虽然 BudgetResolve 配置了 `concurrency=6`，但实际每步只分配 1 个 worker。

### 3.2 模型 400 "Unterminated string" 错误（39.0 分钟，2 次）

| 发生点 | 耗时 | 错误信息 |
|--------|------|----------|
| Step #5 第 1 次 | 15.5 min | `Unterminated string starting at: line 1 column 69 (char 68)` |
| Step #5 第 4 次 | 23.5 min | `Unterminated string starting at: line 1 column 13 (char 12)` |

**根因**：模型在生成大型结构化 JSON 输出时（如 11+ 个 Protocol 契约页的定义），输出在 `max_tokens` 边界处被截断，导致 JSON 不完整。`generate_structured` 方法无流式降级机制，400 错误后原地重试仍命中同样问题。

### 3.3 StreamTimeout（3.3 分钟，1 次）

| 发生点 | 耗时 | 原因 |
|--------|------|------|
| Step #7 backlinks 审计 | 3.3 min | 会话级 `timeout=12000s`（200 min）到达上限，整个 SSE 流被强制断开 |

**根因**：前序步骤累计浪费 128.9 分钟，导致会话总时长触及 12000 秒硬上限。此时 Step #7 刚开始执行第 7 轮 LLM 调用。

---

## 四、知识产物对比

### 4.1 三个仓库知识库规模对比

| 指标 | Langgraph | buildframe | cicd |
|------|-----------|------------|------|
| **总 .md 文件数** | **217** | 101 | 90 |
| **总大小** | 512.8 KB | 795.3 KB | 858.6 KB |
| **平均单文件大小** | 2.4 KB | 7.9 KB | 9.5 KB |
| 根级文件数 | 13 | 11 | 11 |
| flows/ 目录 | 110 md（28 个子目录） | 72 md | 42 md |
| submodules/ 目录 | 84 md（23 个子目录） | 15 md | 34 md |
| usecases/ 目录 | 10 md | 3 md | 3 md |
| global/ 目录 | **缺失** | **缺失** | **缺失** |
| contracts/ 目录 | **缺失** | **缺失** | **缺失** |
| domains/ 目录 | **缺失** | **缺失** | **缺失** |

### 4.2 根级文件差异

| 文件 | Langgraph | buildframe | cicd |
|------|-----------|------------|------|
| overview.md | YES | YES | YES |
| architecture.md | YES | YES | YES |
| candidate-flow.md | YES | YES | YES |
| api-surface.md | YES | YES | YES |
| api-depend.md | YES | YES | YES |
| data-models.md | YES | YES | YES |
| glossary.md | YES | YES | YES |
| specifications.md | YES | YES | YES |
| index.md | YES | no | no |
| log.md | YES | no | no |
| coverage.md | YES | no | no |
| global-relations.md | YES | no | no |
| backlinks-index.md | YES | no | no |
| constraints.md | no | YES | YES |
| human-interfaces.md | no | YES | YES |
| resource-analysis.md | no | YES | YES |

### 4.3 关键发现

1. **Langgraph 文件数量是 buildframe 的 2.4 倍**（217 vs 101），但单文件平均大小仅 2.4 KB（buildframe 7.9 KB），说明每页内容更薄
2. **Langgraph 缺失 3 个关键目录**（global/、contracts/、domains/）—— pipeline 在 Step #5 之后全部失败，未能完成契约视图、域视图、全局综合阶段
3. **buildframe / cicd 虽然文件数少但单页更厚**——可能使用早期 pipeline 版本或不同的生成策略，页面更综合、数量更精简
4. **三个仓库均未实现完整的五视图模型**——都缺少 global/ 和 contracts/ 目录，说明当前 pipeline 在后半段（Step #6~#10）普遍存在完成度问题
5. **Langgraph 独有 index.md / log.md / coverage.md / global-relations.md / backlinks-index.md**——这些是 v3 重规划后由 worker 生成的，但内容可能不完整（Step #7 被中断）

---

## 五、30 分钟优化方案

### 5.1 优化目标

| 指标 | 当前 | 目标 |
|------|------|------|
| 有效工作时长 | 71.1 min | ≤ 30 min |
| 需要加速比 | — | 2.4x |
| 浪费时间占比 | 64.5% | ≤ 10% |
| Pipeline 完成度 | 4/10 步 | 10/10 步 |

### 5.2 优化措施

#### 措施 1：并行化 submodules（Step #2）— 节省 ~25 min

将 23 个 topic 拆分为 4 个并行 worker（每个约 6 个 topic）：

| 模式 | 耗时 |
|------|------|
| 当前：1 worker × 33 min | 33 min |
| 优化后：4 workers × 8 min | **8 min 墙钟时间** |

#### 措施 2：并行化 deep-dive（Step #9）— 节省 ~30 min

将 7 条 P0 流程拆分为 7 个并行 worker（每流程 1 个 worker）：

| 模式 | 耗时 |
|------|------|
| 当前：1 worker，34+ min 超时 | 34+ min |
| 优化后：7 workers × 5 min | **5 min 墙钟时间** |

#### 措施 3：修复模型 400 "Unterminated string" 错误 — 节省 ~39 min

- 为 `generate_structured` 设置显式 `max_tokens` 上限，防止输出在 JSON 中途被截断
- 当输出 > 4K tokens 时，自动降级为流式输出模式
- 400 错误重试时自动缩减批次大小（如 11 个契约 → 拆分为 2 批 × 5-6 个）
- 在 `infra/llm/adapters.py` 中增加 JSON 完整性校验，截断时自动续写

#### 措施 4：合并 Steps #6→#7→#8→#10 为单个 "finalize" worker — 节省 ~10 min

这 4 个步骤均为轻量级页面生成任务（关系矩阵、反向链接审计、覆盖率报告、索引页、日志页），无需 4 次独立的 worker 启动开销：

| 模式 | 耗时 |
|------|------|
| 当前：4 个 worker 串行 | ~20 min（含启动开销） |
| 优化后：1 个合并 worker | **6 min** |

### 5.3 优化后 DAG 时序

```
Phase 1 (0~8 min):   Step #1 terrain（1 worker）
Phase 2 (8~16 min):  Step #2 submodules（4 并行 worker）+ Step #5 supplements（1 worker，min 8 启动）
Phase 3 (16~24 min): Step #3 candidate-flows（1）+ Step #9 deep-dive（7 并行）+ Step #4 usecases（1）
Phase 4 (24~30 min): Step #6+7+8+10 finalize（1 合并 worker）
```

| 阶段 | 墙钟时间 | 并发 worker 数 | 任务 |
|------|----------|----------------|------|
| 1 - 发现 | 8 min | 1 | terrain（overview + architecture） |
| 2 - 分解 | 8 min | 5 并行 | submodules(4) + supplements(1) |
| 3 - 细化 | 8 min | 9 并行 | flows(1) + deep-dive(7) + usecases(1) |
| 4 - 收官 | 6 min | 1 | relations + backlinks + coverage + index + log |
| **合计** | **30 min** | 最大 9 并发 |  |

### 5.4 需要修改的代码文件

| 文件 | 修改内容 |
|------|----------|
| `components/planning/strategies/dag_planner.py` | 将 DAG 依赖关系改为：Step #5 与 Steps #3/#4 并行；Step #9 改为按流程 fan-out 子任务 |
| `infra/deepagent/runner.py` | 提高 per-worker relay 超时阈值，或在 dispatch 前自动拆分大任务 |
| `infra/llm/adapters.py` | 为 `generate_structured` 增加 `max_tokens` 守卫 + 流式降级 + JSON 截断检测 |
| `components/planning/dispatcher.py` | 实现真正的并行 worker 调度（当前 concurrency=6 已配置但每步实际串行执行） |
| `infra/budget/resolution.py` | 调整 `concurrency` 参数从 6 → 9，匹配优化后 DAG 的最大并发度 |

---

## 六、控制论工具链断裂分析

### 6.1 cybernetics 工具调用实况

对会话日志全量检索 `cybernetics` 关键词，发现：

| 工具 | 调用次数 | 调用场景 | 调用者 |
|------|----------|----------|--------|
| `cybernetics__culminate_process` | **2 次** | Step #2 完成（12:10:05, trigger=TARGET_ACHIEVED, branch=submodules_stage_writer）；Step #3 完成（12:24:56, trigger=TARGET_ACHIEVED, branch=step3_candidate_flows） | repo_explorer |
| `cybernetics__reinject_baseline` | **0 次** | 从未调用 | — |
| `cybernetics__verify_artifacts` | **0 次** | 从未调用（且该工具在 `cybernetics_tools.py` 中**不存在**，仅在 `spec.py:31` 有幽灵引用） | — |

### 6.2 `reinject_baseline` 缺失的因果链

`cybernetics_tools.py` 的设计意图（见文件头注释）是形成 **Process → Event → Baseline → 下一 Process** 的闭环：

```
culminate_process（固化事件快照）→ reinject_baseline（汇聚+相位校验+注入基线）→ 下一阶段过程
```

但实际运行中，只有"固化"被执行，"重注入"从未发生。断裂点在 `components/planning/dispatcher.py:166-173`：

```python
# dispatcher.py 当前实现：接力上下文构造
relay_input = (
    f"{base_step_ctx.current_input}\n\n"
    f"【单步滚动接力通知 (第 {relay_count}/{self._max_step_relays} 棒)】\n"
    f"前置执行分支 `{relay_sig.branch_name}` 因 `{relay_sig.trigger}` 已主动阶段性交卷，"
    f"以下为已验证固化的阶段印记（包含已完成成果与待办清单）：\n"
    f"```json\n{imprint_json}\n```\n"
    f"请直接基于上述基准继续完成剩余未竟工作，严禁重复已完成的步骤！"
)
```

**问题**：dispatcher 捕获 `ProcessCulminationRelaySignal` 后，直接将 `imprint_legacy` 序列化为 JSON 文本注入下一棒 prompt，**跳过了 `reinject_baseline`**。这导致：

1. **相位滞后校验缺失**：无法检测事件印记是否已过期（`lag > 保质期`），过期基线被原样注入 → 下一棒可能基于陈旧信息决策
2. **印记反噬机制空转**：`reinject_baseline` 中的 counter-bite 逻辑（自动剔除过期分支并警告"严禁凭记忆猜想"）从未触发
3. **跨步骤基线断裂**：Step #1 → #2 → #3 之间虽有 `memory__store_note` + `memory__read_refs` 做记忆传递，但缺少结构化的事件快照校验，导致接力棒"已读文件清单"无强约束

### 6.3 与历史知识库的交叉验证

`knowledge_vault/20_wiki/debug/information/` 下沉淀了 3 份历史知识：

#### 6.3.1 预算卡 `budget_policy__complex_plan_write-2-3__high.md`

| 字段 | 历史知识推荐值 | budget_policy.json 实际值 | 会话日志实际生效值 |
|------|---------------|--------------------------|-------------------|
| `max_rounds` | **16** | 24 | **24** |
| `max_step_relays` | 3 | 3 | 3 |
| `max_replans` | 3 | 3 | 3 |
| `max_concurrency` | 6 | 6 | 6 |

> **关键发现**：历史知识推荐 `max_rounds=16`（单棒 16 轮 × 64 superstep，低于 `recursion_limit=120` 静态兜底），但 `budget_policy.json` 配置为 24。由于历史知识 `sample_size=4` 低于门禁阈值 20，`PolicyGate` 未放行 level_0/level_1，解析器回退到 level_2 种子（`budget_policy.json`），因此 **24 轮被实际执行**。
>
> 历史知识明确指出："轮次预算是行为天花板，不是需求——给 288 轮它就用 288 轮"。24 轮比推荐的 16 轮多出 50%，是导致单棒超时的重要因素。

#### 6.3.2 复盘手册 `info_reflect_kbgen_playbook_v1.md`

该手册基于 4 轮端到端观测总结出 7 条经验，其中 3 条与本次会话直接吻合：

| 经验条目 | 手册描述 | 本次会话表现 |
|----------|---------|-------------|
| **第二条：重复读是最大浪费** | "实测重复读率：run1 70%、run3 78%、run4 59%。最热重复文件 candidate-flow.md 被读 26~30 次" | 本次 candidate-flow.md / overview.md / architecture.md 被重复读 52 次（grep 统计），`memory__read_refs` 被调用 10 次但缺少跨步骤基线校验 |
| **第三条：验收即收卷** | "每个 stage 的通过条件是 exists 类文件存在性校验。落盘后立即核验，通过即收卷" | `culminate_process` 仅在 Step #2/#3 主动调用（TARGET_ACHIEVED），Step #5 的 3 次 TEMPORAL_TIMEOUT 都是系统被动触发，worker 未在验收通过后主动收卷 |
| **第六条：递归硬上限折算** | "recursion_per_round=4，16 轮 → 64，48 轮 → 192" | `recursion_per_round=4` 已生效（`spec.py:99`），但 `max_rounds=24 → 96 superstep` 仍低于 `recursion_limit=120`，软熔断可触发但单棒耗时过长 |

#### 6.3.3 粗键卡 `budget_policy__complex_plan__high.md`

相位 1（裸 intent，plan 尚未生成）使用粗键，与细键同源同步取值 `16/3/3/6`。但 `budget_policy.json` 中 `complex_plan` 条目配置为 `24/3/3/6`（**max_rounds 不一致**），导致相位 1 就已经给了 24 轮预算。

### 6.4 控制论工具未生效的根因分析

| 根因 | 影响 | 代码位置 |
|------|------|----------|
| **dispatcher 未调用 reinject_baseline** | 接力棒无相位校验，过期基线直接注入，重复读率 59%~78% | `dispatcher.py:166-173` |
| **worker 未主动调用 culminate_process(TARGET_ACHIEVED)** | 验收通过后不收卷，跑满 24 轮预算才被系统超时止损 | `default_workers.json` system_prompt 未强制要求 |
| **max_rounds=24 而非历史推荐的 16** | 单棒多跑 50% 轮次，加剧超时概率 | `budget_policy.json:23` |
| **concurrency=6 但 DAG 无并行分支** | 6 路并发上限形同虚设，实际每步 1 个 worker 串行 | `dag_planner.py` 依赖链设计 |
| **verify_artifacts 幽灵工具** | `spec.py:31` 声明了不存在的工具名，worker 若尝试调用会静默失败 | `spec.py:31` vs `cybernetics_tools.py`（仅有 2 个工具） |

### 6.5 控制论闭环修复方案

#### 修复 1：在 dispatcher 接力处自动调用 reinject_baseline

```python
# dispatcher.py 接力上下文构造处（当前 line 167-173）改为：
# 1. 收集本步骤所有已固化的事件快照
prior_events = self._collect_culminated_events(step.step_id, relay_history)
# 2. 调用 reinject_baseline 做相位校验 + 剔除过期基线
reinject_result = cybernetics_provider.reinject_baseline(
    next_branch_name=f"step{step.step_id}_relay{relay_count}",
    events=prior_events,
)
# 3. 仅注入校验通过的鲜活基线
relay_input = f"...{reinject_result}..."
```

**预期收益**：消除 59%~78% 的重复读率，每步骤节省 3~5 min 的重复扫描开销。

#### 修复 2：在 worker system_prompt 中强制验收即收卷

```json
// default_workers.json 中 repo_explorer / workspace_builder 的 system_prompt 追加：
"5. 每次落盘后立即用 ls/glob 核验目标文件存在性，若步骤声明的 exists 条件全部通过，
   必须立即调用 cybernetics__culminate_process(trigger='TARGET_ACHIEVED') 主动收卷，
   严禁继续探索或跑满轮次预算。"
```

**预期收益**：单步骤从跑满 24 轮（~15 min）缩减到验收即收卷（~8 min），节省 ~40% 单步耗时。

#### 修复 3：将 budget_policy.json 的 max_rounds 从 24 回调到 16

```json
// budget_policy.json line 23:
"max_rounds": 16  // 原值 24，历史知识推荐 16
```

**预期收益**：单棒预算收紧 33%，配合"验收即收卷"使单棒平均耗时从 15 min 降至 8 min。

#### 修复 4：删除 spec.py 中的幽灵工具引用

```python
# spec.py line 31: 删除 "cybernetics__verify_artifacts"
# 该工具在 cybernetics_tools.py 中不存在，仅保留：
# - cybernetics__culminate_process
# - cybernetics__reinject_baseline
```

#### 修复 5：在 03_tools.py 中显式注入 cybernetics_allowed_agents

```python
# app/assembly/stages/03_tools.py line 44-52 追加：
tool_registry = AggregatedToolRegistry.build_from_catalog(
    ...,
    cybernetics_allowed_agents=("repo_explorer", "workspace_builder"),  # 显式白名单
)
```

当前 `cybernetics_allowed_agents=None` 意味着所有 agent 都能拿到工具，但由于 system_prompt 未引导使用，worker 不会主动调用。显式白名单 + system_prompt 引导双保险。

---

## 七、更新后的优化方案（融合控制论修复）

### 7.1 优化措施总表（按优先级排序）

| 优先级 | 措施 | 预期收益 | 根因类别 | 实施难度 |
|--------|------|----------|----------|----------|
| **P0** | dispatcher 接力处自动调用 `reinject_baseline` | 消除 59%~78% 重复读，每步节省 3~5 min | 控制论闭环断裂 | 中 |
| **P0** | worker system_prompt 强制"验收即收卷" | 单步耗时降低 ~40% | 行为天花板 | 低 |
| **P0** | `budget_policy.json` max_rounds 从 24 → 16 | 单棒预算收紧 33% | 预算配置偏差 | 低 |
| **P0** | 修复模型 400 "Unterminated string" | 节省 39 min 模型错误重试 | 模型输出截断 | 低 |
| **P1** | 并行化 submodules（4 worker fan-out） | 节省 ~25 min | DAG 依赖串行 | 中 |
| **P1** | 并行化 deep-dive（7 worker fan-out） | 节省 ~30 min | DAG 依赖串行 | 中 |
| **P1** | 合并 Steps #6→#7→#8→#10 为单个 finalize worker | 节省 ~10 min | 步骤碎片化 | 低 |
| **P2** | 删除 `spec.py` 幽灵工具 `verify_artifacts` | 消除静默失败风险 | 代码一致性 | 极低 |
| **P2** | 显式注入 `cybernetics_allowed_agents` 白名单 | 工具可见性可控 | 防呆 | 极低 |

### 7.2 优化后预期耗时（控制论修复 + 并行化 + 预算收紧）

| 阶段 | 当前耗时 | 优化后耗时 | 优化来源 |
|------|----------|-----------|----------|
| Step #1 terrain | 9.6 min | 6 min | 验收即收卷 |
| Step #2 submodules | 33 min（含超时重试） | 6 min | 4 并行 + 验收即收卷 + max_rounds=16 |
| Step #3 candidate-flows | 13.6 min | 5 min | 验收即收卷 + max_rounds=16 |
| Step #4 repo-usecases | 15.0 min | 5 min | 验收即收卷 + max_rounds=16 |
| Step #5 supplements | 73 min（4 次失败） | 5 min | 400 修复 + 验收即收卷 + reinject_baseline |
| Step #6~#8+#10 finalize | 未完成 | 5 min | 合并为 1 个 worker |
| Step #9 deep-dive | 未完成 | 5 min | 7 并行 worker + reinject_baseline |
| **合计** | **200 min（未完成）** | **~37 min** | — |

> 注：37 min 略超 30 min 目标。若进一步将 Step #3/#4 与 Step #2 并行（Phase 2 合并），可压到 30 min 以内。

### 7.3 优化后 DAG 时序（含控制论闭环）

```
Phase 1 (0~6 min):   Step #1 terrain（1 worker）
                      ↓ culminate_process(TARGET_ACHIEVED)
Phase 2 (6~12 min):  Step #2 submodules（4 并行）+ Step #5 supplements（1 并行）
                      ↓ reinject_baseline([E1, E2a, E2b, E2c, E2d, E5])
Phase 3 (12~22 min): Step #3 flows（1）+ Step #9 deep-dive（7 并行）+ Step #4 usecases（1）
                      ↓ reinject_baseline([E3, E9a~E9g, E4])
Phase 4 (22~30 min): Step #6+7+8+10 finalize（1 合并 worker）
                      ↓ culminate_process(TARGET_ACHIEVED) → 完成
```

每个 Phase 间通过 `reinject_baseline` 校验前置事件鲜度，自动剔除过期基线，消除重复读。

---

## 八、结论与建议

### 8.1 当前状态评估

- **Pipeline 完成度**：40%（4/10 步骤成功，缺失 contracts/、domains/、global/、deep-dive P1 流程、最终综合页）
- **知识库可用性**：217 篇 md 已落盘，覆盖 overview / architecture / submodules(23) / flows(28) / usecases(10)，但缺少契约视图和全局视图
- **控制论闭环状态**：`culminate_process` 仅 2 次主动调用（Step #2/#3），`reinject_baseline` 0 次调用，闭环断裂
- **预算配置偏差**：`budget_policy.json` max_rounds=24，历史知识推荐 16，多出 50% 轮次预算
- **最大瓶颈**：控制论闭环断裂导致的重复读（59%~78%）+ 单 worker 串行超时（64.5% 浪费）

### 8.2 后续行动

1. **立即（P0）**：
   - 修改 `dispatcher.py` 接力处自动调用 `reinject_baseline`
   - 修改 `default_workers.json` system_prompt 强制"验收即收卷"
   - 修改 `budget_policy.json` max_rounds 从 24 → 16
   - 修复 `infra/llm/adapters.py` 模型 400 截断问题
2. **短期（P1）**：
   - 修改 `dag_planner.py` 实现 submodules/deep-dive 的 fan-out 并行调度
   - 合并 Steps #6~#8+#10 为单个 finalize worker
3. **长期（P2）**：
   - 清理 `spec.py` 幽灵工具引用
   - 在 `03_tools.py` 显式注入 `cybernetics_allowed_agents` 白名单
   - 累积 20+ 样本后激活 level_0 预算卡门禁，使历史知识自动成为权威源
   - 提升单页内容密度（从 2.4 KB → 5+ KB）

---

*报告生成工具: opencode (Tianzhou-Max)*
*报告路径: `workspace/data/reports/langgraph-kb-timing-analysis.md`*
*数据源: 会话日志 + 控制论工具源码 + 预算配置 + 历史知识库（3 份）*
