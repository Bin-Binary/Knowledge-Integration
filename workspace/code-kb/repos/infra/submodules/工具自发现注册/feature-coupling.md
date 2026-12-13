---
title: 工具自发现注册 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
sources:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/mcp/tool_provider.py:McpToolProvider
  - sources/infra/tools/git_tools.py:GitToolProvider
confidence: medium
status: active
repo: infra
depends-on:
  - infra/运行时工厂与执行器
  - infra/MCP连接池
  - infra/子智能体装配与中间件链
---

工具注册表不是孤立模块：它处在**装配链的中段**，上游由工厂调用、下游把工具塞进 DeepAgent 的 action 空间，横向还挂着 MCP 与受控后端。改这里的收敛规则，影响面会同时打到装配、权限与可观测三条线。

## 耦合点

| 对端 | 耦合性质 | 具体接触面 | 变更传导 |
|---|---|---|---|
| [[repos/infra/submodules/运行时工厂与执行器/overview\|运行时工厂与执行器]] | 调用方（上游） | `build_worker()` 内调用 `build_from_catalog()` → `get_tools_for_agent()` | 若裁剪签名变化，工厂装配代码必须同改；worker 缓存图需重建 |
| [[repos/infra/submodules/MCP连接池/overview\|MCP连接池]] | 供给双方（双向） | `McpToolProvider`（优先级 30）以 provider 身份注册；其 `__init__` 依赖注入连接管理器 | 连接池不可用 → provider 实例化失败或工具集残缺，需与异常映射联动降级 |
| [[repos/infra/submodules/受控文件系统后端/overview\|受控文件系统后端]] | 能力依赖 | Git/文件类工具的执行最终落到受控后端 | 后端路径策略收紧会影响工具实际可用性，但不改注册表结构 |
| [[repos/infra/submodules/子智能体装配与中间件链/overview\|子智能体装配与中间件链]] | 语义对齐 | `agent_name` 既是中间件切面也是工具裁剪键 | 新增子智能体需同步补齐它的 provider 适用范围，否则工具集为空 |
| [[repos/infra/submodules/统一异常与声明式映射/overview\|统一异常与声明式映射]] | 错误出口 | provider 构造/工具执行异常统一上行 | 新增 provider 须声明其异常规格，否则落入兜底映射 |

## 上游依赖（本模块依赖谁）

- 运行时上下文对象（后端、配置、连接管理器）：由工厂在装配时构造并注入，本模块不自行创建。
- DeepAgents 框架：工具列表的最终消费方，决定工具 schema 与调用协议。

## 下游影响（谁依赖本模块）

- 工厂装配与 worker 编译图缓存：工具集是编译输入的一部分。
- 子智能体：工具可见范围即子智能体的能力边界。
- 端到端执行流：工具调用是 LLM 轮次中的实际动作出口，注册缺失表现为「模型说不会做」。

## 变更传导规则

1. **新增 provider**：只需新增文件 + 装饰器；若被新 agent 使用，须同轮补该 agent 的中间件与提示词声明，否则能力可见但不可用。
2. **调整优先级数字**：直接影响同名工具的收敛结果，属于**行为变更**，需回归依赖该工具名的子智能体。
3. **改裁剪键（agent_name 语义）**：跨模块破坏性变更，工厂、子智能体、flows 页需同步。
4. **接入新工具协议**：优先以 provider 形态接入，禁止在工厂里加分支——否则装配链与注册表出现双份真相。

## 路由

[[repos/infra/submodules/工具自发现注册/overview|← 返回子模块总览]] · [[repos/infra/submodules/工具自发现注册/api-both|接口双侧 →]]
