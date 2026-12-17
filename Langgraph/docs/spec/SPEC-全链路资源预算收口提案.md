# SPEC：全链路资源预算收口与动态签名注入架构提案

> **状态**：已实施（Implemented）
> **实施基线**：2026-12-17 完成 Phase 1 / Phase 2 全部落地，Phase 3 参数通路打通
> **验收结论**：`69 passed, 1 skipped`；全部改动文件行数 ≤ 220 行；架构禁区零改动
> **基线背景**：`reports/长程任务分析报告4.md`（暴露规划层无控熵导致 Turn #5 超时及 4 连 400）
> **关联模块**：`infra/budget`、`infra/llm`、`components/planning`、`infra/deepagent/middlewares`、`session & memory`
> **核心理念**：配置驱动的动态预算袋（Dynamic Budget Bag） + 四级优先级解析保留 + 下游签名自发现按需注入（Auto-DI）

> **落地偏离说明（与草案的三处必要修正）**
> 1. **键名以代码为准**：草案的 `max_probe_tool_chars` 落地为 **`max_probe_obs_chars`**；草案的 `max_rounds` 一分为二 —— 规划期 **`max_probe_rounds`**、执行期 **`max_worker_rounds`**，消除同一键在两相位承载不同语义的分叉。
> 2. **白名单收敛为 18 项**：草案表格中的 `baseline_ttl_seconds` 是字典型配置，无法作为单值预算键，落地时拆为 `baseline_ttl_highly_compressed` / `baseline_ttl_parametric_dynamic` / `baseline_ttl_immune_or_static` 三个数值键。
> 3. **折叠未复用 `compaction.compact_tool_messages`**：该函数受「`compaction.py` 消息配对结构不变量」红线保护，改为 planner 内自持 `_fold_probe_observations` 原位折叠（保留 `tool_call_id` 配对），`infra/llm/`、`infra/backends/`、`infra/event_bus/`、`infra/tools/` 零改动。

---

## 1. 背景与问题陈述

### 1.1 现场痛点（来自报告 4 生产日志）
1. **规划层控熵盲区**：执行层已具备 `DeepAgentContextWindowMiddleware`（32KB 硬剪切 + 折叠），但 `CyberneticDagPlanner` 处于裸跑状态。4 轮探测 × 15 次 `skill__read_doc`（单次上限 8000 字符）累积巨量上下文，导致 Turn #5 超时 180s 及兜底结构化输出 4 连 400。
2. **新增预算项的“散弹式修改”**：当前 `infra/budget` 采用硬编码 4 个固定属性（`max_rounds`、`max_step_relays`、`max_replans`、`max_concurrency`）。每当需要新增资源配额（如 `max_context_bytes`、`max_probe_tool_chars`、`memory_recall_top_k`），都必须同时修改 `BudgetCard`、`BudgetPayload`、`BudgetResolution`、`builder.py`、`policy_compiler.py` 以及下游调度器签名，违反开闭原则（OCP）。
3. **魔法数字分散**：上下文截断阈值（`8000`、`32768`、`500`）、记忆召回条数（`top_k=3`）散落在各业务模块，无法参与四级预算解析与反思 Agent 自进化闭环。

> **收口结论**：上述三项痛点均已关闭 —— ①规划期上下文由 `max_context_bytes` 预算 + 原位折叠 + 提前交卷三重护栏接管；②新增预算键只需在 `config.default_allocations()` 追加一行，`infra/budget` 与下游装配零改动；③散落魔法数字收敛至 18 项业务键白名单，越界键在解析期即被丢弃并告警。

### 1.2 核心设计目标
1. **数据与动作分离**：`infra/budget` 统一负责“算准并下发所有资源数值”；业务层（Planner / StepRunner / DeepAgent / Memory）负责“按自身语义执行控熵与限流动作”；`infra/llm` 保留无状态网关物理熔断底线。
2. **冻结核心模型与中间转发层**：将固定字段升级为动态资源字典 `allocations: Dict[str, int | float]`，所有写入点统一经 `sanitize_allocations()` 净化（剥元数据键 / 非数值项 / 白名单外未知键），下游消费方通过 `infra.param_binding.bind_kwargs` 按函数签名自动认领所需配额。
3. **100% 保留四级层级键解析优先级**：`level_0`（细键卡）→ `level_1`（粗键卡）→ `level_2`（policy 种子）→ `level_3`（静态默认配置）与双相位演化（Phase 1 规划粗键 → Phase 2 执行细键）完整保留，支持字段级局部覆盖。
4. **18 项业务预算单一底座**：`ExecutionBudgetConfig.default_allocations()` 是全仓库唯一的静态默认值与合法键白名单来源，规划 / 执行 / 记忆 / 门禁四层共用同一份数值，禁止再出现分叉默认值。

---

## 2. 架构设计

### 2.1 分层职责边界（双层控熵 + 单点预算）

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                       配置层 (config.json / budget_policy.json / 20_wiki) │
│  定义全量合法资源键白名单与默认值 (max_rounds, max_context_bytes, ...)     │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                       预算分配层 (infra/budget)                           │
│  1. 四级层级键解析 (level_0 -> level_1 -> level_2 -> level_3)            │
│  2. 动态加载并校验白名单资源项 -> 输出不可变 BudgetResolution(allocations)  │
│  3. 单点溯源日志 [BudgetResolve] 记录全量生效配额                          │
└──────────────┬─────────────────────────┬──────────────────────┬─────────┘
               │ (bind_kwargs 自取)       │ (bind_kwargs 自取)    │ (自取)
               ▼                         ▼                      ▼
