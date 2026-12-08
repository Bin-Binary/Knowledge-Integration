---
title: 工具与扩展接入 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - tools/registry.py:ToolProviderCatalog.discover()
  - tools/registry.py:ToolProviderCatalog.get_specs()
  - tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - tools/git_tools.py:_find_git_executable()
  - tools/git_tools.py:GitToolProvider._resolve_safe_path()
  - tools/think_tools.py:ThinkToolProvider._reflect_and_plan()
  - mcp/client_manager.py:McpClientManager._effective_mcps()
  - mcp/client_manager.py:McpClientManager._build_client_config()
  - mcp/client_manager.py:McpClientManager.startup()
  - mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - skills/catalog_loader.py:SkillCatalog._effective_skills()
  - skills/catalog_loader.py:SkillCatalog._scan_skills()
  - skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# 工具与扩展接入 特性耦合
> 属于 [[repos/infra/overview]] 的能力供给层，在仓级结构中的位置见 [[repos/infra/architecture]]。
> 本页描述「发现 → 注入 → 过滤 → 去重 → 装配」这条动态链路上各特性之间的强耦合点：任一环节的参数名、优先级或权限语义变更，都会跨 4~5 个文件产生连锁影响。静态结构见 [[repos/infra/submodules/工具与扩展接入/data-models]]，接口面见 [[repos/infra/submodules/工具与扩展接入/api-both]]。

## 耦合全景

```mermaid
graph LR
    Pkg["DEFAULT_TOOL_PACKAGES<br/>infra.tools / infra.skills / infra.mcp"] --> Disc["ToolProviderCatalog.discover<br/>walk_packages 导入"]
    Disc --> Spec["ToolProviderSpec<br/>priority / agents / enabled"]
    Spec --> Build["build_from_catalog<br/>按 __init__ 签名注入"]
    Build --> Agg["AggregatedToolRegistry<br/>priority 升序 + 同名去重"]
    Cfg["IntegrationManifest<br/>mcpServers / mcpBindings"] --> McpMgr["McpClientManager"]
    McpMgr --> McpProv["McpToolProvider"]
    McpProv --> Agg
    Cfg --> Cat["SkillCatalog<br/>global/agents 权限"]
    Cat --> Loader["DeepAgentSkillLoader<br/>目录虚拟化"]
    Agg --> Out["create_deep_agent(tools=...)"]
    Loader --> Out2["create_deep_agent(skills=...)"]
```

## 耦合点清单

