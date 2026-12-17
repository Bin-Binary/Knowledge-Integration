---
title: 图中间件管线 约束与风险
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/middlewares/__init__.py:compose_middlewares()
  - graphs/middlewares/base.py:GraphMiddlewareProtocol
  - graphs/middlewares/context_guard.py:ContextGuardMiddleware
  - graphs/middlewares/knowledge_rag.py:KnowledgeRagMiddleware
  - graphs/middlewares/route_approval.py:RouteApprovalMiddleware
  - graphs/middlewares/memory_commit.py:MemoryCommitMiddleware
  - app/container.py:_build_graph_middlewares()
confidence: high
status: active
---

# 约束与风险：图中间件管线

> 本子模块的约束几乎全部围绕「**洋葱顺序语义**」与「**异常边界不得吞掉挂起语义**」两条。顺序写反不会报错，只会让守卫失效。

## 硬约束（源码明文 / 明确实现）

| 编号 | 约束 | 依据 | 违反后果 | 置信度 |
|---|---|---|---|---|
| **M1** | `compose_middlewares` 的异常边界**必须显式放行 `GraphInterrupt`**（原样抛出） | `graphs/middlewares/__init__.py` | 人工审批挂起被当成普通异常吞掉 → 审批流彻底失效且不报错 | high |
| **M2** | 中间件必须实现 `GraphMiddlewareProtocol`（`middleware_id` 只读属性 + `async __call__(state, next_fn) -> Dict[str, Any]`） | `graphs/middlewares/base.py` | 无法插入洋葱链 | high |
| **M3** | **列表顺序即从外到内**：`execution_middlewares = [MemoryCommitMiddleware, RouteApprovalMiddleware, KnowledgeRagMiddleware]`；`entry_middlewares = [ContextGuardMiddleware]` | `app/container.py:_build_graph_middlewares()` | 顺序颠倒 → `memory_commit` 变成最内层而在执行**前**提交记忆；`route_approval` 与 `knowledge_rag` 相对顺序错会让审批前的召回语义变化 | high |
| **M4** | `memory_commit` 必须**先 `await next_fn(state)` 再提交** | `memory_commit.py` | 提交空记忆（执行结果还没产生） | high |
| **M5** | `memory_commit` 的三个**跳过提交**条件：`failure_context` 非空 / `is_terminal` 且无 `final_response` / `final_response` 为空 | `memory_commit.py` | 失败或空答复被写进长期记忆 → 记忆污染 | high |
| **M6** | `context_guard` 合并后 `is_terminal` 为真必须**短路**（不再调 `next_fn`） | `context_guard.py` | 上下文已超限仍然执行，预算与窗口双爆 | high |
| **M7** | 中间件返回的是**增量 dict**，按 `{**上游, **下游}` 合并，**同名字段后者覆盖前者** | `base.py` / `compose_middlewares` | 中间件返回全量 state 会覆盖下游更新；重名字段会被静默覆盖 | high |
| **M8** | `knowledge_rag` 是**只读召回**，`max_iterations=1` | `knowledge_rag.py` | 在该路径做写操作会破坏只读语义（写归知识泵与记忆工具链） | high |
| **M9** | `route_approval` 挂起语义依赖 `langgraph` 的 `interrupt()` **与 checkpointer**，**不是线程级阻塞** | `route_approval.py` + [[repos/Langgraph/submodules/运行时治理与持久化/overview]] | 用 `memory` 检查点后端 → 挂起点进程重启即丢 | high |
| **M10** | 审批恢复后**必须**用 `gate.verify_approval(merged_state)` 复核；未通过置 `is_terminal=True` 并写终止话术 | `route_approval.py` | 跳过复核等于审批门禁被绕过 | high |
| **M11** | 四个中间件必须是**无状态对象**（依赖构造期注入、每轮只读），以便被 `graph` / `streaming_graph` 两张图共享 | `api-both` 线程/重入约束 | 跨请求状态污染，流式与非流式行为不一致 | high |
| **M12** | 中间件只挂在**两个挂载点**：入口（包 `intent_recognition` 节点）与执行前（包 `execution` 节点）；`routing` / `recovery` 节点**不挂**中间件 | `compose_middlewares` 的两处调用 | 给 recovery 挂 `memory_commit` 会在故障轮提交记忆 | high |
| **M13** | `middleware_id` 同时作为失败阶段串的后缀：`failed_stage="middleware:<id>"` | `api-both` 名词解释 | 改名会破坏主图 `_route_after_recovery` 的前缀归一化匹配 | medium |

## 风险登记

| 编号 | 风险 | 触发条件 | 影响 | 缓解 | 置信度 |
|---|---|---|---|---|---|
| **N1** | **参数不匹配高危缺陷线索**：`app/container.py::_build_graph_middlewares` 只定义了 4 个形参，但两处调用都传入 `memory_recall_top_k=...` | 按当前源码调用 | 抛 `TypeError`，装配直接失败 | 归 [[repos/Langgraph/submodules/装配与接入网关/constrains]]；本会话**未复核**，需一次 `grep memory_recall_top_k /sources/Langgraph/app` 定性 | medium |
| **N2** | 洋葱顺序静默失效 | 调整 `execution_middlewares` 顺序 | 无报错，行为改变 | 在 `_build_graph_middlewares` 加注释与常量顺序断言 | high |
| **N3** | `is_terminal` 短路过头 | `context_guard` 的 `prepare_context` 误置 `is_terminal` | 执行节点从不运行，回复为空 | 配合 M5 第三条件（空 `final_response` 不提交）至少不污染记忆 | medium |
| **N4** | 召回与 L3 偏好拼接顺序 | `knowledge_rag` 同时拼 `rag_text` + 会话工作记忆（`working_top_k=6`）+ L3 段落 | 段落顺序变化会改变 LLM 的关注优先级 | 段落顺序在 deep-dive 阶段固化记录 | medium |
| **N5** | 审批事件对外可见性缺口 | 前端未消费 SSE `approval_required` | 用户看不到待审批，流程永久挂起 | 见 [[repos/Langgraph/human-interfaces]] | medium |
| **N6** | 中间件被误当「业务逻辑落点」 | 把业务判断写进中间件 | 横切面污染，改一处影响全部节点 | 职责边界已在 overview 明确（业务归领域能力组件） | high |

## 待复核清单

1. `app/container.py::_build_graph_middlewares` 形参签名与两处调用实参（N1 定性）。
2. `compose_middlewares` 异常边界的实际实现（放行 `GraphInterrupt` 的具体写法与日志级别）。
3. `knowledge_rag` 的 L3 段落模板与 `working_top_k=6` 的截断策略。
4. `ContextGuardMiddleware.prepare_context` 的返回增量字段集合。

相关页面：[[repos/Langgraph/constraints]] · [[repos/Langgraph/submodules/图中间件管线/state-transition]] · [[repos/Langgraph/submodules/图中间件管线/data-models]]
