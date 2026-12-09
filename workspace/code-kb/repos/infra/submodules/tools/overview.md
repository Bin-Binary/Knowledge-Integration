---
title: 工具提供者注册与聚合（tools）
type: overview
created: 2026-12-10
updated: 2026-12-10
repo: infra
confidence: high
status: active
depends-on:
  - infra/skills
public-entry:
  - sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
---

# infra / tools 子模块概览
> `infra/tools` 是 LangChain 工具（`BaseTool`）的**插件化装配层**：装饰器自注册 + 包自动发现 + 构造器签名依赖注入 + 按 `priority` 去重聚合，最终对一个 Agent 输出一份扁平工具列表。它同时容纳三组具体 Provider（Git / 记忆 / 思考）。

## 模块定义
`infra/tools` 负责实现 `infra` 执行框架中的**工具提供者注册目录（ToolProviderCatalog）与聚合注册器（AggregatedToolRegistry）**，并以 Provider 形式内置 `git__*`、`memory__*`、`think__*` 三族工具。

## 子模块上下文
- 所属仓：[[repos/infra/overview]]；在仓级组织图中对应**工具层（tools）**，向上被 Agent 工厂消费，向下调用 `infra.observability`（状态上报）、`protocols`（记忆/注册协议）、`schemas`（入参契约）。
- 兄弟子模块：
  - [[repos/infra/submodules/skills/overview]]：`DEFAULT_TOOL_PACKAGES` 显式包含 `infra.skills`，本子模块的发现流程会 import 技能包（单向被动依赖）。
  - `infra.mcp`：同属默认扫描包，把 MCP 工具包装为 Provider（置信度：中，仅由包名推断）。
  - `infra.observability`：`emit_component_status` / `get_current_session_id` / `get_current_trace_id` 的提供方。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: tools"]
    Self -->|discover 扫描| Skills["兄弟子模块: skills"]
    Self -->|discover 扫描| Mcp["兄弟子模块: mcp"]
    Self -->|上报状态| Obs["infra.observability"]
    Self -->|实现| Proto["protocols.integration.ToolRegistryProtocol"]
```

## 模块职责与组织
四个职责单元：注册目录（元数据）、聚合器（装配与去重）、Provider 基契约、具体 Provider 实现。

```mermaid
graph TD
    R["ToolProviderCatalog: 装饰器注册 + 包扫描发现 + priority 排序"] --> G["AggregatedToolRegistry: 签名注入实例化 + 同步/异步统一调度 + 同名去重"]
    R --> S["ToolProviderSpec: provider_id / provider_cls / priority / agents / enabled"]
    G --> P["具体 Provider: GitToolProvider / IsomorphicMemoryToolProvider / ThinkToolProvider"]
    P --> T["BaseTool 列表: git__* / memory__* / think__*"]
```

## 名词解释
- **Provider（工具提供者）**：实现 `get_tools_for_agent(agent_name)` 的类，可同步或异步返回 `List[BaseTool]`。
- **provider_id**：全局唯一的 Provider 标识，重复注册直接 `ValueError`。
- **priority**：整数，**数值越小越优先**；同名工具由高优先级 Provider 占位，低优先级被 shadow。
- **依赖注入**：`build_from_catalog(**available_dependencies)` 依据 `__init__` 形参名匹配注入；必填形参缺失即启动失败。
- **Tool Registry Protocol**：`protocols.integration.ToolRegistryProtocol`（`get_tools_for_agent` 异步契约）。

## 职责边界
**负责：**
- Provider 的注册、发现、排序、实例化、按 Agent 过滤与同名去重。
- 内置工具族的实现与入参 Schema（Pydantic `BaseModel`）声明。

**不负责：**
- 工具的编排与调用决策（由 Agent/LLM 侧决定，置信度：高）。
- 工具审批的交互实现：`git__push` 仅通过 `metadata={"requires_approval": ...}` **声明**高危属性，具体审批由上层执行器完成（置信度：中）。
- 技能目录的装载与授权（由 [[repos/infra/submodules/skills/overview]] 负责，置信度：高）。
- 记忆内核本身：`memory__*` 只通过 `RuntimeMemoryProtocol` 转发（置信度：高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `protocols.integration.ToolRegistryProtocol` | 聚合器对外契约 | [[repos/infra/api-depend]] |
| `protocols.RuntimeMemoryProtocol` / `MemorySearchScope` | `memory__*` 的运行时记忆后端与检索范围枚举 | [[repos/infra/api-depend]] |
| `schemas.plan.ExecutionPlan` | `think__plan_todos` 的规划蓝图结构 | [[repos/infra/api-surface]] |
| `infra.observability` | 组件状态上报、会话/追踪 ID | [[repos/infra/api-surface]] |
| `langchain_core.tools.BaseTool/StructuredTool` | 工具与异步协程封装 | [[repos/infra/api-depend]] |
| 宿主 `git` 可执行文件 | `git__*` 全部能力 | [[repos/infra/submodules/tools/constrains]] |

## 相关流程
- 被依赖（入）：`infra.mcp` 以 `@register_provider(provider_id="mcp_tools", priority=30)` 自注册到本目录，并由 `build_from_catalog(mcp_manager=...)` 按形参名注入连接池 → [[repos/infra/submodules/MCP 工具集成/overview]]（证据已核实：`mcp/tool_provider.py`、`tools/registry.py:DEFAULT_TOOL_PACKAGES`，置信度：高）
- 注册→发现→实例化→聚合主干：[[repos/infra/submodules/tools/state-transition]]
- 工具族与接口契约：[[repos/infra/submodules/tools/api-both]]
- 安全与优先级耦合：[[repos/infra/submodules/tools/feature-coupling]]
- 约束与失败模式：[[repos/infra/submodules/tools/constrains]]