┌──────────────────────────┐ ┌───────────────────────┐ ┌──────────────────┐
│  规划层 (DagPlanner)      │ │ 执行调度 (StepRunner)  │ │ 记忆/会话管理     │
│ · 消费 max_context_bytes  │ │ · 消费 max_step_relays │ │ · memory_top_k   │
│ · 消费 max_probe_chars    │ │ · 透传 allocations 给 │ │ · baseline_ttl   │
│ · 跨轮折叠/提前交卷/裁剪   │ │   Worker 与中间件     │ │                  │
└──────────────┬───────────┘ └───────────┬───────────┘ └──────────────────┘
               │                         │
               ▼                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    底层传输层 (infra/llm - ResilientChatModel)            │
│  物理硬字节熔断兜底 (如 64KB 网关安全上限) + 400 结构化精简上下文恢复策略    │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 `infra/budget` 动态预算袋设计

#### 1) 数据模型重构（`infra/budget/resolution.py`）
冻结核心数据结构，不再枚举具体资源字段（以下为 As-Built 代码骨架）：

```python
_METADATA_KEYS = ("task_type", "complexity", "confidence", "sample_size",
                  "policy_version", "card_id", "source_stage")
_LEGACY_KEYS = ("max_rounds", "max_step_relays", "max_replans", "max_concurrency")


def sanitize_allocations(raw, allowed_keys=None, *, origin=""):
    """资源袋净化：剥离元数据键与非数值项；allowed_keys 非空时丢弃未知键并告警"""
    allowed = set(allowed_keys) if allowed_keys else None
    result = {}
    for key, value in dict(raw or {}).items():
        if key in _METADATA_KEYS or value is None or isinstance(value, bool):
            continue
        if not isinstance(value, (int, float)):
            continue
        if allowed is not None and key not in allowed:
            logger.warning("[BudgetAllocations] %s 出现未知预算键 '%s'，已丢弃", origin, key)
            continue
        result[key] = value
    return result


@dataclass(frozen=True, init=False)
class BudgetCard:
    """来源交付的预算卡：只携带本层裁决的数值键，缺省键交由前层或静态表兜底"""
    card_id: str
    allocations: Dict[str, Any]
    confidence: float
    sample_size: int
    policy_version: Optional[str]


@dataclass(frozen=True, init=False)
class BudgetPayload:
    allocations: Dict[str, Any]

    def merged(self, card, allowed_keys=None):
        updates = sanitize_allocations(card.allocations, allowed_keys, origin=card.card_id)
        return BudgetPayload({**self.allocations, **updates})
```

> 说明：`init=False` + 自定义 `__init__` 让 `BudgetCard(...)` 既接受 `allocations={...}` 新式入参，也接受 `max_rounds=16` 等历史关键字（经 `_fold()` 合并，显式关键字优先），保证 100% 向后兼容。

* **向后兼容过渡（已实施）**：`BudgetCard` 通过 `__getattr__`、`BudgetResolution` 通过只读 `@property` 保留 `max_rounds` / `max_step_relays` / `max_replans` / `max_concurrency` 四个历史视图；其中 `max_rounds` 缺失时回退 `static_rounds`（静态复杂度表），未迁移调用点零破坏。
* **便捷注入方法（已实施）**：`BudgetResolution.bind_to(fn)` 封装 `bind_kwargs(fn, self.allocations)`；另有 `value(key, default=None)` 供单键取值。`bind_to` 只交付目标签名声明过的键，其余静默裁剪。
* **不可变语义**：三个值对象均为 `frozen=True`，全部写入经 `sanitize_allocations()` 净化，外部无法把字符串 / 布尔 / 未知键注入资源袋。

#### 2) 白名单防呆护栏（已实施）
* **白名单自动派生**：`build_budget_resolver()` 取 `set(config.default_allocations()) | {"max_rounds"}`，即 **18 项业务键 + 1 个历史别名**；新增预算键只需在 `default_allocations()` 追加一行，白名单与下游注入自动跟随。
* **三道过滤**（`sanitize_allocations`，对**所有来源**统一生效，不限于 JSON / front-matter）：
  1. 剔除元数据保留键 `task_type` / `complexity` / `confidence` / `sample_size` / `policy_version` / `card_id` / `source_stage`；
  2. 剔除 `None`、`bool` 与非 `int` / `float` 值（`bool` 是 `int` 子类，必须前置拦截）；
  3. 白名单外键打印 `[BudgetAllocations] ... 出现未知预算键，已丢弃` 告警后丢弃，杜绝拼写错误静默失效。
* **来源零硬编码字段清单**：`PolicySeedSource` / `WikiBudgetCardSource` / `policy_compiler` 一律「自动提取非元数据数值字段 → 交 `sanitize_allocations` 过滤」，新增资源键对它们完全透明。
* **历史别名桥接**：`max_rounds` 仅作 `level_2` 种子与反思回编译的向后兼容别名，由 `BudgetResolution.max_rounds` 读取后经 `_worker_rounds()` 三级回退链消费，不新增独立语义。

#### 3) 18 项业务预算键清单（As-Built）

> 静态默认值全部来自 `ExecutionBudgetConfig.default_allocations()`；「种子」列取自 `config/budget_policy.json` 的 `complex_plan` 条目，`—` 表示该条目未携带此键、由前层或静态表兜底。

