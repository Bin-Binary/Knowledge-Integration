---
title: 深度智能体运行时
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry
  - sources/infra/deepagent/middlewares/registry.py:DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER
  - sources/infra/deepagent/spec.py:DEEPAGENTS_RESERVED_TOOL_NAMES
  - sources/infra/deepagent/spec.py:SUBAGENT_INHERITED_READONLY_TOOLS
  - sources/infra/deepagent/subagents.py:prepare_subagents()
  - sources/infra/deepagent/factory.py:build_worker()
confidence: medium
status: active
---

# 特性耦合：深度智能体运行时
> 本子模块的关键耦合来自三类隐式约定：进程级中间件注册表（名称+顺序即契约）、工具名命名空间（DeepAgents 保留名与继承白名单）、以及工作区 `AGENTS.md` 契约文件的编译期读取。

## 耦合关系图
```mermaid
flowchart LR
    B([深度智能体运行时])
    B -- 共享全局注册表 --> MW[中间件特性: guard/telemetry/context_window/tool_sanitizer]
    MW -- 名称即协议 --> B
    B -- 配置: 链顺序 --> ORD[DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER]
    B -- 共享命名空间 --> TR[工具注册表特性]
    B -- 共享文件 --> AG[工作区 AGENTS.md 环境契约]
    B -- 白名单继承 --> SA[子智能体特性]
    B -- effective_ws 派生 --> BE[后端沙箱特性]
```

## 耦合的特性
- 对象：中间件实现集合（`[[repos/infra/submodules/深度智能体运行时/overview]]` 内 registry 的 `_BUILDERS`）。耦合点：`DeepAgentMiddlewareRegistry._BUILDERS` 为**类级可变字典**，注册发生在 import 期；构建时按 `order` 查表，缺失即 `KeyError`。因此「导入顺序」与「链位名」都是隐式契约。
- 对象：工具注册表（`ToolRegistryProtocol`）。耦合点：工具 `name` 与 `DEEPAGENTS_RESERVED_TOOL_NAMES`（`ls/read_file/write_file/edit_file/glob/grep/execute/task/write_todos`）共用同一命名空间，同名工具被静默剔除。
- 对象：子智能体特性。耦合点：未显式声明 `tools` 的子智能体自动继承 `SUBAGENT_INHERITED_READONLY_TOOLS`（`git__log/git__show_batch/git__status_diff/skill__read_doc/think__reflect_and_plan`）；若显式给出字符串列表，则按 `safe_tools` 名称解析，名字不存在被静默丢弃。
- 对象：后端沙箱。耦合点：`effective_ws = spec.workspace_root if backend_profile != "ephemeral" else None`，该派生值同时影响技能目录解析与 AGENTS.md 加载，二者必须一致（低置信度）。
- 对象：工作区文件系统。耦合点：`AGENTS.md` 在编译期一次性读取并渲染 `{{WORKSPACE_ROOT}}`/`{{OS_NAME}}`，运行时改动不生效。

## 耦合方式
- 共享状态（全局/单例）：中间件注册表为类属性，跨工作节点、跨请求共享，注册即全局可见；方向：中间件实现 → 运行时（单向注入）。
- 配置：`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER = ("guard","telemetry","context_window","tool_sanitizer")` 与 `spec.internal_subagents[].middleware_order` 共同决定洋葱层次；方向：配置 → 链装配。
- 协议级耦合：工具名字符串、子智能体 `name`（保留名 `general-purpose` 自动补齐）、`AgentMiddleware` 接口形状。
- 直接调用：runner → factory → subagents/registry 的单向装配链，无回调回灌。

## 解耦边界与注意
- 牵连点：新增/改名中间件链位必须同步修改 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 与所有 `middleware_order`，否则构建期抛 `KeyError`。
- 同步检查：新增工具须避开 `DEEPAGENTS_RESERVED_TOOL_NAMES`，否则被静默剔除只留 warning；调整 `SUBAGENT_INHERITED_READONLY_TOOLS` 会同时影响所有未声明工具的子智能体权限面。
- 同步检查：`build_worker` 硬编码主图 `max_rounds=55`、子图 `max_rounds=8`，与 `spec.recursion_limit`（默认 80）是两套上限，改一处须核对另一处不会提前截断。
- 隐式项：注册表无锁、无幂等保护，同名 `register` 会覆盖；多入口重复导入同一中间件模块时以最后一次注册为准。
- 外部知识缺失：中间件链「为何是这四个环、顺序是否可换」依赖设计文档，当前仅由常量顺序证据支撑（低置信度）。