| 耦合点 | 参与方 | 耦合机制 | 变更传导风险 | 来源 |
|---|---|---|---|---|
| 自注册 ↔ 包发现 | `register_provider` / `discover` | 装饰器写入 `_specs`，`discover` 递归导入才触发；`_` 前缀模块被显式跳过 | 新增 Provider 若放在 `_private.py` 或非默认包内，将静默不注册（无告警，仅表现为工具缺失） | code:tools/registry.py:ToolProviderCatalog.discover() |
| Provider 构造 ↔ 依赖注入 | `build_from_catalog` 与各 `__init__` | 以 `inspect.signature(__init__)` 的参数**名**精确匹配 `available_dependencies` | 形参改名（如 `mcp_manager` → `manager`）即导致注入失败；无默认值且未提供时直接 `RuntimeError` | code:tools/registry.py:AggregatedToolRegistry.build_from_catalog() |
| 参数名隔离 ↔ 权限过滤 | `ThinkToolProvider.__init__` 与业务 Provider | 思考工具刻意使用 `think_allowed_agents`，避免与全局 `allowed_agents` 同名被误注入 | 若统一参数名，思考工具会被业务白名单顺带裁剪，导致所有受限 Agent 失去反思能力 | code:tools/think_tools.py:ThinkToolProvider.__init__() |
| 优先级 ↔ 同名覆盖 | 所有 Provider | 聚合器按 priority 升序遍历，`if tool.name not in deduped_tools` 保留首个 | 两个内置 Provider 取同名工具时，低 priority（数值大）方静默失效，仅留下 debug 日志 | code:tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() |
| MCP 绑定 ↔ 权限裁剪 | `McpClientManager` 与 `McpToolProvider` | `_effective_mcps = global ∪ agents[name]`；再与 `mcpServers` 键集求交，未知名仅告警 | `mcpBindings` 引用未在 `mcpServers` 声明的 server 时工具为空且不报错 | code:mcp/client_manager.py:McpClientManager._effective_mcps() |
| MCP 传输 ↔ 配置字段 | `_build_client_config` | `transport` 决定读 `command/args/env` 还是 `url/headers/timeout`（毫秒→秒） | 切换 transport 而残留旧字段，会拼出不完整配置项；`timeout` 单位换算错误直接放大 1000 倍 | code:mcp/client_manager.py:McpClientManager._build_client_config() |
| MCP 拉取失败 ↔ 主流程可用性 | `startup` | 单 server 异常被 `try` 吞掉并 `pop` 缓存，仅记录 error | 语义是"降级跳过"，故障不可见于调用方，只能靠日志定位 | code:mcp/client_manager.py:McpClientManager.startup() |
| 技能权限 ↔ 通配符 | `SkillCatalog._effective_skills` | `"*"` 在 global 或 agent 配置中任一出现即放开全部已扫描技能 | 引入 `*` 后新增技能目录无需改配置，但也失去新增技能的权限闸门 | code:skills/catalog_loader.py:SkillCatalog._effective_skills() |
| 技能扫描 ↔ 目录布局 | `_scan_skills` 与 `_parse_frontmatter` | 仅识别 `<dir>/<child>/SKILL.md` 一层；frontmatter 必须有非空 `name` | 多级嵌套目录或缺少 `name` 的技能被 `continue` 跳过（仅 error 日志），且同名技能"后者覆盖前者" | code:skills/catalog_loader.py:SkillCatalog._scan_skills() |
| 技能目录 ↔ 虚拟路径根 | `DeepAgentSkillLoader` | 从每个 `meta.skill_dir.parent` 反推扫描根并去重，位于 `workspace_root` 内则转 `/xxx` | `workspace_root` 传错位时退回绝对路径，SkillsMiddleware 可能无法解析 | code:skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent() |
| Git 路径白名单 ↔ 虚拟根兼容 | `_resolve_safe_path` | Windows 下以 `/` 开头的路径被重挂到 `roots[0]`，其余先 `resolve()` 再 `relative_to` 校验 | 沙箱"虚拟根"语义与"绝对路径"语义并存，`roots` 顺序变化会改变解析结果 | code:tools/git_tools.py:GitToolProvider._resolve_safe_path() |
| Git 可执行文件发现 ↔ 运行环境 | `_find_git_executable` | 环境变量 → `which` → 平台专有目录（Windows 注册表 / Unix 常见 bin）三级回退 | 非登录 Shell 下 PATH 缺失时依赖回退列表，回退亦失败则使用裸 `"git"` 并在运行期报错 | code:tools/git_tools.py:_find_git_executable() |
| 工具副作用 ↔ 可观测性 | `think_tools` 与 `infra.observability` | 每次反思调用 `emit_component_status` 推送状态预览（截断 120 字符） | 反思频率与前端状态流耦合，过长 thought 被截断，可能丢失关键推理上下文 | code:tools/think_tools.py:ThinkToolProvider._reflect_and_plan() |

## 装配时序要点
1. 调用方先 `build_from_catalog(packages, **deps)`：一次完成发现 + 注入 + 实例化，返回聚合器。
2. MCP 需**先** `McpClientManager.startup()` 再构造 `McpToolProvider`，否则 `_mcp_manager` 为空、直接用空列表兜底。
3. 技能侧无实例化开销，`SkillCatalog` 构造即完成扫描；`DeepAgentSkillLoader` 只做路径格式转换，可重复调用。

## 耦合风险提示
- **静默降级集中区**：MCP 单服务失败、技能解析失败、优先级覆盖、未知名绑定——四类均只写日志不抛错，排障需以日志为准。
- **强异常集中区**：重复 `provider_id`、缺少必需依赖、`McpClientManager` 初始化失败、技能越权访问——直接抛业务异常中断装配。
- 与运行时的耦合方向单一（本模块不反向依赖编排层），改动可局部验证，见 [[repos/infra/submodules/deepagent运行时/overview]]。
