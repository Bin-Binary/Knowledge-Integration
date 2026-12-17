---
title: 基础设施适配层
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/tools/registry.py:AggregatedToolRegistry
  - repos/Langgraph/infra/llm/resilient_model.py:ResilientModel
  - repos/Langgraph/infra/event_bus/bus.py:AsyncEventBus
  - repos/Langgraph/app/resilience_pipeline.py:ACTIVE_EXCEPTION_SPECS
confidence: medium
status: active
---

# 特性耦合：基础设施适配层
> 适配层的耦合集中在三处：**协议级耦合**（上层只认 `protocols/`）、**策略链顺序**（默认异常规格与恢复管线次序）、**同名中间件双份**（`infra/deepagent/middlewares/*` 与 `infra/middlewares/deepagent_*`）。

## 耦合关系图
```mermaid
flowchart LR
    B([基础设施适配层])
    F1[契约与协议层] -- 协议级耦合 protocols --> B
    B -- 共享清单 ToolProviderCatalog --> F2[工具与 MCP 生态]
    F3[app/resilience_pipeline] -- 配置 ACTIVE_EXCEPTION_SPECS / RECOVERY_PIPELINE_ORDER --> B
    B -- 事件名约定 --> F4[内部知识引擎 / 反思]
    B -- 生命周期 连接与池 --> F5[装配与接入网关]
    B -- 直接调用 工具表 --> F6[领域能力组件]
```

## 耦合的特性
- **协议级耦合（契约与协议层）**：`AggregatedToolRegistry` 实现 `ToolRegistryProtocol`，`SkillCatalog` 满足 `SkillCatalogProtocol`；协议字段变更会让所有适配器同步失效（见 [[repos/Langgraph/submodules/契约与协议层/overview]]）。
- **策略链顺序耦合**：`infra/registry_exception_mapper.py` 的 `RegistryExceptionMapper` 依赖 `app/resilience_pipeline.py` 的 `ACTIVE_EXCEPTION_SPECS` 注册异常规格；`components/recovery/registry.py:RecoveryPluginRegistry.build_handlers(enabled_names=RECOVERY_PIPELINE_ORDER, shared_deps=...)` 依赖同一模块导出的管线次序。异常规格与恢复次序**必须同步**，否则异常映射到不存在的处理器。
- **同名中间件双份（低置信度耦合点）**：`infra/deepagent/middlewares/{bridge,compaction,context_window,prompts,registry,telemetry,tool_sanitizer}.py` 与 `infra/middlewares/deepagent_{bridge,context_window,telemetry,tool_sanitizer}.py` 是「运行器内挂载」与「图级挂载」两套壳；改一份而不改另一份会造成行为分叉。
- **事件通道耦合**：`AsyncEventBus` 的事件名被 `components/internal_knowledge/bus_subscriber.py`、`components/reflection/subscriber.py` 订阅；事件载荷 schema 变更影响下游消费者（见 [[repos/Langgraph/submodules/领域能力组件/overview]]）。
- **生命周期耦合**：MCP 客户端、Qdrant 存储、深代理池由装配阶段构造、随进程 lifespan 回收；连接未关闭会造成资源泄漏。

## 耦合方式
- **协议级耦合**：`Protocol` 结构化子类型，无继承、无注册表绑定；方向为上层 → 适配器（依赖倒置）。
- **配置**：异常规格清单与恢复次序作为常量从 `app/resilience_pipeline` 注入（`ACTIVE_EXCEPTION_SPECS`、`RECOVERY_PIPELINE_ORDER`）。
- **事件**：适配层发布、领域组件订阅；方向单向。
- **直接调用**：工具聚合表被领域组件直接调用；方向上层 → 适配层。
- **共享状态**：`ResilientModel` 的策略链在构造期确定，运行期不可变（低置信度：未读策略链实现体）。

## 解耦边界与注意
- **牵连点**：改 `protocols/` 字段 → 同步全部适配器与装配阶段；改 `ACTIVE_EXCEPTION_SPECS` → 同步 `RECOVERY_PIPELINE_ORDER`；改事件名/schema → 同步订阅方。
- **同步检查**：升级 `langchain-mcp-adapters`（可选依赖）需确认 `infra/mcp/tool_provider.py` 的适配签名；替换向量库需同步 `infra/vector/qdrant_store.py` 与知识检索中间件。
- **静默出错风险**：双份深代理中间件漏改；可选依赖缺失时 MCP 工具静默不可用（单点容错设计，但上层若无感知即表现为"工具不存在"）。
- 外部知识缺失：策略链的触发顺序是否影响幂等，无设计文档说明（低置信度）。
