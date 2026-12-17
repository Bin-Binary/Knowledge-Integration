---
title: Langgraph 数据模型
type: data-model
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/graphs/state.py:MasterAgentState
  - repos/Langgraph/graphs/state.py:extract_domain_context_from_state()
  - repos/Langgraph/schemas/base.py:ImmutableSchema
  - repos/Langgraph/schemas/base.py:LLMOutputSchema
  - repos/Langgraph/schemas/base.py:BoundaryRequestSchema
  - repos/Langgraph/schemas/base.py:StreamEvent
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/schemas/api.py:ChatTurnResponse
  - repos/Langgraph/schemas/decision.py:IntentResult
  - repos/Langgraph/schemas/decision.py:RouteDecision
  - repos/Langgraph/schemas/decision.py:FallbackPlan
  - repos/Langgraph/schemas/recovery.py:FailureContext
  - repos/Langgraph/schemas/recovery.py:RecoveryOutcome
  - repos/Langgraph/config/persistence_budget.py:CheckpointConfig
  - repos/Langgraph/config/persistence_budget.py:GcConfig
  - repos/Langgraph/config/persistence_budget.py:L3MemoryConfig
  - repos/Langgraph/schemas/plan.py
  - repos/Langgraph/schemas/execution.py
confidence: medium
status: active
---

# Langgraph 数据模型

> 本仓核心管理对象一览，深流程「数据结构.md」的完整定义归这里。
> 字段级硬约束（取值范围 / 冻结风格 / 超限处理）见 [[repos/Langgraph/constraints]]，对外暴露的请求响应契约见 [[repos/Langgraph/api-surface]]，被外部依赖消费的方式见 [[repos/Langgraph/api-depend]]。

## 管理对象

### 管理对象说明

管理对象即子模块对象，业务功能模块对象，先根据业务功能划分出模块，然后基于该模块的关键结构体、关键类抽象出一个整体的管理对象。

本页按**进程边界 + 业务职责**划分出 9 个管理对象（见下表）。该划分方式属于视角选择而非唯一答案：若按「业务域」切入可能合并为「会话状态域 / 契约域 / 持久化配置域」三个，若按「类继承体系」切入则 `ImmutableSchema` 基类族与外层业务对象会分层列出。本页采用**面向流程编排者的粒度**（谁被谁读写、谁是跨边界对象），存在划分粒度上的合理差异 —— 标注为 (低置信度)。

> 取证状态提示：`MasterAgentState`（15 字段）与配置三件套的字段已逐一取证；`schemas/plan.py`、`schemas/execution.py` 内符号仅取证到**符号名与文件位置**，字段未逐一取证 → 该两行的「可见属性」列标注为低置信度。

