# SPEC：Token 结构指标驱动的上下文、记忆与反思自进化闭环

> **归档路径**：`docs/spec/SPEC-Token结构指标驱动的上下文记忆与反思自进化闭环.md`
> **主责组件**：`components/reflection`（反思系统 · 调节器）
> **协同模块**：`infra/observability`（传感器）、`infra/budget` & `components/planning`（执行器）
> **状态**：草案（Draft）
> **基线背景**：R5 全通关实测（`sess_r5_20261217`，36.5 min，0 次 400，总耗 `29,359,508` Token = `16,544,000` 缓存命中 + `11,640,887` 缓存未命中 + `1,175,321` 输出，实付 16.00 元）。
> **战略定位**：系统已跨越「正确性拐点」，架构大改的边际收益递减；演进重心正式转向**以 Token 结构占比作为无创遥测探针，度量上下文与记忆管理健康度，并通过反思系统驱动动态预算与知识体系按任务类型自进化**。
> **代码洁癖约束**：单文件 `<= 220` 行、零膨胀原位收敛（`Pure Functions + Guard Clause`）、单向分层（DIP）。

---

## 0. 认知备忘：Token 经济学背后的系统第一性原理（Why This Matters）

### 0.1 Token 结构占比究竟揭示了什么？
单看“总 Token 消耗”或“总金额”是模糊的，但把总 Token 拆解为三元结构占比——**缓存命中输入占比（`CacheHitRate`）**、**缓存未命中输入占比（`CacheMissRate`）**、**有效输出占比（`OutputRatio`）**——它就成了一台揭示系统内部熵增与重复劳动的“无创 X 光机”：
* **`CacheHitRate`（R5 实测 `56.3%`）**：揭示**对话前缀的连续性与稳定性**。越高说明单 Worker 内部在稳定复用历史前缀；越低说明历史消息列表在频繁被破坏或被冷启动打断。
* **`CacheMissRate`（R5 实测 `39.6%`）与 `Miss/Output` 信噪比（`9.9 : 1`）**：揭示**系统每轮吞入的“全新信息熵”与“跨 Worker 重读税”**。生成 117 万字有效输出却吞进 1,164 万全新未缓存输入，说明大量计算资源被消耗在“新起 Worker 重复读取同一批源码/模板”上。

#### 目标可达性数学反算（R5 基线 vs 目标态）
* **R5 基线实测**（总输入 `2,818.5 万` Token，缓存命中率 `56.3%`，输出 `117.5 万` Token）：
  * 标价成本 `30.12 元` → 叠加时段折扣实付 **`16.00 元`**。
* **情景 A（仅保前缀缓存，不减总输入）**：
  * 缓存命中率从 `56.3%` 提升至 `85%`（源码/模板前缀稳定，减少事后剪切破坏缓存）→ 标价降至 `16.78 元` / 实付 **`8.91 元`**。
* **情景 B（叠加步间记忆索引去重，总输入再降 20%）**：
  * 消除跨 Worker 重复读源码与模板（总输入降至 `2,255 万` Token）→ 标价降至 `14.12 元` / 实付 **`7.50 元`**（稳定落入 **6–8 元** 目标区间）。
* **工程结论**：**无需依赖外部模型降价**，仅靠控制论前馈限流与记忆索引复用即可物理达成 **50%+** 成本压降。

### 0.2 为什么占比项能侧面反映「上下文质量」？又和「记忆」有什么关系？
1. **与上下文管理（Context Management）的直接映射**：
   * 上下文管理的核心矛盾是**“防溢出剪切”与“保前缀缓存”的博弈**。
   * 当单轮批量读取大文件导致瞬时上下文飙升（如 R5 多次出现 `200KB > 49KB`）时，`DeepAgentContextWindowMiddleware` 会触发事后折叠剪切。**每一次折叠都会改写历史 `messages` 数组的前缀结构，直接击穿下一轮的网关 Prefix Cache**，把原本 `0.2 元/百万` 的缓存命中输入瞬间变成 `2.0 元/百万` 的未命中重算。
   * 因此，**`CacheHitRate` 越低，直接证明上下文管理处于“事后高频暴烈剪切”的亚健康状态**；健康的上下文管理应该是“源头前馈限流（单次小步读）+ 平滑增长”，让前缀缓存自然吃满。