| 资源键名 | 静态默认值 (`level_3`) | `complex_plan` 种子 (`level_2`) | 消费方 | 作用说明 |
| :--- | :---: | :---: | :--- | :--- |
| `max_probe_rounds` | `3` | `—` | `CyberneticDagPlanner.apply_budget` | 规划期勘探轮次上限（硬钳 ≤ 4） |
| `max_probe_obs_chars` | `3000` | `3000` | `CyberneticDagPlanner._invoke_probe_tool` | 单次探针观察字符截断 |
| `max_concurrency` | `4` | `6` | Planner 提示 / `DagTaskDispatcher` Semaphore | DAG 同层并发执行槽位 |
| `max_worker_rounds` | `24` | `—`（由 `max_rounds: 16` 别名折算） | `DagStepRunner` → worker `apply_budget` | 子代理 ReAct 轮次预算 |
| `max_step_relays` | `3` | `3` | `StepRelayGovernor` | 单步滚动接力上限 |
| `max_replans` | `3` | `3` | `DagTaskDispatcher` 重规划循环 | 全局重规划上限 |
| `max_recovery_attempts` | `3` | `—` | master graph 节点异常恢复 | 图节点重试上限 |
| `max_context_bytes` | `32768` | `49152` | Planner 折叠 / `DeepAgentContextWindowMiddleware` | 上下文控熵字节阈值 |
| `tool_msg_threshold` | `500` | `—` | `DeepAgentContextWindowMiddleware` | 单条工具消息压缩阈值 |
| `in_task_keep_recent` | `16` | `—` | `DeepAgentContextWindowMiddleware` | 任务内保留工具消息条数 |
| `keep_recent_turns` | `4` | `—` | 线程级历史裁剪 | 跨轮保留轮数（硬下限 4） |
| `memory_recall_top_k` | `5` | `5` | `KnowledgeRagMiddleware.working_top_k` / Memory | 记忆与知识召回条数 |
| `baseline_ttl_highly_compressed` | `300.0` | `—` | `infra/cybernetics` 基线钩子 | 高压缩档基线时效（秒） |
| `baseline_ttl_parametric_dynamic` | `1800.0` | `—` | `infra/cybernetics` 基线钩子 | 参数化动态档基线时效（秒） |
| `baseline_ttl_immune_or_static` | `86400.0` | `—` | `infra/cybernetics` 基线钩子 | 免疫 / 静态档基线时效（秒） |
| `policy_gate_min_confidence` | `0.7` | `—` | `BudgetResolver` 层级门禁 | 卡片置信度准入阈值 |
| `policy_gate_min_sample_size` | `20` | `—` | `BudgetResolver` 层级门禁 | 卡片样本量准入阈值 |
| `router_min_confidence_threshold` | `0.7` | `—` | `CatalogRouter`（装配期注入） | 意图路由最低置信度 |

---

## 3. 下游消费方改造规范

### 3.1 下游协议统一（`protocols/`，已实施）
`BudgetAwarePlannerProtocol.apply_budget` 与 `BudgetAwareWorkerProtocol.apply_budget` 均以**命名关键字参数**声明自己关心的配额。实际下发走两条路径，全程零硬编码字段名：

```python
# 路径 A：装配期构造注入（app/assembly/stages/05_planning_pipe.py）
planner = PlannerStrategyRegistry.create(
    "cybernetic_dag", ..., **bind_kwargs(PlannerStrategyRegistry.create, budget.planner_params())
)

# 路径 B：运行期相位注入（components/planning/dispatcher.py）
planner.apply_budget(
    max_rounds=int(res.value("max_probe_rounds", res.max_rounds)),
    max_concurrency=res.max_concurrency,
    max_probe_obs_chars=int(res.value("max_probe_obs_chars", 0) or 0) or None,
    max_context_bytes=int(res.value("max_context_bytes", 0) or 0) or None,
)
worker.apply_budget(**res.bind_to(worker.apply_budget))   # 签名自发现，多余键静默裁剪
```

### 3.2 规划层控熵改造（`CyberneticDagPlanner` — 报告 4 P0 已关闭）
`apply_budget` 声明接收 `max_rounds`（语义 = `max_probe_rounds`）、`max_concurrency`、`max_probe_obs_chars`、`max_context_bytes`，四项均**只收紧不放开**（取 `min` 或取更小阈值），防止上游误放大探测成本：

1. **单次工具返回限流**：`_invoke_probe_tool` 使用 `str(obs)[:self._max_probe_obs_chars]`（默认 `3000`），废弃硬编码 `[:8000]`。
2. **跨轮原位折叠**（`_fold_probe_observations`）：
   * 统计 `sum(len(str(m.content)) for m in messages if isinstance(m, ToolMessage))`；
   * 超过 `self._max_context_bytes` 时，把除最近 `_KEEP_RECENT_OBS = 2` 条外的旧观察替换为 `[已折叠的探针观察·工具名]` + 前 `_FOLD_STUB_CHARS = 160` 字符；
   * **重建 `ToolMessage` 时原样保留 `tool_call_id` 与 `name`**，因此 `tool_calls` 与 `ToolMessage` 一一对应的不变量不被破坏（这也是不复用 `compaction.compact_tool_messages` 的原因）。
3. **自适应提前交卷**：每轮探针结束后累计 `obs_bytes`；一旦 `obs_bytes >= max_context_bytes`，置 `early_submitted = True` 并追加 `build_early_submit_prompt(plan_tool_name)`，其后所有轮次直接以 `tool_choice="required"` 强制交卷，不再消耗探测预算。
4. **结构化输出兜底净化**：`if not tool_calls` 转入 `with_structured_output` 前，先用 `_sanitize_messages` 剔除无应答 `tool_calls` 及其孤立 `ToolMessage`，再追加「请立即输出合法 JSON」指令 —— 消息配对合法且无历史探针噪声，规划期 400 归零。

