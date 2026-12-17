---
title: 图编排内核 约束与规格
type: constraints
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/master_graph.py
  - graphs/state.py
  - graphs/guards.py
  - graphs/intent_graph.py
  - graphs/routing_graph.py
  - graphs/execution_graph.py
  - graphs/recovery_graph.py
  - graphs/utils/stage_compiler.py
confidence: high
status: active
---

# Langgraph 图编排内核 设计约束与规格

> 最不可违反的底线：**主控图拓扑永久封版为 4 节点（intent/routing/execution/recovery）+ 4 条条件边，新能力一律加在节点工厂、中间件或执行器上，绝不新增节点**。
> 约束覆盖：拓扑装配、失败自愈、流式/非流式选型、状态字段口径、注入式依赖的绑定规则。

## 设计原则与约束缘由

- **拓扑封版**：横切关注点如果拆成独立节点，会破坏"单一状态快照 + 单一判断序列"的可观测与可恢复性；因此选择**洋葱中间件化**而不是加节点（来源：仓级架构演进记录；**置信度:中**，为设计意图推断）。
- **只依赖 Protocol**：图内核是运行时最里层，一旦 import 具体实现就会形成反向依赖环；由组合根在编译期注入（`置信度:高`，依据 `graphs/**` 无 `components/**` 直接 import）。
- **失败必须经统一翻译**：底层只抛不管，节点统一翻译为 `failure_context`，主图才能路由到急诊（`置信度:高`，依据 `map_exception` 在三个节点工厂中被统一调用）。
- **自愈必须可收敛**：任何重放回环都要有计数上限，否则非法输入会把图拖入无限自愈循环（依据 `wrap_recovery_node(max_attempts=...)`）。

## 约束分类索引

| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 5 |
| 功能特性约束 | [[#2. 功能特性约束]] | 7 |
| 业务规则约束 | [[#3. 业务规则约束]] | 6 |
| 规格约束 | [[#4. 规格约束]] | 4 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |
| 安全约束 | [[#6. 安全约束]] | 1 |
| 版本限定约束 | [[#7. 版本限定约束]] | 2 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | **不支持新增主图节点** | 拓扑固定为 intent/routing/execution/recovery 四节点；新能力只能落在中间件、节点工厂或执行器 | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/submodules/图编排内核/overview]] |
| 场景支持 | 流式/非流式**编译期二选一** | `enable_streaming=True` 用 `create_streaming_execution_node`，否则 `create_execution_node`；同一张图不能同时两种模式 | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/api-surface]] |
| 场景支持 | 中间件挂载点**只有两处** | 入口挂 intent 节点（`entry_middlewares`）、执行前挂 execution 节点（`execution_middlewares`）；**routing 与 recovery 节点不挂中间件** | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/submodules/图中间件管线/overview]] |
| 可配置参数 | `max_recovery_attempts` | 编译期传入；不传则用 `DEFAULT_MAX_RECOVERY_ATTEMPTS`；运行期由 `budget.defaults.max_recovery_attempts` 提供 | code:graphs/guards.py:DEFAULT_MAX_RECOVERY_ATTEMPTS | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| 可配置参数 | `stage_restore_map` | `create_recovery_node(..., stage_restore_map=None)` 可覆盖默认还原映射 | code:graphs/recovery_graph.py:create_recovery_node() | [[repos/Langgraph/submodules/图编排内核/state-transition]] |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 依赖倒置：内核只吃 Protocol | 五个必填依赖全部为 Protocol 实现，编译期注入 | 反向依赖环、单测无法 Mock | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/api-depend]] |
| 初始化恢复 | checkpointer 必须**编译期注入**，延迟绑定靠代理 | 支持传入 `DeferredCheckpointSaver`，由 `bind_checkpointer` 在应用 lifespan 内绑真实 saver，**不重编译图** | 若把 checkpointer 放到运行期再改，图已编译无法替换 → 断点恢复失效 | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/submodules/运行时治理与持久化/overview]] |
| 特性开关 | `enable_streaming` 编译期开关 | 开 → 执行节点产出 custom 流事件（`token`/`step`）；关 → 只有 updates | 开关与调用方式不匹配（流式图走 `invoke`）拿不到事件 | code:graphs/execution_graph.py:create_streaming_execution_node() | [[repos/Langgraph/api-surface]] |
| 回退策略 | 自愈失败必有兜底话术 | `outcome.fallback_message` 为空时用「请稍后再试」；类型不匹配时用「系统内部状态还原异常」 | 无兜底 → `final_response` 为空 + `is_terminal=True`，用户收到空回复 | code:graphs/recovery_graph.py:create_recovery_node() | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 场景级联 | 节点失败 → 条件边 → 自愈 | 任一节点写 `failure_context` 后，控制权必须被条件边转给 `recovery_node`，不得直接 END | 失败被吞、用户收到空回复 | code:graphs/master_graph.py:_route_after_intent | [[repos/Langgraph/submodules/图编排内核/feature-coupling]] |
| 回调检查 | 异常翻译器 `map_exception` 是唯一翻译口 | 三处节点工厂统一调用，签名含 `failed_stage` / `target_schema_name` / `retry_count` | 自定义异常直接冒泡出图 → 会话中断无兜底 | code:graphs/execution_graph.py:_handle_execution_error() | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 兼容性 | 节点名常量是稳定标识 | `INTENT_NODE="intent_recognition"` / `ROUTING_NODE="routing"` / `EXECUTION_NODE="execution"` / `RECOVERY_NODE="recovery_node"` | 改名会打断 `failed_stage` 前缀归一化与 `_last_failed_node` 重放 | code:graphs/master_graph.py:INTENT_NODE | [[repos/Langgraph/submodules/图编排内核/api-both]] |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 空输入**不识别意图** | `intent_recognition_node` 对空输入直接返回 `intent_result=None, failure_context=None` | 空输入被送进识别器 → 误判意图 | code:graphs/intent_graph.py:create_intent_node() | [[repos/Langgraph/submodules/图编排内核/overview]] |
| 业务逻辑 | 成功必须**显式清失败标记** | 节点成功时置 `failure_context=None`；执行节点同时清 `recovery_outcome=None` | 上轮失败残留 → 条件边重复进自愈，死循环 | code:graphs/execution_graph.py:_pack_execution_updates() | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 业务逻辑 | routing 出口多一条判据 | `route_decision is None` 也判为需自愈 | 缺该判据 → 拿 None 决策调 `resolver.get(None)` | code:graphs/master_graph.py:_route_after_routing | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 迁移规则 | 自愈后按前缀归一化重放，**不重跑已成功的阶段** | 见 [[repos/Langgraph/submodules/图编排内核/state-transition#重放目标裁决矩阵（_route_after_recovery）]] | 重跑已成功阶段 → 预算浪费与重复副作用 | code:graphs/master_graph.py:_route_after_recovery | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 可靠性 | 自愈必须**有次数上限** | `wrap_recovery_node(..., max_attempts=...)` + `_recovery_attempts` 计数 | 无上限 → 非法输入导致图内无限回环（硬递归先崩） | code:graphs/recovery_graph.py:wrap_recovery_node() | [[repos/Langgraph/submodules/图编排内核/constrains]] |
| 取舍缺陷 | **文档漂移（已在仓内确认）** | SPEC 引用的 `components/agents/knowledge_agent.py` 在仓内不存在（实有 `general_chat_agent.py` / `generic_workers.py` / `registry.py`） | 照抄 SPEC 建页会写出不存在的事实 | code:components/agents/registry.py | [[repos/Langgraph/constraints]] |
| 取舍缺陷 | `graphs/utils/stage_compiler.py` 职责边界模糊 | 已从 `graphs/` 根下沉到 `utils/`，实际被主图编译引用的方式本轮未逐行取证 | 误判其为主链组件 → 流程图多画一层 | code:graphs/utils/stage_compiler.py | [[repos/Langgraph/architecture]] |

### 迁移规则矩阵

| 迁移方向 | 条件 | 动作 | 约束 | 来源 | 关联 |
|---|---|---|---|---|---|
| 自愈成功 → ROUTING | `recovered_data is not None` 且失败在 `intent_recognition` | 回填 `intent_result` 后直进 routing | 不允许重跑 intent | code:graphs/master_graph.py:_route_after_recovery | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 自愈成功 → EXECUTION | `recovered_data is not None` 且失败在 `routing` | 回填 `route_decision` 后直进 execution | 不允许重跑 routing | code:graphs/master_graph.py:_route_after_recovery | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 自愈成功 → 原故障节点 | 失败在 `agent_execution:*` / `middleware:*` 或未提供还原数据 | 按前缀归一化重放 | `middleware:*` 未匹配者兜底到 INTENT | code:graphs/master_graph.py:_route_after_recovery | [[repos/Langgraph/submodules/图编排内核/feature-coupling]] |
| 自愈 → END | 未恢复、类型不匹配或超过 `max_attempts` | 置 `is_terminal=True` + 兜底话术 | 终态不可迁出 | code:graphs/recovery_graph.py:create_recovery_node() | [[repos/Langgraph/submodules/图编排内核/state-transition]] |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | 主图节点数 | 5（4 业务节点 + 1 自愈节点，`START`/`END` 不计） | 编译期固定 | 新增节点视为破坏封版契约 | code:graphs/master_graph.py:build_master_agent_graph() | — | [[repos/Langgraph/submodules/图编排内核/overview]] |
| 容量 | 条件边数量 | 4（`_route_after_intent/_routing/_execution/_recovery`） | 编译期固定 | — | code:graphs/master_graph.py | — | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 性能 | 自愈重试上限 | 源码常量 `DEFAULT_MAX_RECOVERY_ATTEMPTS`（`graphs/guards.py`），运行期由 `budget.defaults.max_recovery_attempts` 覆盖 | 编译期传参可配 | 达到上限 → `wrap_recovery_node` 直接收口为终态 | code:graphs/guards.py:DEFAULT_MAX_RECOVERY_ATTEMPTS | 源码常量值本轮未取证，以运行期注入值为准 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| 性能 | 并发度 | 1（LangGraph superstep 串行，每步命中单条分支） | 编译期固定 | — | code:graphs/master_graph.py | — | [[repos/Langgraph/submodules/图编排内核/state-transition]] |

## 5. 硬件约束

（无硬件相关约束：本子模块为纯 Python 图编排逻辑，不涉及板型、寄存器或硬件开关。保留标题以满足模板结构。）

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 本子模块**不自带安全门禁** | 高危操作的人工审批由 `route_approval` 中间件 + `HumanApprovalGateProtocol` 承担，本子模块只负责挂载该中间件并尊重 `is_terminal` 短路 | code:graphs/master_graph.py:build_master_agent_graph() | 若挂载顺序或挂载点错误，高危节点将绕过审批直接执行（详见 [[repos/Langgraph/submodules/图中间件管线/constrains]]） | [[repos/Langgraph/submodules/图中间件管线/overview]] |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 拓扑封版 | 当前版本主控图永久 4+1，不再增删节点 | 新增能力一律走中间件/执行器扩展（来源：仓级架构演进记录） | code:graphs/master_graph.py | [[repos/Langgraph/architecture]] |
| 中间件挂载点 | 目前只有入口（intent）与执行前（execution）两个挂载点 | routing / recovery 挂载点未开放 | code:graphs/master_graph.py:build_master_agent_graph() | [[repos/Langgraph/submodules/图中间件管线/overview]] |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改 `MasterAgentState` 字段名 | 四个条件边判据、四节点工厂、全部中间件的 state key 读写 | 业务逻辑 | [[repos/Langgraph/data-models]] |
| 修改 `build_master_agent_graph()` 形参 | `app/assembly/stages/05_planning_pipe.py` 的 `base_graph_deps` 键名、`app/container.py` 两处调用 | 设计原则 | [[repos/Langgraph/submodules/装配与接入网关/overview]] |
| 新增中间件 | 其失败阶段是否遵守 `middleware:*` 前缀约定（否则重放落到 INTENT 兜底） | 迁移规则 | [[repos/Langgraph/submodules/图编排内核/feature-coupling]] |
| 修改 `_route_after_recovery` 归一化规则 | 所有写 `failure_context.failed_stage` 的位置（节点、执行、中间件） | 迁移规则 | [[repos/Langgraph/submodules/图编排内核/state-transition]] |
| 新增流式 item 类型 | `create_streaming_execution_node` 分发分支 + `api/server.py` SSE 事件泵 | 特性开关 | [[repos/Langgraph/api-surface]] |
| 调整 `max_recovery_attempts` | `budget.defaults` 取值与 `guards.py` 默认常量的一致性 | 性能 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| 修改节点名常量 | `failed_stage` 前缀、`_last_failed_node` 比对、测试断言 | 兼容性 | [[repos/Langgraph/submodules/图编排内核/api-both]] |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `max_recovery_attempts` | 改 `config/budget_policy.json` 或 `execution_budget` 默认值 | 自愈回环长度、单轮耗时与 LLM 调用次数 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| `enable_streaming` | 装配期编译参数 | 执行节点选型、下游 SSE 事件泵的可用性 | [[repos/Langgraph/api-surface]] |
| `route_catalog.json` 的 `target_node` | 改路由目录 | 启动校验（05 阶段 `raise ValueError`）、执行器必须已注册 | [[repos/Langgraph/submodules/领域能力组件/overview]] |

## 约束影响的页面

- 业务场景约束 → [[repos/Langgraph/submodules/图编排内核/overview]]、[[repos/Langgraph/candidate-flow]]
- 功能特性约束 → [[repos/Langgraph/submodules/图编排内核/api-both]]、[[repos/Langgraph/api-surface]]
- 业务规则约束 → [[repos/Langgraph/submodules/图编排内核/state-transition]]、[[repos/Langgraph/data-models]]
- 规格约束 → [[repos/Langgraph/data-models]]、[[repos/Langgraph/resource-analysis]]
- 安全约束 → [[repos/Langgraph/submodules/图中间件管线/constrains]]
- 版本限定约束 → [[repos/Langgraph/architecture]]、[[repos/Langgraph/constraints]]
