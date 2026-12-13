---
title: 工具自发现注册
type: submodule
created: 2026-06-10
updated: 2026-06-10
sources:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - sources/infra/tools/git_tools.py:GitToolProvider
  - sources/infra/tools/memory_tools.py
  - sources/infra/tools/think_tools.py
  - sources/infra/tools/__init__.py
confidence: medium
status: active
repo: infra
public-entry:
  - sources/infra/tools/__init__.py
depends-on:
  - infra/MCP连接池
  - infra/受控文件系统后端
---

工具自发现注册是本仓「扩展装配」的核心机制：**新增一个工具源只需在源码树里放一个带 `@register_provider` 的类，不需要改任何装配代码**。装配期由 `AggregatedToolRegistry.build_from_catalog()` 递归扫描并实例化，再按 agent 名裁剪出可用工具集。

## 定位

- 在分层中处于**包门面层之下、能力域层**：`tools/` 是被 `deepagent/factory.py::DeepAgentRuntimeFactory.build_worker()` 消费的「工具供给端」。
- 解决的问题：工具来源异构（仓内受控 Git 工具、记忆/思考工具、外部 MCP 工具未来持续增加），装配方不应感知具体实现类。
- 对外唯一稳定入口是 `tools/__init__.py` 的重导出；内部实现细节（provider 基类、注册表结构）不对仓外承诺。

## 结构

| 文件 | 角色 |
|---|---|
| `tools/registry.py` | 注册表与聚合器：`@register_provider` 装饰器、`AggregatedToolRegistry`（`build_from_catalog()` 扫描 + `get_tools_for_agent()` 裁剪） |
| `tools/git_tools.py` | `GitToolProvider`，提供受控 Git 工具族（read/log/diff/status 等） |
| `tools/memory_tools.py` | 记忆类工具 provider（与运行时工作记忆交互） |
| `tools/think_tools.py` | 思考/规划类工具 provider |
| `tools/__init__.py` | 公共 API 门面 |

## 关键实现

1. **声明式注册**：provider 类通过 `@register_provider` 装饰器登记到模块级注册表，携带优先级数字（`GitToolProvider` = 20、`McpToolProvider` = 30）。数字越小越先被考虑，用于同类工具冲突时的收敛顺序。
2. **递归自发现**：`build_from_catalog()` 遍历 `tools/` 子包并实例化所有已登记 provider，无需显式清单文件。仓内新增 provider 文件即自动纳入。
3. **依赖注入**：实例化时以 `inspect.signature` 读取 provider `__init__` 形参，从已构建的上下文（后端、配置、连接池等）按名取实参注入，避免 provider 直接 import 运行时对象形成环依赖。
4. **按 agent 裁剪**：`get_tools_for_agent(agent_name)` 依据 provider 声明的适用范围过滤，产出 `create_deep_agent()` 所需的工具列表；同时执行**保留名过滤**，防止自定义工具覆盖框架内置工具名。
5. **与 MCP 的统一收口**：MCP 工具不另立通道，而是以 `McpToolProvider`（来自 `mcp/tool_provider.py`）走同一条注册—聚合路径，使「本地工具」与「远端 MCP 工具」在装配层同构。

## 边界

- **in scope**：provider 注册表、扫描顺序、优先级收敛、依赖注入、按 agent 裁剪、保留名过滤。
- **out of scope**：单个工具的鉴权与路径守卫（归 [[repos/infra/submodules/本地沙箱与权限守卫/overview|本地沙箱与权限守卫]]）；MCP 连接生命周期（归 [[repos/infra/submodules/MCP连接池/overview|MCP连接池]]）；工具调用异常语义（归 [[repos/infra/submodules/统一异常与声明式映射/overview|统一异常与声明式映射]]）。
- **注意**：provider 的扫描与实例化是**启动期一次性**动作，运行期不再热更新工具集；新增工具需重建 worker。

## 路由

- 接口双侧：[[repos/infra/submodules/工具自发现注册/api-both|工具自发现注册 · 接口]]
- 耦合关系：[[repos/infra/submodules/工具自发现注册/feature-coupling|工具自发现注册 · 耦合]]
- 生命周期：[[repos/infra/submodules/工具自发现注册/state-transition|工具自发现注册 · 生命周期]]
- 仓级上下文：[[repos/infra/overview|infra 仓库总览]]