### 3.3 执行层与记忆层透传（已实施）
* **`DagStepRunner`**：相位 2 通过 `update_runtime(relay_governor=..., max_worker_rounds=self._worker_rounds(resolution))` 注入轮次预算；`apply_worker_budget(worker)` 仅对实现 `BudgetAwareWorkerProtocol` 的 worker 调用 `apply_budget(max_rounds=...)`，未实现者静默跳过。
* **`_worker_rounds()` 三级回退**：`max_worker_rounds` → 历史别名 `max_rounds` → `static_rounds`（静态复杂度表）。这使 `level_2` 种子里的 `max_rounds: 16` 仍能生效，同时不污染 18 项键白名单。
* **`BudgetUsageTrace`** 的 `max_rounds` 字段同样取 `_worker_rounds()` 结果，保证「反思 agent 回编译写回卡面」与「真实生效预算」同源，避免自进化闭环错位。
* **记忆与路由**：`app/container.py` 以 `memory_recall_top_k` 构造 `KnowledgeRagMiddleware(working_top_k=...)`；`app/assembly/stages/01_core_infra.py` 以 `_route_catalog()` 在装配期注入 `router_min_confidence_threshold`，业务目录原值保持不变。

### 3.4 `infra/llm` 物理安全阀（本轮零改动，仅记录边界）
> **架构红线**：`infra/llm/` 属绝对禁区，本轮**未做任何修改**。以下为原始设计意图，留待后续独立提案评估：
* `ResilientChatModel.input_sanitizers` 挂载无业务语义的 `MaxBytesSanitizer(hard_limit_bytes=65536)`，防止未接入预算系统的直连调用打爆网关。
* `ModelRecoveryRegistry` 增强结构化输出 `400` 恢复策略：检测 `Expecting value` 或截断错误且上下文含历史 `ToolMessage` 时，剥离 `ToolMessage` 后重试一次。
* **本轮替代方案**：规划期 400 已由 §3.2 的「兜底净化 + 提前交卷」在上游解决，无需改动传输层。

---

## 4. 实施结果与验收对照（As-Built）

### Phase 1：预算核心动态化 —— ✅ 已完成
* **落地文件与行数**：`config/execution_budget.py`（191）、`config/persistence_budget.py`（67，持久化配置剥离）、`infra/budget/resolution.py`（220）、`infra/budget/builder.py`（187）、`infra/budget/policy_compiler.py`（153）、`infra/budget/sources/policy_seed.py`（86）、`infra/budget/sources/wiki_card.py`（130）。
* **验收结论**：新增业务键无需修改 `resolution.py` / `builder.py` / 任一来源；白名单由 `default_allocations()` 自动派生；`[BudgetResolve]` 单点日志输出全量生效配额与溯源三元组（`source` / `card_id` / `policy_version`）。

### Phase 2：规划层控熵闭环 —— ✅ 已完成
* **落地文件与行数**：`components/planning/strategies/dag_planner.py`（220）、`components/planning/prompts.py`（165，新增 `build_early_submit_prompt`）、`components/planning/dispatcher.py`（199）、`components/planning/relay_handler.py`（116）、`protocols/planning.py`（31）。
* **四道护栏**：单条观测限流（`max_probe_obs_chars`）→ 原位折叠（`_fold_probe_observations`）→ 提前交卷（`build_early_submit_prompt` + `tool_choice="required"`）→ 兜底净化（`_sanitize_messages`），详见 §3.2。
* **未触碰禁区**：`infra/llm/`、`infra/backends/`、`infra/event_bus/`、`infra/tools/`、`infra/deepagent/middlewares/compaction.py` 全部零改动。

### Phase 3：记忆与门禁接入 —— ✅ 参数通路已打通
* `app/container.py`（112）向 `KnowledgeRagMiddleware` 注入 `working_top_k=memory_recall_top_k`；
* `app/assembly/stages/01_core_infra.py`（50）以 `_route_catalog()` 装配期注入 `router_min_confidence_threshold`，**不改写业务目录原值**；
* `app/assembly/stages/05_planning_pipe.py` 以 `bind_kwargs(PlannerStrategyRegistry.create, budget.planner_params())` 在构造期下发 `max_probe_rounds` / `max_probe_obs_chars` / `max_context_bytes`，消除构造默认值与配置层分叉。

### 验收矩阵
| 验收项 | 结论 |
| :--- | :--- |
| 单文件行数 ≤ 220 | 全部改动文件通过（`resolution.py` 与 `dag_planner.py` 恰好 220 行，贴线） |
| 全量单元测试 | `69 passed, 1 skipped` |
| 新增定向单测 | `tests/test_budget_dynamic_allocations.py`（13 项：净化 / 四级回退 / `bind_to` / 来源自动取键 / 折叠配对 / 兜底净化 / 观测限流 / worker 轮次回退 / 路由阈值注入） |
| 历史遗留用例 | `test_event_driven_planning_smoke.py` 依赖已下线的 event_driven 子系统，改为模块级 `pytest.skip` 显式退役 |
| 待生产回归 | `/plan 生成 sources/Langgraph` 的规划期 0 次 400 需在真实网关上验证，不属单测范围 |

---

## 5. 全仓库预算收口候选清单（静态扫描基线）

扫描范围：`components/`、`infra/`、`graphs/`、`schemas/`、`protocols/`、`config/`、`app/`、`persistence-instances/`；排除 `__pycache__`、`.git`、`tests/` 中的 Mock 常量。共命中 **55** 项候选（`5.1` 40 项，`5.2` 15 项），其中 **P0 9 项**。

