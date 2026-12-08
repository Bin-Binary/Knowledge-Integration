---
title: 工具与扩展注册 - 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - infra/tools/registry.py:ToolProviderCatalog.discover()
  - infra/tools/git_tools.py:GitToolProvider.__init__()
  - infra/mcp/tool_provider.py:McpToolProvider.__init__()
  - infra/mcp/client_manager.py:McpClientManager.startup()
  - infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# 特性耦合：工具与扩展注册

> 注册表本身几乎无状态，但通过「模块导入副作用 + 依赖注入形参名 + 工具命名空间」三条隐式通道与 Agent 构建、MCP 集成、技能加载、可观测性紧密耦合。

## 耦合关系图
```mermaid
flowchart LR
    subgraph REG[工具与扩展注册]
      CAT[ToolProviderCatalog]
      AGG[AggregatedToolRegistry]
    end
    GIT[git_tools] -- 导入即注册 --> CAT
    THINK[think_tools] -- 导入即注册 --> CAT
    MCPP[mcp tool_provider] -- 导入即注册 --> CAT
    CAT -- 类级共享 _specs --> AGG
    BUILD[Agent 构建 / 主干流程] -- build_from_catalog deps --> AGG
    BUILD -- 持有实例 --> MCM[McpClientManager]
    MCM -- 作为 mcp_manager 注入 --> AGG
    AGG -- 工具名命名空间 --> AGENT[Agent 运行期]
    SK[SkillCatalog] -- SkillMetadata.skill_dir --> DSL[DeepAgentSkillLoader]
    OBS[infra.observability] -- emit_component_status --> THINK
```

## 耦合的特性

- **Agent 构建流程**（[[repos/infra/flows/工具聚合与注册发现/主干流程]]）
  - 耦合点：`build_from_catalog(**available_dependencies)` 的关键字名必须与各 provider `__init__` 形参名严格一致（如 `mcp_manager`），且 registry 自身也是可注入参数。
  - 影响：构建顺序被固定——必须先在 `startup()` 完成 MCP 会话发现，再 `build_from_catalog`，否则 MCP provider 拿到空池。
- **MCP 外部集成**（[[repos/infra/submodules/工具与扩展注册/overview]]）
  - 耦合点：`McpToolProvider` 仅透传 `McpClientManager.get_tools_for_agent`；MCP 工具名由远端 server 决定，不可预测，故必须服从注册表的同名裁决。
  - 时序：`MultiServerMCPClient` 的 `startup` / `shutdown` 生命周期由外部流程驱动，provider 不负责连接。
- **技能加载**（[[repos/infra/submodules/工具与扩展注册/overview]]）
  - 耦合点：`DeepAgentSkillLoader` 复用 `SkillCatalog.list_skills_for_agent` 的权限结果，并约定 `SkillMetadata.skill_dir` 的**父目录**即 SkillsMiddleware 扫描根；该目录层级是隐式协议。
  - 协议级耦合：技能根目录必须落在 `workspace_root` 内才能转成 `/skills` 虚拟路径，与工作区虚拟路径映射约定强绑定。
- **可观测性**
  - 耦合点：`ThinkToolProvider` 调用 `infra.observability.emit_component_status` 做状态回显，仅副作用，不改变返回值。
- **框架保留工具命名空间**（低置信度）
  - 耦合点：`DEEPAGENTS_RESERVED_TOOL_NAMES` 是注册表与 DeepAgents 框架之间的命名边界，未见强制校验代码，靠约定遵守。

## 耦合方式

- **模块导入副作用（静态初始化顺序）**：`register_provider` 在装饰器执行时写入**类级** `_specs`。`infra.tools.__init__` 显式 import `git_tools` / `think_tools` / `registry`，故只要导入 `infra.tools` 包就已注册；`discover` 的 `walk_packages` 只是补齐未被 `__init__` 覆盖的子模块。方向：模块加载顺序 → 注册结果。
- **共享全局状态**：`ToolProviderCatalog._specs` / `_discovered_packages` 为进程内单例，所有测试与运行期实例共享；`reset()` 是唯一的隔离手段。
- **依赖注入（形参名协议）**：`inspect.signature` 匹配形参名注入，`self` 之外的必填参数缺失即启动失败——provider 与装配点之间是弱类型字符串契约。
- **工具名命名空间（协议级）**：以 `tool.name` 作为跨 provider 的唯一键，`先到先得 + priority 升序` 决定胜出者。
- **目录层级协议**：`<skills_root>/<skill_name>/SKILL.md` 结构 + `scripts/` 子目录存在性判断。

## 解耦边界与注意

| 改动 | 牵连点 | 必须同步检查 |
|---|---|---|
| 重命名 provider `__init__` 形参 | `build_from_catalog` 调用点 | 否则必填依赖缺失抛 `RuntimeError`，或静默注入不到（有默认值时） |
| 新增 provider 模块 | 包内位置 + 文件名 | 文件名/子包相对路径以下划线开头会被 `discover` 跳过；`provider_id` 不可与现有重复 |
| 调整 `priority` | 同名工具归属 | priority 数值越小越优先，`git_tools=20 < mcp_tools=30`，调大即让位给 MCP 同名工具 |
| 新增/改名工具 | Agent 提示词、工具调用点 | 工具名是对 Agent 的稳定契约；同时确认不与 `DEEPAGENTS_RESERVED_TOOL_NAMES` 冲突 |
| 修改 `SkillMetadata.skill_dir` 语义 | `DeepAgentSkillLoader` 的 `parent` 推导 | 层级约定破坏后 Skill 不再被 DeepAgents 扫描到 |
| 调整 MCP 启停顺序 | `mcp_tools` provider 的工具集 | 先 `startup` 后装配，否则出现「工具静默为空」而非报错 |
| 单测中反复构建 registry | 全局 `_specs` | 需调 `ToolProviderCatalog.reset()` 隔离，避免残留注册污染 |
