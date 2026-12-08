---
title: infra 横切治理中间件 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/middlewares/registry.py
  - infra/deepagent/middlewares/bridge.py
  - infra/deepagent/middlewares/telemetry.py
  - infra/deepagent/middlewares/context_window.py
  - infra/deepagent/middlewares/tool_sanitizer.py
  - infra/deepagent/middlewares/__init__.py
confidence: high
status: active
---

# infra 设计约束与规格
最不可违反的底线：任何中间件都不得吞掉 `GraphInterrupt`/`Interrupt`，且链路只由 `build_pipeline` 按声明式 order 构建；覆盖范围为 DeepAgent 单 Worker 的模型调用与工具调用横切治理。

## 设计原则与约束缘由
- 声明式装配：环节以名字注册、以名字排序，运行期不出现 if/else 拼接链（缘由：便于按 spec 裁减，低置信度）。
- 只修饰不改语义：中间件只做清洗、折叠、归一、埋点，不替代业务判断。
- 并发安全：轮次统计不依赖中间件实例状态，改为从 messages 推导，以支撑多路 Subagent 并发。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 3 |
| 功能特性约束 | [[#2. 功能特性约束]] | 5 |
| 业务规则约束 | [[#3. 业务规则约束]] | 6 |
| 规格约束 | [[#4. 规格约束]] | 4 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |
| 安全约束 | [[#6. 安全约束]] | 1 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅治理 async 链路 | 所有回调均为 `a*` 形式，无同步实现 | code:infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware | — |
| 可配置参数 | `in_task_keep_recent` 默认 12 | 值来自 `DeepWorkerSpec`，经 builder 传入 `keep_recent` | code:infra/deepagent/middlewares/__init__.py:_build_context_window() | [[repos/infra/submodules/横切治理中间件/api-both]] |
| 接口规格 | `build_pipeline` 的 order 可覆盖 | 但默认必须为 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` | code:infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline() | — |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 未注册环节必须显式失败 | `_BUILDERS.get(name)` 为空抛 `KeyError` 并带已注册清单 | 静默缺环节、治理失效 | code:infra/deepagent/middlewares/registry.py:build_pipeline() | — |
| 特性开关 | builder 返回 `None` 即跳过 | `context_window` 受 `enable_in_task_compaction`、`tool_sanitizer` 受 `effective_ws` 控制 | 链变短，需下游容忍 | code:infra/deepagent/middlewares/__init__.py:_build_context_window() | — |
| 回调检查 | 中断异常放行 | 按类名字符串判定 `GraphInterrupt`/`Interrupt` 并原样 `raise` | 人工中断被误转为业务错误 | code:infra/deepagent/middlewares/bridge.py:awrap_tool_call() | [[repos/infra/flows/异常映射与失败上下文/主干流程]] |
| 场景级联 | 轮次熔断强制交卷 | `current_round >= max_rounds` 时注入 HARD STOP 并 `tools=[]`，清空残留 `tool_calls` | 无限探索、超预算 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | — |
| 回退策略 | 伪终止拉回一轮 | 命中 `length`/结尾冒号/早退标记/工具历史下短文本，追加 nudge 重跑 | 任务未完成却提前汇总 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | — |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 只清洗最后一条 HumanMessage | 且仅当 `content` 为 str；清洗结果不变则不返回状态 | 无谓状态写回 | code:infra/deepagent/middlewares/bridge.py:abefore_agent() | — |
| 并发 | 轮次由消息推导 | `sum(AIMessage)+1`，禁用实例计数 | 并发 Subagent 互相污染计数 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | — |
| 可靠性 | 折叠保留配对 | 折叠时原样带出 `tool_call_id` 与 `name` | 消息校验失败 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | — |
| 可靠性 | UnicodeError 降级为工具消息 | `awrap_tool_call` 捕获后返回 `[TOOL_ERROR]` 提示而非抛出 | 编码异常直接失败整轮 | code:infra/deepagent/middlewares/bridge.py:awrap_tool_call() | — |
| 资源内存 | 长文本有截断上限 | 入参摘要 160/单值 90，结果预览 120，折叠预览取前 200 字符 | 日志与上下文膨胀 | code:infra/deepagent/middlewares/telemetry.py:_format_tool_args_preview() | [[repos/infra/submodules/横切治理中间件/api-both]] |
| 取舍缺陷 | 无 mapper 则只抛原异常 | `exception_mapper is None` 时不做归一 | 上层拿不到 `FailureContext` | code:infra/deepagent/middlewares/bridge.py:_raise_mapped_if_configured() | — |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `keep_recent` | 12 | 运行时可配 | 不足则整段返回不折叠 | code:infra/deepagent/middlewares/context_window.py | 一致 | — |
| 容量 | `tool_msg_threshold` | 500 字符 | 运行时可配 | 未超阈值不折叠 | code:infra/deepagent/middlewares/context_window.py | 一致 | — |
| 性能 | 折叠触发下限 | 消息数 > keep_recent+2 | 编译期固定 | 不触发 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | 一致 | — |
| 容量 | `max_rounds` | None（不限） | 运行时可配 | 达上限硬熔断 | code:infra/deepagent/middlewares/registry.py:MiddlewareBuildContext | 一致 | — |

## 5. 硬件约束
（无硬件相关约束，保留标题。）

## 6. 安全约束
| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 路径越界不归一 | `normalize_to_virtual_path` 对无法 `relative_to` 工作区的绝对路径返回原值 | code:infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path() | 越界访问不被静默改写为合法路径 | [[repos/infra/submodules/受控执行后端/overview]] |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` | 包裹次序、异常捕获层级、埋点计时范围 | 设计原则/回调检查 | [[repos/infra/submodules/横切治理中间件/feature-coupling]] |
| 修改异常放行名单 | `guard` 与 `telemetry` 两处字符串判定 | 回调检查 | [[repos/infra/flows/异常映射与失败上下文/主干流程]] |
| 修改 `MiddlewareBuildContext` | 四个 builder 与上游构造点（frozen） | 设计原则 | [[repos/infra/submodules/横切治理中间件/data-models]] |
| 修改折叠/熔断逻辑 | `tool_call_id` 配对、`tools=[]` 与残留 `tool_calls` 清理 | 可靠性/场景级联 | — |
| 修改工具 schema 参数名 | telemetry 优先键、sanitizer 路径键 | 资源内存 | — |

## 取值变更影响
| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `keep_recent` 调小 | spec 变更 | 早期工具输出更早被折叠，模型可见证据减少 | [[repos/infra/submodules/横切治理中间件/api-both]] |
| `max_rounds` 调小 | spec 变更 | 更早硬熔断，汇总质量下降 | — |
| `tool_msg_threshold` 调大 | 构造参数 | 更长工具输出保留，上下文增长 | — |

## 约束影响的页面
- [[repos/infra/submodules/横切治理中间件/overview]]
- [[repos/infra/submodules/横切治理中间件/api-both]]
- [[repos/infra/submodules/横切治理中间件/data-models]]
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]
