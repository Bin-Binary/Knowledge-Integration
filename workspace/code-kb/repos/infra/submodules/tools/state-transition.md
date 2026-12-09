---
title: 工具提供者注册与聚合状态流转
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - sources/infra/tools/registry.py:ToolProviderCatalog.discover()
  - sources/infra/tools/registry.py:ToolProviderCatalog.get_specs()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
confidence: high
status: active
---

# 工具提供者注册与聚合状态流转
> 一个 Provider 从"类定义"到"某 Agent 的工具列表"经历 7 个状态：**标注 → 已注册 → 被发现 → 待实例化 → 已实例化 → Agent 过滤 → 去重聚合**。目录是**进程级类变量**，聚合结果是**每 Agent 每次现算**。上游定义见 [[repos/infra/submodules/tools/overview]]。

## 状态定义

| 状态 | 判定依据 | 载体 |
|---|---|---|
| `ANNOTATED` | 类上带 `@ToolProviderCatalog.register_provider(...)` | 源码 |
| `REGISTERED` | 装饰器已执行，`_specs[provider_id]` 写入 | `ToolProviderCatalog._specs` |
| `DISCOVERED` | 所属包已被 `discover()` 导入，且包名进入 `_discovered_packages` | `_discovered_packages` |
| `ENABLED/ORDERED` | `spec.enabled is True`，并按 `priority` 升序 | `get_specs()` 返回值 |
| `INSTANTIATED` | `inspect.signature` 注入成功并构造实例 | `AggregatedToolRegistry._providers` |
| `AGENT_SCOPED` | `spec.agents is None` 或 `agent_name in spec.agents`，且 Provider 内部白名单放行 | `get_tools_for_agent` 循环 |
| `DEDUPED` | 工具名首次出现，进入 `deduped_tools` | 返回的 `list[BaseTool]` |

## 主干流转

```mermaid
stateDiagram-v2
    [*] --> ANNOTATED: 类定义 @register_provider
    ANNOTATED --> REGISTERED: 模块被 import 时装饰器执行
    ANNOTATED --> DUPLICATE: provider_id 已存在 -> ValueError
    REGISTERED --> DISCOVERED: discover() walk_packages 递归导入
    DISCOVERED --> ENABLED: enabled 为真
    DISCOVERED --> DISABLED: enabled=False (被 get_specs 过滤)
    ENABLED --> INSTANTIATED: build_from_catalog 按签名注入依赖
    ENABLED --> MISSING_DEP: 必填形参未注入 -> RuntimeError
    INSTANTIATED --> AGENT_SCOPED: spec.agents 放行且 Provider 白名单放行
    INSTANTIATED --> TOOL_EMPTY: Provider 依赖缺失或白名单拒绝 -> 返回 []
    AGENT_SCOPED --> DEDUPED: 工具名首现
    AGENT_SCOPED --> SHADOWED: 工具名已存在 (低优先级被覆盖, debug 日志)
    DEDUPED --> [*]
```

## 关键流转说明

1. **注册发生在 import 期，不是显式调用**：`register_provider` 是装饰器，只有模块被导入才会写入 `_specs`；这就是 `discover()` 必须先跑的原因（`build_from_catalog` 内部第一步即 `ToolProviderCatalog.discover(packages)`）。
2. **`discover` 幂等但不钝感**：`if package_name in cls._discovered_packages: continue` 按**包名**去重；同一进程内第二次 `discover` 不会重复导入，因此**运行期新增的模块不会被二次发现**，需重启进程或 `reset()`。
3. **注入即校验**：实例化循环里，未提供的必填形参立刻 `RuntimeError`，**装配是全有或全无**——单个 Provider 缺依赖会导致整个注册器构建失败（不像工具调用失败那样降级为字符串）。
4. **双层 Agent 过滤**：目录层 `spec.agents`（由装饰器 `agents=` 决定）与 Provider 层 `_allowed_agents`（由 `__init__` 入参决定）**同时存在且语义重叠**；两层都为 `None` 才表示不限。
5. **去重顺序 = 优先级顺序**：`deduped_tools` 的遍历顺序由 `_providers` 顺序（即 `get_specs()` 的 priority 升序）决定，`SHADOWED` 转移只写 `logger.debug`，**无告警级可观测性**。
6. **聚合结果不缓存**：每次 `await get_tools_for_agent(agent_name)` 都重新遍历 Provider 并调用其 `get_tools_for_agent`（可能触发文件/网络探测，如 `GitToolProvider` 在构造期已完成 git 定位，调用期不再探测）。

## 终态与不可达态
- 终态：`DEDUPED`、`TOOL_EMPTY`、`SHADOWED`、`DUPLICATE`、`MISSING_DEP`、`DISABLED`。
- 不可达：**注销/热替换 Provider**（除测试用 `reset()` 全清，无单个 Provider 下线入口）；**工具级优先级**（优先级只作用于 Provider，粒度不到单个工具，同 Provider 内工具顺序即声明顺序）。

## 关联
- 接口签名与工具清单：[[repos/infra/submodules/tools/api-both]]
- 优先级/注入/安全耦合：[[repos/infra/submodules/tools/feature-coupling]]
- 常量上限与失败模式：[[repos/infra/submodules/tools/constrains]]