### 管理对象

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| 会话图状态 `MasterAgentState` | 4+1 主控状态图的唯一共享状态对象，`TypedDict(total=False)`，共 **15 个字段**；节点只需返回本节点改动的增量字段 | `messages`（`Annotated[List[AnyMessage], add_messages]` Reducer，消息历史唯一真相源）；会话期上下文槽位 `rag_context`、`user_profile`（含折叠后的 `l3_facts`）；私有熔断字段 `_recovery_attempts`、`_last_failed_node`；其余字段名未逐一取证 (低置信度) | 由各图节点读写增量字段；`extract_domain_context_from_state()` 把消息按类型映射为领域上下文（`HumanMessage→user`、`AIMessage→assistant`、`ToolMessage→tool`，其他类型静默跳过）；消息删除通过 LangGraph `RemoveMessage` 表达 |
| 对话边界对象 `ChatTurnRequest` / `ChatTurnResponse` | HTTP 对外的请求/响应边界对象，一进一出即成一次完整对话回合 | 请求（`BoundaryRequestSchema`，frozen + extra=ignore）：`session_id`(1..128)、`user_message`(1..10000)、`user_profile`、`metadata`、`tenant_id`("default"，≤64)、`user_id`(None，≤128)；响应（`ImmutableSchema`，frozen + extra=forbid）：`trace_id`、`session_id`、`latency_ms`、`intent?`、`route_decision?`、`reply?` | 请求进入 `/v1/agent/chat` 或 `/v1/agent/chat/stream` 时做字段校验（越界 422）；响应由终态投影构造，带 `trace_id` 便于观测层串联 |
| 契约基类族 `ImmutableSchema` / `LLMOutputSchema` / `BoundaryRequestSchema` | 全仓契约的三分冻结风格，决定「内部严格 / 容忍 LLM / 兼容上游」的边界语义 | 均为 `frozen`；`extra` 三态分别为 `forbid`（内部对象）、`ignore`（LLM 输出）、`ignore`（上游边界请求）；附带 `SelfIntrospectable.to_markdown()` 自省与 `DocumentedEnum.to_prompt_guide()` 提示词导引 | 继承即获得不可变 + 自省 + 提示词渲染能力；`to_markdown()` 用于把结构定义落盘到提示词/知识页，`to_prompt_guide()` 用于把枚举取值注入 LLM 提示 |
| 决策对象族 `IntentResult` / `RouteDecision` / `FallbackPlan` | 意图识别 → 路由 → 兜底的三段式决策数据，串联意图目录与路由目录 | `IntentResult`：`intent`、`confidence`、`slots`（另有 `primary_query` 派生属性）；`RouteDecision`：`target_node`、`params`、`fallback_plan`（另有 `should_skip_knowledge` 派生属性）；`FallbackPlan`：`retry_budget`(0..3) | `IntentResult` 由意图服务产出并被路由层消费；`RouteDecision` 决定下一节点与是否跳过知识召回；`FallbackPlan.retry_budget` 在恢复层被扣减计数 |
| 恢复对象族 `FailureContext` / `RecoveryOutcome` | 异常恢复链路的输入与输出对象：前者描述「失败现场」，后者描述「恢复结果」 | `FailureContext`：`trace_id`、`failed_stage`、`category`、`raw_output`、`target_schema_name`、`retry_count`；`RecoveryOutcome`：`is_recovered`、`recovered_data`、`fallback_message`、`action_taken` | 由恢复节点读取 `FailureContext` 生成 `RecoveryOutcome`；`is_recovered=False` 时以 `fallback_message` 结束本轮，`action_taken` 供观测层审计 |
| 流式事件族 `StreamEvent` / `AgentToken` | SSE 流式输出的协议对象，对应 `/v1/agent/chat/stream` 的帧序列 | `StreamEvent`：`event: Literal["status","step","token","approval_required","done","error"]`、`data: Dict`；`AgentToken`：`content`（增量文本块） | `StreamEvent.to_sse_frame()` 输出标准 SSE 帧；`AgentToken.content` 以 `token` 事件逐块推送 |
| 持久化配置族 `CheckpointConfig` / `GcConfig` | 线程级检查点与历史回收的运行期配置（均 frozen） | `CheckpointConfig`：`backend: Literal["memory","sqlite"]`（默认 `sqlite`）、`sqlite_path`(默认 `./data/checkpoints/agent_threads.sqlite`)；`GcConfig`：`on_startup`、`cron`(默认 `03:00`)、`default_risk_profile`(默认 `PARAMETRIC_DYNAMIC`)、`archive_path`(默认 `./data/gc_archive/sessions.jsonl`) | `CheckpointConfig.resolved_sqlite_path()` 解析落盘绝对路径、`opener_params()` 产出检查点 opener 参数；`GcConfig` 决定启动期清理与每日回收归档时机 |
| 用户级记忆配置 `L3MemoryConfig` | 跨会话长期记忆（L3 用户事实）的存放与折叠配置（frozen） | `enabled`、`root`(默认 `./data/user_memory`)、`salt`(默认 `isomorphic-l3`)、`retention_days`(默认 180，取值 1..3650)、`fold_cron`(默认 `03:00`)、`fold_on_startup` | `resolved_root()` 解析根目录；按复合身份键 `(tenant_id, user_id)` 归并、同 `fact_key` 以最新为准；超期按月归档且不参与折叠 |
| 执行计划与步骤族 `ExecutionPlan` / `PlanStep` / `AgentResponse` / `AgentStatus` / `AgentStep` | 规划器产出的步骤 DAG 与执行态对象（对应 candidate-flow 与 flows 六件套的输入） | **字段未逐一取证 (低置信度)**；已知 `ExecutionPlan` 承载 step 列表与依赖关系，`AgentStep` 表示单步执行记录，`AgentStatus` 为枚举态 | 由规划器生成、调度器按 DAG 依赖派发；`max_concurrency` 约束同轮可并行步数，单步超轮次后进入滚动接力（`relay_handler`） |

### 管理对象关系图

```mermaid
classDiagram
    class MasterAgentState
    class ChatTurnRequest
    class ChatTurnResponse
    class IntentResult
    class RouteDecision
    class FallbackPlan
    class FailureContext
    class RecoveryOutcome
    class StreamEvent
    class AgentToken
    class ExecutionPlan
    class CheckpointConfig
    class GcConfig
    class L3MemoryConfig

    ChatTurnRequest --> MasterAgentState : 初始化会话态
    MasterAgentState --> ChatTurnResponse : 终态投影
    MasterAgentState --> StreamEvent : 增量推送
    AgentToken --> StreamEvent : content 作为 token 事件
    MasterAgentState --> IntentResult : 持有
    MasterAgentState --> RouteDecision : 持有
    RouteDecision --> FallbackPlan : fallback_plan
    MasterAgentState --> FailureContext : 失败现场
    FailureContext --> RecoveryOutcome : 恢复产出
    MasterAgentState --> ExecutionPlan : 规划结果
    ExecutionPlan --> MasterAgentState : 步骤增量回写
    CheckpointConfig --> MasterAgentState : 按 session_id/thread_id 持久化
    GcConfig --> CheckpointConfig : 归档其历史会话
    L3MemoryConfig --> MasterAgentState : user_profile.l3_facts 折叠注入
    RecoveryOutcome --> ChatTurnResponse : fallback_message 兜底回复
```

> 图中边均以源码中的持有/读写关系为依据；`ExecutionPlan -> MasterAgentState` 的「步骤增量回写」与 `RecoveryOutcome -> ChatTurnResponse` 的兜底投影为按职责推断 (低置信度)。
> 契约基类族（`ImmutableSchema` / `LLMOutputSchema` / `BoundaryRequestSchema`）是所有上述对象的公共父类，为保持图可读未逐条连线。

### 管理对象间的分层记忆归属

| 层级 | 载体对象 | 存放位置 | 关联 |
|---|---|---|---|
| 线程级 | `CheckpointConfig` 驱动的 LangGraph 检查点 | `./data/checkpoints/agent_threads.sqlite`（`session_id` 即 `thread_id`） | [[repos/Langgraph/glossary]] |
| 会话级 | `MasterAgentState` 的上下文槽位（`rag_context` 等） | 会话内工作记忆体 | [[repos/Langgraph/glossary]] |
| 用户级 L3 | `L3MemoryConfig` 驱动的用户事实（`fact_key`） | `./data/user_memory/{tenant}/{user_key}` | [[repos/Langgraph/constraints]] |