2. **与记忆管理（Memory Management）的直接映射**：
   * 记忆系统的核心使命是**“以高密度语义卡片（`MemoryRef`）替代原始长文本的跨步骤传递”**。
   * 如果前序步骤已经把源码总结成卡片存入工作记忆，但下游 Worker 仍然因为缺少索引或召回不准而去重读几百行源码（R5 中 `server.py` 被读 9 次、模板被读 30+ 次），就会在账单上直接表现为 **`CacheMissTokens` 激增、`Miss/Output` 信噪比恶化**。
   * 因此，**`Miss/Output` 比值越高，直接证明跨步骤记忆复用失效、上下文重叠严重**。

### 0.3 上下文、记忆、Token 占比三者间的三角耦合关系

```text
                  ┌─────────────────────────────┐
                  │      记忆管理 (Memory)       │
                  │  决定“跨棒信息是否浓缩复用”   │
                  └──────────────┬──────────────┘
          记忆索引透传/召回精准 ──┤├── 记忆断层/召回失效
          (减少冷启动重读源码)   ││   (下游被迫重读原文)
                                 ▼▼
┌─────────────────────┐   影响   ┌─────────────────────────────┐
│  上下文管理 (Context) │◄───────►│     Token 占比结构 (指标)    │
│ 决定“单棒前缀是否稳定”│         │  · CacheHitRate (前缀稳定性) │
└──────────┬──────────┘         │  · Miss/Output (信息信噪比)  │
           │                    └─────────────────────────────┘
    源头限流不触发剪切 ──┘└── 读大文件触发剪切(前缀改写 -> 缓存失效)
```

* **记忆管“跨棒去重”**：记忆做得好 → 下游不重读原文 → 降低 `CacheMissTokens`；
* **上下文管“棒内稳态”**：上下文不暴涨、不频繁改写历史 → 提高 `CacheHitRate`；
* **Token 占比做“客观裁判”**：将上下文与记忆的隐性治理效果，转化为可量化、可对比、可归因的确定性数字。

### 0.4 为什么这是优化「反思系统」的必然逻辑依据？
1. **系统已过正确性拐点**：架构骨架（双图 + 中间件 + 动态预算袋）已验证能 100% 跑通长程任务，大改代码结构边际收益极低；真正的红利在于**参数配比与治理策略的精细化寻优**。
2. **反思系统之前“盲人摸象”**：过去 `BudgetReflectionAgent` 只看“任务是否成功（`completed`）”和“跑了多少轮”，缺乏衡量“过程是否臃肿、上下文是否重叠、记忆是否有效”的量化标尺，导致只要能跑通的“高耗能冗余配比”也能混进样本。
3. **引入 Token 占比后，反思系统获得真正的梯度方向**：它能按 `task_type`（任务类型粒度）自动识别出哪组配比既保证了 100% 正确性、又实现了更高的 `CacheHitRate` 与更低的 `Miss/Output`，从而通过**帕累托冒泡**完成任务类型粒度的动态集成迭代。

### 0.5 跨域关联与正负向因果矩阵（控制论 · 动态预算 · 知识体系）