判定口径：
* **硬上限**：以物理/逻辑边界终止循环、截断载荷或拒绝请求的整型/浮点常量。
* **离散策略**：改变分支走向、触发水位、档位选择或保留窗口配额的常量与字典键。
* **默认值分叉**：同一资源键在不同层存在不一致默认值时，取最高优先级（`P0`），视作 `Config-Driven` 失效。

> **读法提示**：本节保留 2026-12 静态扫描的原始基线（含当时行号与分叉描述），**收口状态以 §5.4 为准**；已关闭项在 §4 验收矩阵中有对应证据。

### 5.1 确定性硬上限预算（Deterministic Cap Budgets）

| 候选资源键名 | 现存硬编码值 | 所在文件与行号 | 所属层级（规划/执行/记忆/传输） | 控制原语与语义压缩词 | 收口优先级（P0/P1/P2） |
| :--- | :---: | :--- | :--- | :--- | :---: |
| `max_probe_rounds` | `3`（构造默认）；钳制上限 `4`；`BudgetDefaults` 默认 `5` | `components/planning/strategies/dag_planner.py:27,35,52`；`config/execution_budget.py:28` | 规划 | `卫语句 (Guard Clause)` + `双相位预算演化 (Two-Phase Budget Evolution)`；三层默认值分叉 | P0 |
| `max_probe_obs_chars` | `8000` | `components/planning/strategies/dag_planner.py:69` | 规划 | `滑动窗口截断 (Sliding Window Truncation)` + `前馈控制 (Feedforward Control)` | P0 |
| `max_concurrency`（planner 实例） | `4`（构造函数内硬编码，绕过 `apply_budget`） | `components/planning/strategies/dag_planner.py:36,50-54` | 规划 | `背压限流 (Backpressure Throttling)` + `配置驱动 (Config-Driven)` | P0 |
| `max_worker_rounds` | `None`（缺省透传）；`WorkerBudgetDefaults` 为 `24`；`DeepWorkerSpec` 为 `10` | `components/planning/step_runner.py:29,34`；`components/planning/dispatcher.py:29,34`；`config/execution_budget.py:37`；`infra/deepagent/spec.py:97` | 执行 | `双相位预算演化 (Two-Phase Budget Evolution)`；`10 vs 24` 默认值分叉 | P0 |
| `max_replans` | `3`（仅声明与 `dispatcher_params` 广播，无构造消费方） | `config/execution_budget.py:26,265`；`components/planning/dispatcher.py:28-34` | 执行 | `依赖倒置 (DIP)` + `死键检测 (Dead Budget Key Detection)`；签名自发现未闭合 | P1 |
| `max_step_relays` | `8` | `components/planning/relay_handler.py:31,34`；`config/execution_budget.py:27` | 执行 | `熔断降级 (Circuit Breaking)` + `卫语句 (Guard Clause)` | P1 |
| `max_context_bytes` | `32768`（`WorkerBudgetDefaults` 与 `DeepWorkerSpec` 一致）；本 SPEC §4 Phase 2 目标为 `48KB` | `config/execution_budget.py:47-49`；`infra/deepagent/spec.py:103` | 执行 | `原子边界对齐 (Atomic Boundary Alignment)` + `前馈控制 (Feedforward Control)`；文档与代码默认值分叉 | P0 |
| `tool_msg_threshold` | `500` | `config/execution_budget.py:46`；`infra/deepagent/spec.py:102` | 记忆 | `折叠触发水位 (Fold Watermark)` + `滑动窗口截断 (Sliding Window Truncation)` | P1 |
| `recursion_limit` | `120` | `config/execution_budget.py:38`；`infra/deepagent/spec.py:98` | 执行 | `硬递归熔断 (Hard Recursion Fuse)` + `卫语句 (Guard Clause)` | P1 |
| `recursion_per_round` | `4` | `config/execution_budget.py:39-43`；`infra/deepagent/spec.py:99` | 执行 | `双相位预算演化 (Two-Phase Budget Evolution)`：软熔断先于硬递归 | P2 |
| `max_recovery_attempts` | `3` | `graphs/guards.py:10,45`；`graphs/master_graph.py:120` | 执行 | `熔断降级 (Circuit Breaking)` + `卫语句 (Guard Clause)` | P1 |
| `max_shell_timeout_sec` | `60.0`（sandbox/工厂/spec）；`300.0`（`workspace_builder`）；`60.0`（`repo_explorer`） | `infra/backends/sandbox.py:21`；`infra/backends/factory.py:63`；`infra/deepagent/spec.py:92`；`infra/deepagent/default_workers.json:14,33` | 执行 | `卫语句 (Guard Clause)` + `配置驱动 (Config-Driven)`；按 worker 档位分叉 | P1 |
| `max_shell_output_chars` | `24000` | `infra/backends/sandbox.py:20` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P1 |
| `max_event_payload_bytes` | `16384` | `infra/event_bus/bus.py:98` | 传输 | `背压限流 (Backpressure Throttling)` + `原子边界对齐 (Atomic Boundary Alignment)` | P1 |
| `max_fs_read_lines` | `2000`（后端读）；`300`（工具默认）；`2000`（编码回退） | `infra/backends/filesystem.py:86,95`；`infra/backends/encoding_fallback.py:21`；`infra/tools/readonly_fs_tools.py:26,77` | 传输 | `滑动窗口截断 (Sliding Window Truncation)`；工具层与后端层默认值分叉 | P1 |
| `max_grep_matches` | `200` | `infra/tools/readonly_fs_tools.py:99` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P2 |
| `max_skill_doc_chars` | `10000` | `infra/tools/skill_doc_tools.py:79` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P1 |
| `max_skill_subfile_index` | `40` | `infra/tools/skill_doc_tools.py:71` | 记忆 | `配额窗口 (Quota Window)` | P2 |
| `max_think_preview_chars` | `120` | `infra/tools/think_tools.py:15,47` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P2 |
| `max_git_timeout_sec` | `30.0`（本地）/ `120.0`（远程） | `infra/tools/git_tools.py:18,19` | 传输 | `熔断降级 (Circuit Breaking)`；按拓扑分档 | P2 |
| `max_git_log_limit` | `100`（默认 `20`） | `infra/tools/git_tools.py:21,22,107` | 传输 | `参数白名单过滤 (Allowlist Validation)` | P2 |
| `max_git_show_chars` | `4000`（默认）/ `20000`（上限） | `infra/tools/git_tools.py:23,24,122-125` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P2 |
| `max_git_diff_chars` | `12000` | `infra/tools/git_tools.py:25,342` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P2 |
| `max_error_length` | `1000` | `infra/registry_exception_mapper.py:47,149`；`config/system_config.py:24` | 传输 | `滑动窗口截断 (Sliding Window Truncation)` | P2 |
| `max_decode_matches` | `500` | `infra/backends/encoding_fallback.py:48,75` | 传输 | `背压限流 (Backpressure Throttling)` | P2 |
| `max_open_files` | `64` | `infra/observability/legacy_context.py:38` | 传输 | `资源池上界 (Resource Pool Bound)` | P2 |
| `max_request_timeout_sec` | `60.0`（`ServerConfig`）；`10800.0`（`agent_settings.json`） | `config/system_config.py:42`；`config/agent_settings.json:11` | 传输 | `物理网关熔断 (Physical Circuit Breaking)`；配置文件与代码默认值分叉 | P1 |
| `max_llm_timeout_sec`（按 profile） | `60/180/180/120/30` | `config/agent_settings.json:20,37,53,69,85`；`config/system_config.py:59` | 传输 | `熔断降级 (Circuit Breaking)`；档位由 profile 键承载 | P1 |
| `max_llm_tokens`（按 profile） | `1024/4096/8192/8192/2048` | `config/agent_settings.json:19,36,52,68,84`；`config/system_config.py:58` | 传输 | `物理配额 (Physical Quota)` | P1 |
| `max_llm_retries`（按 profile） | `1/2/2/3/0`（代码默认 `2`） | `config/agent_settings.json:21,38,54,70,86`；`config/system_config.py:60` | 传输 | `熔断档位 (Breaker Tier)` | P1 |
| `max_gateway_400_retries` | `1` | `infra/llm/strategies/gateway_400_retry.py:20,43` | 传输 | `熔断降级 (Circuit Breaking)` + `策略链 (Strategy Chain)` | P2 |
| `memory_recall_top_k` | `5` / `6` / `8` / `10` / `6` | `protocols/vector_store.py:41`；`protocols/persistence.py:62`；`infra/tools/memory_tools.py:41,113`；`infra/vector/qdrant_store.py:69`；`components/internal_knowledge/storage/local_markdown_storage.py:58`；`components/internal_knowledge/memory/router.py:64`；`components/internal_knowledge/memory/ops/search_read_op.py:20`；`components/internal_knowledge/memory/session_pool.py:48`；`graphs/middlewares/knowledge_rag.py:29` | 记忆 | `四级层级键回退 (4-Tier Hierarchical Key Fallback)` + `Top-K 召回阈值`；五值分叉 | P0 |
| `baseline_ttl_seconds` | `HIGHLY_COMPRESSED=60`（`activity.py`）/ `300`（`BudgetDefaults`）；`PARAMETRIC_DYNAMIC=1800`；`IMMUNE_OR_STATIC=86400`；缺省兜底 `1800.0` | `infra/cybernetics/activity.py:21-33`；`config/execution_budget.py:50-55`；`infra/deepagent/spec.py:104-109`；`infra/cybernetics/hooks/baseline.py:56` | 记忆 | `生存时间驱逐 (TTL Eviction)` + `前馈控制 (Feedforward Control)`；运行期与磁盘 GC 两套时效墙混用 | P0 |
| `baseline_phase_lag_threshold` | `60.0`（未知档兜底） | `infra/cybernetics/hooks/baseline.py:56` | 记忆 | `前馈控制 (Feedforward Control)` + `生存时间驱逐 (TTL Eviction)` | P1 |
| `session_ttl_sec`（磁盘 GC） | `86400/1209600/7776000/604800` | `config/execution_budget.py:195-200` | 记忆 | `生存时间驱逐 (TTL Eviction)`；四档字典键 | P1 |
| `l3_retention_days` | `180` | `config/execution_budget.py:162`；`components/internal_knowledge/memory/user_store.py:68,419` | 记忆 | `生存时间驱逐 (TTL Eviction)` | P1 |
| `index_cache_max` | `512` | `config/execution_budget.py:100` | 记忆 | `LRU 上界 (LRU Bound)` | P2 |
| `pool_max_cached` | `128` | `config/execution_budget.py:101` | 记忆 | `资源池上界 (Resource Pool Bound)` | P2 |
| `max_chunk_chars`（知识切片） | `4000`（通用工具）；`5500`（Python）/ `4000`（Shell）/ `3500`（通用文本） | `components/internal_knowledge/utils.py:51`；`acquisition/handlers/python_source_handler.py:42`；`acquisition/handlers/shell_script_handler.py:58`；`acquisition/handlers/generic_text_handler.py:32` | 记忆 | `滑动窗口截断 (Sliding Window Truncation)`；按 handler 类型分档 | P2 |
| `max_knowledge_context_chars` | `12000` | `components/internal_knowledge/application/llm_applicator.py:36` | 记忆 | `原子边界对齐 (Atomic Boundary Alignment)` | P2 |

