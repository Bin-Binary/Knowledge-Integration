---
title: 契约与协议层 · 设计约束与风险
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
sources:
  - sources/Langgraph/protocols/__init__.py
  - sources/Langgraph/protocols/agent.py
  - sources/Langgraph/schemas/__init__.py
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/infra/budget/resolution.py
---

# 契约与协议层 · 设计约束与风险

## 一、设计约束（源码注释明文口径）

1. **依赖倒置（DIP）**：所有跨模块依赖必须从 `protocols` 包导入 `Protocol`，**严禁**直接依赖具体实现类（`protocols/__init__.py` 设计原则 1）。
2. **门面收敛**：内部按领域拆分的子模块路径不得泄露给调用方，统一从 `protocols` / `schemas` 扁平导入（原则 2）。
3. **显式契约**：公共符号严格由 `__all__` 控制，内部泛型变量与辅助类型不导出（原则 3）。
4. **schema 分层基型**：`schemas/base.py` 提供 `BoundaryRequestSchema`（跨边界请求）、`ImmutableSchema`（不可变值对象）、`LLMOutputSchema`（模型输出结构）、`DocumentedEnum`（带文档枚举）、`SelfIntrospectable`（可自省）、`AgentToken` 等基型，各域 schema 继承它们以获得统一校验/序列化语义。

## 二、已知缺陷与风险

### R1（高）`__all__` 声明与实际导入不一致——`from ... import *` 会直接炸

| 包 | `__all__` 中声明但**未 import** 的符号 | 后果 |
|---|---|---|
| `protocols/__init__.py` | `ToolCapableAgentProtocol`（`.agent` 只导入了 `AgentProtocol`） | `from protocols import *` 会抛 `AttributeError`；`protocols.ToolCapableAgentProtocol` 属性访问亦失败 |
| `schemas/__init__.py` | `FallbackTrigger`（`.decision` 只导入 `FallbackPlan`/`IntentResult`/`RouteDecision`）、`FailureCategory`（`.recovery` 只导入 `FailureContext`/`RecoveryOutcome`） | 同上 |

**反向不对称**：`schemas/base.py` 的 `StreamEvent` 已被 import 进 `schemas/__init__.py`，却**未列入 `__all__`** → 调用方按门面约定"从 `schemas` 导入公共符号"时会找不到它，只能绕过门面直接 `from schemas.base import StreamEvent`。
**建议**：补 import 或从 `__all__` 中移除，二者取其一；`StreamEvent` 补进 `__all__`（它是 SSE 对外事件形状，属公共面）。

### R2（中）契约定义发散：并非所有 Protocol 都落在 `protocols` 包

- `infra/budget/keys.py` 内定义了 `TaskTypeCatalogProtocol`、`ComplexityPolicyProtocol`；
- `infra/budget/resolution.py` 内定义了 `BudgetCardSource`（`@runtime_checkable`）。

它们用 `@runtime_checkable` + 最小字段声明保持"鸭子契约"的可替换性（配置模型与测试替身均可满足），**设计上正确**，但与"所有契约统一从 `protocols` 包导出"的原则冲突：影响面遍历时，改这几个契约不会在 `protocols` 页被看见。属**有意识的权衡**，登记为漂移风险而非缺陷。

### R3（中）契约层承载业务目录，业务与契约同步演进

`schemas/intent_and_route_catalog.py` 承载意图/路由业务目录模型。业务增删必须同步改 `config/intent_catalog.json` / `config/route_catalog.json`，否则启动期即失败（fail-fast，属**期望行为**）；但意味着契约层的变更会被"业务运营动作"触发，不能只按 API 兼容性评估。

### R4（信息）叶节点假设必须被维护

本主题 `depends-on: []`。一旦有人为了图省事在 `schemas` 里 import 仓内模块（例如以便利 import 装配/领域组件），依赖方向立刻反转并引入循环依赖。**约束**：本两包只允许标准库与 pydantic。

## 三、反例与边界（不要做的事）

- 不要用双中括号 wikilink 语法指向源码文件（`protocols/agent.py` 这类只写在 `sources` 或 inline code 里）——双链只指向知识库页面。
- 不要把 `protocols` 的协议当"抽象基类"去 `isinstance` 断言行为语义：它们是结构化声明，`runtime_checkable` 只校验方法存在与否，不校验语义。

## 四、相关页面

[[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/契约与协议层/data-models]] · [[repos/Langgraph/submodules/契约与协议层/feature-coupling]] · [[repos/Langgraph/constraints]]（仓级约束汇总）