| 涉及领域 | 调控机制 / 旋钮 | 对 `CacheHitRate` 影响 | 对 `CacheMiss` 影响 | 对总成本/耗时影响 | 因果逻辑说明 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **控制论 (`infra/cybernetics`)** | **前馈源头限流** (`max_read_file_chars`) vs **事后反馈剪切** (`ContextWindow`) | **正向 (++)** | **负向 (-)** | **先降后升（U型）** | 前馈限流阻止单轮 200KB 尖峰，避免触发反馈剪切改写历史前缀；但压得过低会诱发多轮重读导致轮次与熔断上升 |
| **控制论 (`infra/cybernetics`)** | **基线快照 TTL** (`baseline_ttl_*`) | **正向 (+)** | **负向 (-)** | **负向 (-)** | 合理 TTL 避免印记反噬丢弃基线，防止接力 Worker 退化为全量重扫 |
| **动态预算 (`infra/budget`)** | **上下文软上限** (`max_context_bytes`) | **正向 (+)**（适度放宽） | **双向 (~)** | **先降后升（U型）** | 过小会频繁触发折叠破坏缓存（命中率暴跌）；过大则单轮推理变慢。需按 `task_type` 寻找帕累托拐点 |
| **记忆与知识体系 (`memory` & `20_wiki`)** | **步间记忆索引透传** (`inject_prior_memory_index`) & **知识召回** (`memory_recall_top_k`) | **正向 (+)**（减少新起 Worker 轮次） | **负向 (--)** | **负向 (--)** | 静态模板/Schema 固化进 SystemPrompt 吃满缓存；前置 `MemoryRef` 索引替代重读源码，直接削减未命中输入 |

---

## 1. 三条防劣化硬前提（Architectural Guardrails）

为防止“动态帕累托冒泡”在落地过程中变成新的系统劣化源，**以下三条硬前提为不可逾越的架构约束**：

### S1：遥测是硬前置（Telemetry Before Optimization）
* **现状问题**：当前运行日志中 `usage` 细项为空（R5 全日志仅 2 处含 Token 字样且均为文案与 TTFT），反思系统对真实 Token 成本完全“零感知”。
* **硬约束**：在 `infra/observability` 完成 `cache_hit_tokens`、`cache_miss_tokens`、`output_tokens` 的自采与落盘之前，**严禁开启基于成本的预算卡自动覆盖**。没有自采数据，动态冒泡就是无源之水，无法自证也无法跨轮对比。

### S2：三指标必须联合评分（Joint Multi-Objective Scoring）
* **局部贪心陷阱**：单一压低 `max_read_file_chars` 虽然能提高前缀缓存命中率，但若单次读取信息量不足，会诱发 **「证据不足 → 反复补读 → 推理轮次飙升 → 触发 `TEMPORAL_TIMEOUT` 接力熔断率上升」**（正如早期过度收紧 `max_rounds` 导致的倒缩教训）。
* **硬约束**：严禁对单个旋钮独立贪心调参，也严禁只看 `CacheHitRate` 单指标评分。`EfficiencyScore` 必须联合评估 **（1）前缀缓存命中率 +（2）未命中/输出信噪比 +（3）单棒收卷率 / 接力熔断率** 三大维度，抑制“高命中率但高熔断空转”的伪最优解。

### S3：质量硬门禁不可省（Quality Gate First）
* **劣币驱逐良币风险**：引入多目标评分超参后，在未充分定标阶段，极易把“少读少写、草率交卷、便宜但低质”的配比误判为高分并冒泡上位。
* **硬约束**：**正确性与完整性永远一票否决经济性**。只有同时满足以下全部质量前置条件的会话，其 `EfficiencyScore` 才允许进入反思冒泡通道（否则强制判 `0.0` 分并丢弃）：
  1. 会话终态为 `Status == "completed"`（非 `degraded` / `failed`）；
  2. `http_400_count == 0` 且 `http_5xx_count == 0`；
  3. 计划步骤完成率 `completed_steps / total_steps == 100%`；
  4. 产出的知识库终检门禁通过（`broken_wikilinks == 0`）。

---

