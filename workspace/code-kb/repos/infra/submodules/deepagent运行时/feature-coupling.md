---
title: deepagent运行时-特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory._filter_non_conflicting_tools()
  - infra/deepagent/spec.py:DEEPAGENTS_RESERVED_TOOL_NAMES
  - infra/deepagent/spec.py:SUBAGENT_INHERITED_READONLY_TOOLS
  - infra/deepagent/subagents.py:prepare_subagents()
  - infra/deepagent/subagents.py:load_agents_contract()
  - infra/deepagent/middlewares/registry.py:DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER
confidence: medium
status: active
---

# 特性耦合：deepagent运行时

> 通过「共享常量 + 编译期一次性快照 + 全局注册表」与工具系统、技能系统、后端沙箱、可观测与子智能体深度绑定；多数耦合不在调用图上，而在名字约定与编译期时序上。

## 耦合关系图

```mermaid
flowchart LR
    B([deepagent运行时])
    B -- 共享常量/保留名 --> T[工具系统 ToolRegistry]
    B -- 目录快照 --> S[技能系统 SkillCatalog]
    B -- 实例注入 --> K[受控后端与沙箱]
    B -- 中间件链 --> O[可观测/遥测]
    B -- 只读白名单 --> A[子智能体子系统]
    L[ResilientChatModel] -- 模型句柄 --> B
```

## 耦合清单

| 对端 | 耦合方式 | 耦合点 | 耦合强度 | 变更影响 |
|---|---|---|---|---|
| 工具系统 | 常量约定 | `DEEPAGENTS_RESERVED_TOOL_NAMES`、`_filter_non_conflicting_tools()` | 强（名字空间共享） | 新增原生工具名须同步常量，否则被静默丢弃 |
| 技能系统 | 编译期快照 | 技能目录在 build 时一次性解析进系统提示 | 中（快照，非实时） | 运行期新增技能不生效，需重建 runner |
| 后端沙箱 | 依赖注入 | `build_worker` 调 `BackendFactory.create(spec.backend_profile)`，shell/文件工具由后端能力决定 | 强 | 后端 profile 变更必须重建 spec |
| 可观测 | 中间件顺序 | `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER = guard → telemetry → context_window → tool_sanitizer` | 中 | 顺序变动直接影响守卫与遥测覆盖范围 |
| 子智能体 | 白名单 + 中间件复用 | `SUBAGENT_INHERITED_READONLY_TOOLS`、`prepare_subagents(max_rounds=8)` | 中强 | 主链新增工具默认不给子链，需显式扩白名单 |
| 契约文本 | 单一来源 | `load_agents_contract()` 渲染 `AGENTS.md` 后主/子共享 | 中 | 文件缺失或占位符未替换会导致全链提示污染 |
| 模型容灾 | 句柄传入 | `extract_chat_models()`；`backup_model` 被丢弃 | 弱（已解耦） | 容灾策略变更不影响本模块 |

## 隐式耦合与风险

1. **名字即契约**：工具名、子智能体名、中间件名均以字符串跨模块匹配，重命名无编译期保护；注册中心 `KeyError` 会在编译期炸出。
2. **时序耦合**：契约读取、技能解析、工具过滤全部发生在 `ensure_compiled` 首次调用；此后所有外部变更不可见——这是"编译期快照"的本质代价。
3. **顺序敏感**：`guard` 必须在 `telemetry` 之前、`tool_sanitizer` 靠后，否则鉴权或脱敏会漏过部分调用路径（依据默认序推断，置信度中）。
4. **跨轮记忆外置**：本模块不持有会话状态，checkpointer + `thread_id` 由 `config` 透传，属于弱耦合但断链即丢上下文。

## 关联

- [[repos/infra/overview]]、[[repos/infra/architecture]]、[[repos/infra/submodules/受控后端与沙箱/overview]]
- 约束细化见 [[repos/infra/submodules/deepagent运行时/constrains]]