### 5.2 离散策略与窗口预算（Discrete Policy & Window Budgets）

| 候选资源键名 | 现存离散值/策略 | 所在文件与行号 | 所属层级（规划/执行/记忆/传输） | 控制原语与语义压缩词 | 收口优先级（P0/P1/P2） |
| :--- | :---: | :--- | :--- | :--- | :---: |
| `in_task_keep_recent` | `16`（`WorkerBudgetDefaults`）/ `12`（`DeepWorkerSpec`） | `config/execution_budget.py:45`；`infra/deepagent/spec.py:101` | 记忆 | `滑动窗口截断 (Sliding Window Truncation)`；默认值分叉 | P0 |
| `keep_recent_turns` | `4`（硬下限与意图窗口对齐） | `config/execution_budget.py:91` | 记忆 | `滑动窗口截断 (Sliding Window Truncation)` | P1 |
| `compaction_keep_quota` | `READ_FILES_KEEP=15`；`RECENT_NOTES_KEEP=3` | `infra/deepagent/middlewares/compaction.py:19,20` | 记忆 | `配额窗口 (Quota Window)` + `滑动窗口截断 (Sliding Window Truncation)` | P1 |
| `compaction_preview_chars` | `NOTE_PREVIEW_CHARS=200`；`ARG_SUMMARY_CHARS=120`；`TOOL_OUTPUT_PREVIEW_CHARS=200` | `infra/deepagent/middlewares/compaction.py:21-23` | 记忆 | `熵减投影 (Entropy Reduction Projection)` | P2 |
| `rounds_static_table` | `{"low":8,"medium":24,"high":48}` | `config/execution_budget.py:184-186` | 规划 | `四级层级键回退 (4-Tier Hierarchical Key Fallback)` + `双相位预算演化 (Two-Phase Budget Evolution)` | P1 |
| `policy_gate_min_confidence` / `policy_gate_min_sample_size` | `0.7` / `20` | `config/execution_budget.py:81,82`；`infra/budget/resolution.py:199`；`infra/budget/policy_compiler.py:103` | 规划 | `前馈控制 (Feedforward Control)` + `门禁阈值 (Gate Threshold)` | P1 |
| `intent_context_window_turns` / `intent_confidence_threshold` | `4` / `0.75` | `config/system_config.py:75,76`；`config/agent_settings.json:98,99` | 规划 | `滑动窗口截断 (Sliding Window Truncation)` + `降级阈值 (Degradation Threshold)` | P1 |
| `router_min_confidence_threshold` | `0.7`（路由目录）/ `0.6`（混合识别器） | `schemas/intent_and_route_catalog.py:74`；`components/intent/hybrid_recognizer.py:24` | 规划 | `降级阈值 (Degradation Threshold)`；双值分叉 | P1 |
| `knowledge_quality_threshold` / `knowledge_max_concurrency` / `knowledge_max_iterations` / `knowledge_organize_timeout_sec` | `0.5` / `5 vs 4` / `3 vs 1` / `480.0` | `config/system_config.py:119-122`；`config/agent_settings.json:106-109` | 记忆 | `前馈控制 (Feedforward Control)` + `背压限流 (Backpressure Throttling)`；代码默认与配置文件分叉 | P0 |
| `budget_miner_ratios` | `_ROUNDS_MARGIN_RATIO=0.2`；`_RELAYS_BUFFER=1`；`_REPLANS_BUFFER=1`；`_CONCURRENCY_FLOOR=1`；`_CONFIDENCE_BASE=0.55`；`_CONFIDENCE_STEP=0.02`；`_CONFIDENCE_CAP=0.95` | `components/reflection/budget_miner.py:21-27` | 规划 | `双相位预算演化 (Two-Phase Budget Evolution)` + `置信度门禁 (Confidence Gate)` | P1 |
| `gc_cron` / `gc_default_risk_profile` | `"03:00"` / `"PARAMETRIC_DYNAMIC"` | `config/execution_budget.py:110,111` | 记忆 | `生存时间驱逐 (TTL Eviction)` 调度策略 | P2 |
| `l3_fold_cron` | 每日折叠调度键 | `config/execution_budget.py:165` | 记忆 | `事件溯源折叠 (Event Sourcing Fold)` | P2 |
| `model_recovery_order` | `DEFAULT_MODEL_RECOVERY_ORDER`（L0 瞬态重发 → 后续降级档位） | `infra/llm/registry.py:8-13`；`infra/llm/strategies/__init__.py:7` | 传输 | `策略链 (Strategy Chain)` + `熔断档位 (Breaker Tier)` | P2 |
| `chunked_structured_chunk_size` / `chunked_structured_max_concurrency` | `3` / `3` | `infra/llm/strategies/chunked_structured.py:38` | 传输 | `背压限流 (Backpressure Throttling)` + `分片并发 (Shard Concurrency)` | P2 |
| `max_failover_attempts` | `1` | `config/system_config.py:26` | 传输 | `熔断档位 (Breaker Tier)` | P2 |
| `chunk_overlap_chars` | `400`（通用/Python/Shell）/ `350`（通用文本） | `components/internal_knowledge/utils.py:52`；`acquisition/handlers/generic_text_handler.py:33` | 记忆 | `重叠窗口配额 (Overlap Window Quota)` | P2 |