## 2. 全链路闭环拓扑（传感器 → 调节器 → 执行器）

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    1. 传感器：遥测 Token 结构指标采集 (S1)              │
│  infra/observability 聚合单次会话的 cache_hit / cache_miss / output     │
│  与接力熔断次数 -> 写入 SessionArchiveRecorder                          │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    2. 调节器：质量门禁 + 三指标联合评分 (S2 & S3)        │
│  components/reflection 先过质量一票否决门禁，再算联合 EfficiencyScore： │
│  · 任一质量门禁不达标 / 指标恶化 -> 阻断冒泡，回退历史最优基线           │
│  · 质量全过 + 联合评分帕累托改进 -> 冒泡更新 20_wiki 权威预算卡         │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    3. 执行器：预算与上下文/记忆杠杆旋钮                 │
│  infra/budget 按 task_type 下发最优配比（bind_kwargs Auto-DI）：        │
│  · max_read_file_chars（源头限流防剪切破坏前缀缓存）                    │
│  · memory_recall_top_k / inject_prior_memory_index（抑制跨棒重读税）    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 3. 遥测传感器设计（`infra/observability`）

### 3.1 Token 与执行效率细项聚合（零入侵拦截）
在现有 LLM 调用观测切面（`infra/llm` 回调或 `infra/observability` 指标累加器）中，从响应的 `response_metadata["token_usage"]` 提取三项原语并按 `trace_id` 累加：
* `cache_hit_tokens`：`prompt_tokens_details.cached_tokens`（默认 `0`）
* `cache_miss_tokens`：`max(0, prompt_tokens - cache_hit_tokens)`
* `output_tokens`：`completion_tokens`

### 3.2 会话档案持久化（`SessionArchiveRecorder`）
会话结束归档时，将原始计数与质量/效率探针写入会话指标快照（供反思 Agent 消费）：

| 指标字段 | 计算公式 | R5 基线实测 | 健康目标区间 | 反映的系统维度 |
| :--- | :--- | :---: | :---: | :--- |
| `cache_hit_rate` | `cache_hit / (cache_hit + cache_miss)` | `56.3%` | `>= 80%` | **上下文前缀稳定性** |
| `miss_to_output_ratio` | `cache_miss / max(1, output)` | `9.9 : 1` | `<= 6.0 : 1` | **记忆与检索信噪比** |
| `relay_overhead_rate` | `relay_triggers / max(1, total_steps)` | `9 / 28 (32%)` | `<= 15%` | **单棒粒度与证据充足度（防过度切碎）** |
| `broken_links_count` | 终检断链扫描计数 | `0` | `== 0` | **质量硬门禁指标** |

---

## 4. 执行器杠杆：补齐去重与限流预算旋钮（`infra/budget`）

在 `config/execution_budget.py` 的 18 项白名单基础上，新增 **2 项** 控制重叠上下文的标量杠杆（总计 20 项，依然通过 `bind_kwargs` 下发）：

| 新增资源键名 | 静态默认值 (`level_3`) | `complex_plan` 推荐种子 | 消费方与作用原语 |
| :--- | :---: | :---: | :--- |
| `max_read_file_chars` | `8000` | `6000` | **源头限流（`Feedforward Cap`）**：限制单次 `read_file` 返回字符数，防止单轮并发读 8 个文件产生 200KB 尖峰触发剪切破坏前缀缓存 |
| `inject_prior_memory_index` | `1` (开关 `0/1`) | `1` | **步间索引透传（`Index-First Recall`）**：`DagTaskDispatcher` 派发后续步骤时，自动注入前置依赖步骤产出的 `MemoryRef` 摘要清单，抑制跨 Worker 重读源码 |

---

## 5. 反思帕累托冒泡算法（`components/reflection`）

### 5.1 质量门禁 + 三指标联合评分纯函数（`scoring.py` 独立纯算子，`<= 90` 行）
在 `components/reflection/` 下新增无状态纯函数 `compute_efficiency_score(metrics)`，不引入任何新类：

