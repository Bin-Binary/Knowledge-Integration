---
title: 图编排内核 数据模型
type: data-model
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/state.py:MasterAgentState
  - graphs/execution_graph.py:_unpack_execution_inputs()
  - graphs/execution_graph.py:_pack_execution_updates()
  - graphs/master_graph.py:build_master_agent_graph
  - graphs/recovery_graph.py:DEFAULT_STAGE_RESTORE_MAP
confidence: high
status: active
---

# Langgraph / 图编排内核 数据模型

> 图编排内核的核心管理对象只有一个：**一轮会话的图状态**（`MasterAgentState`）；其余对象都是它在运行期派生出的视图（`RouteContext`）或编译产物（`CompiledStateGraph`）。

## 管理对象

### 管理对象说明

管理对象按「业务功能模块」视角划分：图编排内核只负责「一轮会话的编排与裁决」，因此以**主控图状态**为唯一聚合根，`RouteContext` 是它向领域协议暴露的**只读投影**，`CompiledStateGraph` 是它的**编译期容器**。此划分基于源码证据与子模块职责边界推断（**置信度:中**：管理对象边界本质是架构意图，未经设计方确认）。

### 管理对象

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| `MasterAgentState`（主控图状态） | 一轮会话的全量状态，TypedDict；节点与中间件均以「增量 dict」写入 | `session_id`、`trace_id`、`user_profile`（含 L3 `l3_facts`）、`messages`（`add_messages` 归并）、`intent_result`、`route_decision`、`final_response`、`rag_context`、`window_metrics`、`failure_context`、`recovery_outcome`、`is_terminal`、`_recovery_attempts`、`_last_failed_node` | 由 `_prepare_turn` 构造初值；节点工厂写入增量；条件边只读判据；`context_guard` 可短路置 `is_terminal` |
| `RouteContext`（路由/执行上下文投影） | 领域协议看到的会话视图，由状态解包得到，**不暴露 `MasterAgentState` 类型** | `session_id`、`current_input`、`safe_history`、`rag_context`、`window_metrics`、`session_state`、`user_profile` | 由 `_unpack_execution_inputs()` / `create_intent_node` 构造，作为 `recognize()` / `dispatch()` / `run()` 的实参 |
| `AgentResponse`（执行结果） | 执行器返回的多态结果，被 `_pack_execution_updates` 翻译为 state 增量 | `final_answer`、`status`（`AgentStatus.FAILED` 等）、`updated_state` | 翻译为 `messages + [AIMessage(final_answer)]`、`final_response`、`failure_context=None`、`recovery_outcome=None`；`updated_state` 非空则写 `session_state` |
| `CompiledStateGraph`（编译产物） | `build_master_agent_graph()` 的输出，仓内同时存两份（`graph` / `streaming_graph`） | 节点、条件边、`checkpointer`、`max_recovery_attempts`、`enable_streaming` | `invoke` / `ainvoke` / `astream(stream_mode=["custom","updates"])`、`aget_state` |
| `DEFAULT_STAGE_RESTORE_MAP`（还原映射表） | 自愈成功后的类型匹配表，把失败阶段映射到 `(state_key, schema)` | key=`intent_recognition` / `routing`；value=`("intent_result", IntentResult)` / `("route_decision", RouteDecision)` | 由 `create_recovery_node` 读取做类型匹配；可经 `stage_restore_map` 覆盖 |

### 管理对象关系图

```mermaid
classDiagram
    class MasterAgentState {
      +session_id
      +trace_id
      +user_profile
      +messages
      +intent_result
      +route_decision
      +final_response
      +rag_context
      +window_metrics
      +failure_context
      +recovery_outcome
      +is_terminal
      +_recovery_attempts
      +_last_failed_node
    }
    class RouteContext {
      +session_id
      +current_input
      +safe_history
      +rag_context
      +window_metrics
      +session_state
      +user_profile
    }
    class AgentResponse {
      +final_answer
      +status
      +updated_state
    }
    class CompiledStateGraph {
      +enable_streaming
      +max_recovery_attempts
    }
    class DEFAULT_STAGE_RESTORE_MAP
    MasterAgentState --> RouteContext : _unpack_execution_inputs 投影
    AgentResponse --> MasterAgentState : _pack_execution_updates 翻译
    CompiledStateGraph --> MasterAgentState : 运行期读写
    DEFAULT_STAGE_RESTORE_MAP --> MasterAgentState : 自愈成功时回填 state_key
```

## 关联页面

- 字段级全量定义归仓级 [[repos/Langgraph/data-models]]；状态 flag 组合与迁移裁决见 [[repos/Langgraph/submodules/图编排内核/state-transition]]。
- 状态的读写边界与耦合风险见 [[repos/Langgraph/submodules/图编排内核/feature-coupling]]；规格上限见 [[repos/Langgraph/submodules/图编排内核/constrains]]。
- `RouteContext` / `AgentResponse` 的权威定义在契约层：[[repos/Langgraph/submodules/契约与协议层/overview]]。