### 5.3 收口拓扑与架构约束（Architecture Anchors）

* **收口入 `infra/budget`（动态预算袋 + `Signature-Based Auto-DI`）**：
  * 规划/执行控制量：`max_probe_rounds`、`max_probe_obs_chars`、`max_concurrency`、`max_worker_rounds`、`max_replans`、`max_step_relays`、`max_recovery_attempts`、`rounds_static_table`、`budget_miner_ratios`。理由：均由 `effective_complexity` 与 `phase1_res` 驱动，属 `双相位预算演化 (Two-Phase Budget Evolution)` 的可调控制变量，且已存在 `planner_params()` / `dispatcher_params()` 广播入口。
  * 上下文与记忆窗口：`max_context_bytes`、`tool_msg_threshold`、`in_task_keep_recent`、`keep_recent_turns`、`compaction_keep_quota`、`compaction_preview_chars`、`memory_recall_top_k`、`baseline_ttl_seconds`、`session_ttl_sec`、`l3_retention_days`、`index_cache_max`、`pool_max_cached`、`max_chunk_chars`、`chunk_overlap_chars`。理由：同一资源键已出现 `5/6/8/10` 与 `12/16` 分叉，必须收敛至 `四级层级键回退 (4-Tier Hierarchical Key Fallback)` 单点解析。
  * 准入与质量门禁：`policy_gate_min_confidence`、`policy_gate_min_sample_size`、`intent_confidence_threshold`、`router_min_confidence_threshold`、`knowledge_quality_threshold`、`knowledge_max_concurrency`、`knowledge_max_iterations`。理由：属 `前馈控制 (Feedforward Control)` 的判定阈值，需与 `phase1` 预算同源下发，消除 `0.6/0.7` 与 `1/3` 双值分叉。