```python
def compute_efficiency_score(m: SessionTelemetryMetrics) -> float:
    # S3: 质量硬门禁卫语句（一票否决）
    if (
        m.status != "completed"
        or m.http_400_count > 0
        or m.completed_steps < m.total_steps
        or m.broken_links_count > 0
        or m.output_tokens <= 0
    ):
        return 0.0

    # S2: 三指标联合归一化评分（防单一压低读取上限诱发高熔断重读）
    hit_score = min(1.0, m.cache_hit_rate / 0.85)
    ratio_score = min(1.0, 6.0 / max(1.0, m.miss_to_output_ratio))
    relay_stability = max(0.0, 1.0 - m.relay_overhead_rate)
    return round(0.45 * hit_score + 0.35 * ratio_score + 0.20 * relay_stability, 4)
```

### 5.2 冒泡与回退策略（`BudgetReflectionAgent`）
每次任务成功归档后，按 `(task_type, complexity)` 检索 `20_wiki` 中对应的候选预算卡：
* **场景 A：质量达标且联合评分帕累托改进（`new_score > card.best_score + 0.03`）**：
  * 将本次会话实际生效的 `allocations` 写入卡片作为新的推荐配比，`best_score = new_score`，`sample_size += 1`，`confidence` 步进提升（如 `+0.05` 上限 `0.95`）。
* **场景 B：质量达标且指标持平（`|new_score - card.best_score| <= 0.03`）**：
  * 保持卡片现有 `allocations` 不变，仅累加 `sample_size += 1` 积累置信度以冲刺 `PolicyGate` 门禁（`sample_size >= 20`）。
* **场景 C：质量门禁未过（`new_score == 0.0`）或联合评分显著恶化（`new_score < card.best_score - 0.05`）**：
  * **阻断冒泡（`Rollback Guard`）**：不覆盖卡片配比，记录一条回归告警日志（标注具体恶化维度：`cache_hit_rate`、`miss_to_output_ratio` 或 `relay_overhead_rate`），下一次会话自动回退使用卡片记录的历史最优配比。

---

## 6. 分阶段实施与验收标准

### Phase 1：遥测硬前置与执行器旋钮（预计改动 4 个文件，均 `<= 220` 行）
* **改动点**：
  1. `infra/observability` 响应统计器增加 `cache_hit_tokens` / `cache_miss_tokens` / `output_tokens` 累加并落盘至 `SessionArchiveRecorder`。
  2. `config/execution_budget.py` 与 `budget_policy.json` 补入 `max_read_file_chars=6000`、`inject_prior_memory_index=1`。
  3. `DagTaskDispatcher` 派发任务时透传前置步骤 `MemoryRef` 摘要列表；`read_file` 工具通过 `bind_kwargs` 接收 `max_read_file_chars`。
* **验收标准**：单测验证 `usage` 细项准确拆分且日志可观测；模拟前序步骤产出 2 张记忆卡时，下游步骤输入自动包含卡片索引。

### Phase 2：质量门禁 + 反思三指标联合冒泡（预计改动 2 个文件，均 `<= 220` 行）
* **改动点**：
  1. 新增 `components/reflection/scoring.py` 纯函数模块（实现 S3 质量硬门禁与 S2 三指标联合 `EfficiencyScore`）。
  2. `components/reflection/agent.py` 接入评分对比与冒泡/阻断逻辑，将 `best_score`、`cache_hit_rate`、`miss_to_output_ratio`、`relay_overhead_rate` 写入 `20_wiki` 预算卡 front-matter。
* **验收标准**：
  * 单元测试覆盖“断链 > 0 或未全完时强制判 0 分”、“单压读上限导致熔断率飙升时联合评分下降并阻断冒泡”、“高命中率 + 低熔断新配比成功冒泡覆盖旧配比”三个核心场景。
  * 重跑 `/plan 生成sources/Langgraph`，对比 R5 基线（`2,936 万 Token / 56.3% 命中率 / 16.00 元`），验证缓存命中率提升至 `>= 75%`、单次实付成本降至 **6–8 元** 区间且断链保持 `0`。
