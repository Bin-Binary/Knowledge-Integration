---
title: 工具自发现注册 · 接口双侧
type: submodule
created: 2026-06-10
updated: 2026-06-10
sources:
  - sources/infra/tools/__init__.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:register_provider
  - sources/infra/tools/git_tools.py:GitToolProvider
confidence: medium
status: active
repo: infra
depends-on:
  - infra/MCP连接池
---

本页把 `tools/` 的调用面拆成两侧：**对外**（仓外/上层如何使用工具集）与**对内**（仓内如何新增一个工具源）。两侧共用同一份注册表，接口语义一次定义、多处引用。

## 对外接口（被上层消费）

| 接口 | 形态 | 语义 |
|---|---|---|
| `tools` 包公共符号 | `tools/__init__.py` 重导出 | 仓外唯一稳定导入面；不承诺内部 provider 类名 |
| `AggregatedToolRegistry.build_from_catalog(...)` | 装配期工厂方法 | 扫描注册表并实例化全部 provider，返回可聚合的工具集 |
| `AggregatedToolRegistry.get_tools_for_agent(agent_name)` | 查询方法 | 按 agent 名 + provider 声明范围裁剪工具；含保留名过滤 |
| `tools` 导出后注入 | 传给 `create_deep_agent(tools=...)` | 由 `deepagent/factory.py` 调用，工具集成为 DeepAgent 的 action 空间 |

**契约要点**

- 输入：`agent_name` 字符串（与 `DeepWorkerSpec` 中声明的 agent 标识一致）；无 agent 语义的通用工具不依赖该参数。
- 输出：可直接交给 DeepAgents 的工具列表；顺序受 provider 优先级控制（20 先于 30）。
- 错误面：provider 实例化失败应向上抛结构化异常，由 [[repos/infra/submodules/统一异常与声明式映射/overview|统一异常与声明式映射]] 统一包装；**不静默吞掉**，避免「工具静默缺失」。

## 对内接口（扩展点）

| 扩展点 | 形式 | 使用方式 |
|---|---|---|
| `@register_provider` | 类装饰器 | 标注 provider 类并声明优先级；放在 `tools/` 子包内即被递归发现 |
| provider `__init__` 形参 | 命名依赖注入接口 | 形参名即注入键，由 `inspect.signature` 解析；需要什么声明什么，不 import 运行时单例 |
| 适用范围声明 | provider 元数据 | 决定 `get_tools_for_agent()` 是否把该 provider 的工具交给某 agent |
| `McpToolProvider` 同构接入 | 复用同一扩展点 | 远端 MCP 工具以 provider 身份注册，不新增装配分支 |

**契约要点**

- 新增 provider 的**唯一必要条件**：类可无参/可注入地构造 + 已加装饰器；**禁止**修改 `registry.py` 来登记。
- 命名冲突时由优先级数字收敛，低优先级 provider 的同名工具让位；框架保留名不可被覆盖。
- provider 内部若需外部连接（如 MCP 会话），必须通过注入获得连接管理器，不得自行创建连接——连接治理权归 [[repos/infra/submodules/MCP连接池/overview|MCP连接池]]。

## 与相邻接口的边界

- 不定义 LLM 侧 tool schema 的生成规则：交由 DeepAgents 从函数签名反射。
- 不定义工具执行期的异常升级策略：见 [[repos/infra/submodules/统一异常与声明式映射/overview|统一异常与声明式映射]]。
- 不定义工具落地的文件/进程权限：见 [[repos/infra/submodules/本地沙箱与权限守卫/overview|本地沙箱与权限守卫]]。

## 路由

[[repos/infra/submodules/工具自发现注册/overview|← 返回子模块总览]] · [[repos/infra/submodules/工具自发现注册/feature-coupling|耦合关系 →]]