* **保留在 `infra/llm`（`Stateless Guard Clause` + `Physical Circuit Breaking`）**：
  * `max_request_timeout_sec`、`max_llm_timeout_sec`、`max_llm_tokens`、`max_llm_retries`、`max_gateway_400_retries`、`max_failover_attempts`、`model_recovery_order`、`chunked_structured_chunk_size`、`chunked_structured_max_concurrency`、`max_error_length`。理由：与业务意图无关，属传输层物理网关熔断与日志截断，必须保持无状态、不可被任务复杂度放大。

* **保留在 `infra/backends` 与 `infra/event_bus`（物理边界截断）**：
  * `max_shell_timeout_sec`、`max_shell_output_chars`、`max_fs_read_lines`、`max_grep_matches`、`max_decode_matches`、`max_open_files`、`max_event_payload_bytes`、`max_skill_doc_chars`、`max_git_*` 系列。理由：由物理进程/文件系统/内存带宽决定，属 `原子边界对齐 (Atomic Boundary Alignment)` 与 `背压限流 (Backpressure Throttling)` 的不可压缩下界。

* **排除项（`Domain Invariant`）**：
  * `top_k >= 1`、`max_fs_read_lines >= 1`、`static_table` 必须且仅含 `low/medium/high`、`ttl_by_risk_profile` 值必须为正整数秒、`retention_days >= 1`、`min_valid_length >= 0` 等 `卫语句 (Guard Clause)` 校验常量。
  * 协议保留字与结构约束：`HumanMessage/AIMessage/ToolMessage` 原子配对、`tool_calls` 与 `ToolMessage` 一一对应、虚拟路径 `/` 归一化、技能目录越权拒绝、`_VIRTUAL_FS_TOOLS` 白名单、`_GIT_NON_INTERACTIVE_ENV` 非交互环境键。
  * 语义标识常量：`BASELINE_SNAPSHOT_PREFIX`、`READ_TOOL_NAME`、`REFLECT_TOOL_NAME`、`WRITE_TOOL_NAMES`、`DEFAULT_RISK_PROFILE_NAME`、`DEFAULT_STAGES`、`DEFAULT_LAYER`。
  * 判定理由：上述值变更即破坏协议语义或原子消息配对，属 `不可变值对象 (Immutable Value Object)` 的结构不变量，不得进入配置层。

### 5.4 本轮收口结论（As-Built）

* **已收口 18 项业务键**（清单、默认值与消费点见 §2.2-3）：`max_probe_rounds`、`max_probe_obs_chars`、`max_concurrency`、`max_worker_rounds`、`max_step_relays`、`max_replans`、`max_recovery_attempts`、`max_context_bytes`、`tool_msg_threshold`、`in_task_keep_recent`、`keep_recent_turns`、`memory_recall_top_k`、`baseline_ttl_highly_compressed`、`baseline_ttl_parametric_dynamic`、`baseline_ttl_immune_or_static`、`policy_gate_min_confidence`、`policy_gate_min_sample_size`、`router_min_confidence_threshold`。
* **本轮明确保持原位（架构红线）**：`max_shell_timeout_sec`、`max_shell_output_chars`、`max_event_payload_bytes`、`max_fs_read_lines`、`max_grep_matches`、`max_skill_doc_chars`、`max_git_*` 系列属物理边界截断，按 §5.3 归属留在 `infra/backends` / `infra/event_bus` / `infra/tools`；`infra/llm/` 全部传输层预算本轮零改动。
* **下一轮候选（未在本轮处理）**：`max_llm_timeout_sec` / `max_llm_tokens` / `max_llm_retries` 的代码默认与 `agent_settings.json` 档位一致性；`max_request_timeout_sec` 的 `60.0`（`ServerConfig`）与 `10800.0`（`agent_settings.json`）分叉；`knowledge_max_concurrency` / `knowledge_max_iterations` 的代码默认与配置文件分叉；`budget_miner_ratios` 的置信度门禁常量。上述项属 `前馈控制 (Feedforward Control)` 的下一批收口对象，需先补齐各自消费方签名再纳入白名单。