---
title: 图编排内核 对外接口
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/master_graph.py:build_master_agent_graph()
  - graphs/state.py:MasterAgentState
  - graphs/state.py:extract_domain_context_from_state()
  - graphs/intent_graph.py:create_intent_node()
  - graphs/routing_graph.py:create_routing_node()
  - graphs/execution_graph.py:create_execution_node()
  - graphs/execution_graph.py:create_streaming_execution_node()
  - graphs/recovery_graph.py:create_recovery_node()
  - graphs/recovery_graph.py:wrap_recovery_node()
confidence: high
status: active
---

# 接口：图编排内核

> 图编排内核对外只暴露「一次编译 + 一批节点工厂 + 一个状态契约」：调用方（装配层）提供依赖与中间件，得到一张编译好的 4+1 状态图；运行期对外可见的只有状态字段与节点名常量。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `build_master_agent_graph()` | 同步工厂函数：`build_master_agent_graph(intent_recognizer, router, agent_resolver, recovery_manager, map_exception, entry_middlewares=(), execution_middlewares=(), checkpointer=None, max_recovery_attempts=DEFAULT_MAX_RECOVERY_ATTEMPTS, enable_streaming=False) -> CompiledStateGraph` | 编译封版 4+1 主控状态图；按 `enable_streaming` 选执行节点；挂载入口/执行中间件 | 5 个必填依赖（全部为 Protocol 实现）+ 中间件序列 + 可选 checkpointer + 熔断上限；**编译期一次性消费，运行期不再变** | `CompiledStateGraph`（调用方持有 `graph` / `streaming_graph`） | [[repos/Langgraph/api-depend]] |
| `MasterAgentState` | TypedDict 状态契约（键含 `session_id`/`trace_id`/`user_profile`/`messages`/`intent_result`/`route_decision`/`final_response`/`rag_context`/`window_metrics`/`failure_context`/`recovery_outcome`/`is_terminal`/`_recovery_attempts`/`_last_failed_node`） | 全图唯一状态载体；节点与中间件均以「增量 dict」形式写入 | 由调用方构造 initial_state（见 [[repos/Langgraph/submodules/装配与接入网关/overview]]） | 被条件边判据读取 | [[repos/Langgraph/data-models]] |
| `extract_domain_context_from_state()` | `state -> (current_input, safe_history)` | 从状态中抽取本轮输入与安全历史，屏蔽消息结构细节 | `MasterAgentState` | 二元组 `(str, list)` | — |
| `create_intent_node()` | `create_intent_node(recognizer, map_exception=...) -> async intent_recognition_node(state)` | 意图识别节点工厂；空输入直接返回 `intent_result=None`；成功时显式清 `failure_context`/`recovery_outcome` | `IntentRecognizerProtocol` 实现 + 异常翻译器 | async 节点函数 | [[repos/Langgraph/api-depend]] |
| `create_routing_node()` | `create_routing_node(router, map_exception=...) -> async routing_node(state)` | 路由决策节点工厂；失败阶段标识 `failed_stage="routing"` | `RouterProtocol` 实现 + 异常翻译器 | async 节点函数 | [[repos/Langgraph/api-depend]] |
| `create_execution_node()` | `create_execution_node(resolver, map_exception) -> async agent_execution_node(state)` | 非流式执行节点：`resolver.get(decision.target_node)` 取执行器，`await agent.run(context, decision)`；`AgentStatus.FAILED` → raise | `AgentResolverProtocol`（即 `AgentRegistry`） | async 节点函数；返回 `messages + [AIMessage]`、`final_response`、`failure_context=None`、`recovery_outcome=None` | [[repos/Langgraph/api-depend]] |
| `create_streaming_execution_node()` | `create_streaming_execution_node(resolver, map_exception) -> async agent_streaming_execution_node(state)` | 流式执行节点：`get_stream_writer()` + `async for item in agent.stream(...)`，按 `AgentToken`→`{"type":"token"}`、`AgentStep`→`{"type":"step"}`、`AgentResponse`→`final_response` 分发 | 同上 | async 节点函数；**产出 streaming custom 事件**，无 `final_response` 或 FAILED 则 raise | [[repos/Langgraph/api-surface]] |
| `create_recovery_node()` | `create_recovery_node(recovery_manager, stage_restore_map=None) -> async recovery_node(state)` | 自愈节点：维护 `_recovery_attempts` 与 `_last_failed_node`；按 `DEFAULT_STAGE_RESTORE_MAP` 做类型匹配回填；未恢复 → `is_terminal=True` + 保底话术 | `RecoveryManagerProtocol` 实现 + 可选阶段还原映射 | async 节点函数；返回回填后的 `intent_result`/`route_decision` 与 `recovery_outcome` | [[repos/Langgraph/api-depend]] |
| `wrap_recovery_node()` | `wrap_recovery_node(node, *, max_attempts) -> async node` | 熔断包装：超过 `max_attempts` 直接收口为终态 | 自愈节点函数 + 熔断上限 | async 节点函数 | — |
| 节点名常量 | `INTENT_NODE="intent_recognition"`、`ROUTING_NODE="routing"`、`EXECUTION_NODE=TargetDomain.EXECUTION.value`（`"execution"`）、`RECOVERY_NODE="recovery_node"` | 拓扑节点的稳定标识；被 `_route_after_recovery` 前缀归一化与 `failed_stage=f"agent_execution:{target_node}"` 共同引用 | — | 常量字符串 | — |
| `graphs` 包公开面 | `graphs/__init__.py` 导出 `MasterAgentState`、`extract_domain_context_from_state`、`build_master_agent_graph` | 收敛子模块的唯一对外符号集 | — | — | [[repos/Langgraph/architecture]] |

> 线程/重入约束：本子模块**不引入并发**，LangGraph 按 superstep 串行执行节点；`_recovery_attempts` 等计数器随 state 传递，不做进程内共享。细节归 [[repos/Langgraph/submodules/图编排内核/constrains]]。

## 调用方

**本仓调用方:**

- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`app/container.py:assemble_master_graph()` 与 `assemble_dual_graphs()` 以 `**services["base_graph_deps"]` 调用 `build_master_agent_graph()`，同一套依赖编译两次（`enable_streaming=False/True`）得到 `graph` 与 `streaming_graph`。
- [[repos/Langgraph/submodules/图中间件管线/overview]]：所有中间件以 `MasterAgentState` 作为第一个入参、以 `next_fn(merged_state)` 内联调用下游节点，因此直接耦合本子模块的状态契约。
- [[repos/Langgraph/candidate-flow]]（候选流 2 非流式单轮、候选流 3 SSE 流式）：运行期由 `AgentApplication.invoke_turn/ainvoke_turn/astream_turn` 驱动，编译产物在此被消费；深挖页落盘后回填具体 flows 链接。

**跨仓调用方:** 无（本子模块为仓内内核，不对外暴露 HTTP/RPC 面；对外入口见 [[repos/Langgraph/api-surface]]）。
