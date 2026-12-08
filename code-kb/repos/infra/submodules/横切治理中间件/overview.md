---
title: 横切治理中间件
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/middlewares/__init__.py
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware
  - infra/deepagent/middlewares/telemetry.py:DeepAgentTelemetryMiddleware
  - infra/deepagent/middlewares/context_window.py:DeepAgentContextWindowMiddleware
  - infra/deepagent/middlewares/tool_sanitizer.py:DeepAgentToolSanitizerMiddleware
confidence: high
status: active
depends-on:
  - infra/异常体系与映射
  - infra/可观测性与质量治理
---

# infra / 横切治理中间件 子模块概览
> 以 LangChain `AgentMiddleware` 洋葱模型承载 DeepAgent 单体的横切治理：输入清洗、异常边界、遥测埋点、上下文压缩、工具入参修复。
> 本子模块不含业务流程，只决定「请求进入模型/工具前后被如何修饰与保护」。
> 唯一装配入口是 `DeepAgentMiddlewareRegistry.build_pipeline()`，按 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 声明式构建。

## 模块定义
横切治理中间件负责实现 DeepAgent 单 Worker 运行时的非业务横切逻辑：以可插拔、可排序的中间件链形式，将清洗、可观测、上下文治理与工具调用规范化统一挂载到 LangGraph agent 的执行链路上。

## 子模块上下文
所属父级见 [[repos/infra/overview]]，本子模块对应其中「DeepAgent 运行时」节点下的横切治理层；与 [[repos/infra/submodules/异常体系与映射/overview]] 通过 `RegistryExceptionMapper` / `FailureContext` 协作。

```mermaid
graph TD
    Parent["infra 仓 / DeepAgent 运行时"] --> Self["本子模块: 横切治理中间件"]
    Self -->|build_pipeline 组装| Spec["DeepWorkerSpec 规格"]
    Self -->|guard 异常标准化| EM["异常映射与失败上下文"]
    Self -->|guard 输入清洗| SAN["输入清洗管道"]
    Self -->|telemetry 埋点| OBS["可观测性组件状态"]
    Self -->|tool_sanitizer 路径归一| FS["虚拟文件系统根路径"]
```

顺序即包裹次序：`guard` 最外层、`tool_sanitizer` 最内层，故 `awrap_tool_call` 的入参先经 `tool_sanitizer` 修复再进入真实工具，而异常先被 `guard` 观测到（外层先捕获）。

兼容门面说明：根级 `sources/infra/middlewares/deepagent_*.py` 四个文件仅为兼容转发门面（re-export），实际实现均在本子模块目录，改造时只改本目录，门面保持签名不变。

## 模块职责与组织
```mermaid
graph TD
    REG["registry.py: 注册中心 + 不可变构建上下文 + 默认顺序"] --> INIT["__init__.py: @register 声明四个 builder"]
    INIT --> G["guard: abefore_agent 输入清洗 / awrap_model_call & awrap_tool_call 异常边界"]
    INIT --> T["telemetry: 轮次心跳与工具耗时埋点"]
    INIT --> C["context_window: 滑动窗口折叠 + 轮次熔断 + 防早退"]
    INIT --> S["tool_sanitizer: 虚拟路径归一 + execute timeout 剥离"]
```

## 名词解释
- 洋葱中间件：按 order 顺序构建、模型/工具调用前后对称包裹的执行链。
- builder：签名为 `(MiddlewareBuildContext) -> Optional[AgentMiddleware]` 的工厂函数，返回 `None` 表示该环节跳过。
- scoped_name：带作用域的 Worker 名称，作为中间件日志与埋点前缀。

## 职责边界
**负责：**
- 中间件注册、顺序编排与按需裁减（返回 `None` 跳过）。
- 最新用户消息的输入清洗、异常归一与 `GraphInterrupt` 放行。
- 上下文窗口折叠、轮次硬熔断、伪终止拦截。
- 虚拟文件系统工具路径归一化与 `execute` 参数修复。

**不负责：**
- 具体业务 prompt 与子智能体拓扑（由 spec/worker 层负责，置信度：中）。
- 异常分类规则本身（由 `RegistryExceptionMapper` 负责，置信度：高）。
- 模型供应商调用与工具真实实现（由 LangChain/LangGraph 负责，置信度：高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| langchain `AgentMiddleware` | 中间件基类与 `AgentState/ModelRequest/ModelResponse` | — |
| langgraph `ToolCallRequest` | 工具调用请求对象与 `override()` | — |
| `infra.observability` | `get_current_trace_id` / `emit_component_status` | [[repos/infra/api-depend]] |
| `infra.sanitization_pipeline` | `InputSanitizationPipeline.asanitize` | [[repos/infra/api-depend]] |
| `infra.registry_exception_mapper` | 异常到 `FailureContext` 的映射 | [[repos/infra/submodules/异常体系与映射/overview]] |
| `schemas.recovery` | `FailureContext` 结构 | [[repos/infra/data-models]] |

## 相关流程
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]
- [[repos/infra/submodules/横切治理中间件/api-both]]
- [[repos/infra/submodules/横切治理中间件/constrains]]

## 相关页面

- [[repos/infra/submodules/横切治理中间件/feature-coupling]]
- [[repos/infra/submodules/横切治理中间件/data-models]]
