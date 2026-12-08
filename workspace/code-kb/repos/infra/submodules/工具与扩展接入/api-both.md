---
title: 工具与扩展接入 双向接口面
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - tools/registry.py:ToolProviderProtocol.get_tools_for_agent()
  - tools/registry.py:ToolProviderCatalog.register_provider()
  - tools/registry.py:ToolProviderCatalog.discover()
  - tools/registry.py:ToolProviderCatalog.get_specs()
  - tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - tools/git_tools.py:GitToolProvider.get_tools_for_agent()
  - tools/think_tools.py:ThinkToolProvider.get_tools_for_agent()
  - mcp/client_manager.py:McpClientManager.startup()
  - mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - skills/catalog_loader.py:SkillCatalog.get_skill_instruction()
  - skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# 工具与扩展接入 双向接口面
> 归属 [[repos/infra/overview]] 的能力接入层，仓级分层见 [[repos/infra/architecture]]。
> 本页分两侧：**对外**是直接暴露给 LLM/Agent 的工具名与参数契约（模型可见面）；**对内**是给框架、其他 infra 模块使用的扩展点与协议实现（代码可见面）。二者共用同一注册链路，见 [[repos/infra/submodules/工具与扩展接入/feature-coupling]]。

## 对外接口（Agent / LLM 可见工具面）

### Git 工具集（provider_id=`git_tools`，priority=20）
| 工具名 | 关键入参 | 行为要点 | 来源 |
|---|---|---|---|
| `git__log` | repo_path, limit(1~100), since, until, path_filter | 只读历史，`--pretty` 固定 `%H \| %ad \| %an \| %s` | code:tools/git_tools.py:_git_log() |
| `git__show_batch` | repo_path, commits[], output_dir, max_chars_per_commit(500~20000) | 支持一次 10~30 个 commit；给定 output_dir 时落盘 `<hash>.md` | code:tools/git_tools.py:_git_show_batch() |
| `git__status_diff` | repo_path, staged | 拼接 status + diff，diff 截断至 12000 字符 | code:tools/git_tools.py:_git_status_diff() |
| `git__branch` | repo_path, include_remote, fetch_first | 可选先 `fetch --prune` | code:tools/git_tools.py:_git_branch() |
| `git__checkout` | repo_path, branch, create, fetch_first | 自动剥离 `origin/` 前缀；返回当前分支与最新提交 | code:tools/git_tools.py:_git_checkout() |
| `git__clone` | repo_url, target_dir, branch, depth | 目标目录非空即取消；父目录自动创建 | code:tools/git_tools.py:_git_clone() |
| `git__pull` | repo_path, remote(默认 origin), branch | 远端超时 120s | code:tools/git_tools.py:_git_pull() |
| `git__add_commit` | repo_path, message, paths[] | `add --` 后 `commit -m` 一步完成 | code:tools/git_tools.py:_git_add_commit() |
| `git__push` | repo_path, remote, branch | `metadata.requires_approval` 由构造参数控制 | code:tools/git_tools.py:_git_push() |

### 反思工具（provider_id=`think_tools`，priority=10）
| 工具名 | 关键入参 | 行为要点 | 来源 |
|---|---|---|---|
| `think__reflect_and_plan` | thought, current_status, next_actions[1~3] | 无外部副作用；仅 `emit_component_status` 打点并回写固定提示串 | code:tools/think_tools.py:ThinkToolProvider._reflect_and_plan() |

### MCP 透传工具（provider_id=`mcp_tools`，priority=30）
| 能力 | 说明 | 来源 |
|---|---|---|
| 动态工具集合 | 工具名与入参完全由远端 MCP 服务定义，本仓不重写 schema | code:mcp/client_manager.py:McpClientManager.startup() |
| 权限过滤 | 按 `global_mcps ∪ agents[agent_name]` 选择 server 后拼接工具 | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() |

## 对内接口（框架 / 模块间扩展点）

### 扩展注册面
| 接口 | 签名要点 | 用途 | 来源 |
|---|---|---|---|
| 注册装饰器 | `register_provider(provider_id, priority=100, agents=None, enabled=True)` | 类级自注册，重复 id 抛 `ValueError` | code:tools/registry.py:ToolProviderCatalog.register_provider() |
| 包发现 | `discover(packages=DEFAULT_TOOL_PACKAGES)` | 递归 `walk_packages` 导入触发注册，跳过 `_` 前缀模块 | code:tools/registry.py:ToolProviderCatalog.discover() |
| 规范查询 | `get_specs() -> list[ToolProviderSpec]` | 按 priority 升序返回启用项 | code:tools/registry.py:ToolProviderCatalog.get_specs() |
| 测试隔离 | `reset()` | 清空 specs 与已发现包集合 | code:tools/registry.py:ToolProviderCatalog.reset() |

### 契约实现面
| 契约 | 实现 | 语义 | 来源 |
|---|---|---|---|
| `ToolProviderProtocol` | 各 ToolProvider | `get_tools_for_agent(agent_name)` 返回 `list[BaseTool]` 或其 awaitable | code:tools/registry.py:ToolProviderProtocol |
| `ToolRegistryProtocol` | `AggregatedToolRegistry` | `build_from_catalog(packages, **deps)` 按 `__init__` 签名注入；`get_tools_for_agent` 聚合去重 | code:tools/registry.py:AggregatedToolRegistry.build_from_catalog() |
| `SkillCatalogProtocol` | `SkillCatalog` | `list_skills_for_agent()` 返回 `SkillMetadata`；`get_skill_instruction()` 返回正文 | code:skills/catalog_loader.py:SkillCatalog.list_skills_for_agent() |

### 装配与桥接面
| 接口 | 入参 / 返回 | 用途 | 来源 |
|---|---|---|---|
| `McpClientManager.__init__(manifest)` | 从 `IntegrationManifest` 抽取 `mcpServers`、`mcpBindings` | 连接池初始化 | code:mcp/client_manager.py:McpClientManager.__init__() |
| `McpClientManager.startup()` / `shutdown()` | 异步 | 建连 + 拉取工具；释放缓存 | code:mcp/client_manager.py:McpClientManager.startup() |
| `get_all_tools_unfiltered()` | `list[BaseTool]` | 调试用全量视图 | code:mcp/client_manager.py:McpClientManager.get_all_tools_unfiltered() |
| `DeepAgentSkillLoader.get_skill_dirs_for_agent()` | agent_name, extra_dirs, workspace_root → `list[str]` | 输出 POSIX 目录（优先虚拟根相对路径）供 SkillsMiddleware 扫描 | code:skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent() |
| `ThinkToolProvider.__init__(think_allowed_agents)` | 独立参数名 | 避免被业务工具 `allowed_agents` 误拦截 | code:tools/think_tools.py:ThinkToolProvider.__init__() |

## 接口契约要点
- 所有 Provider 的过滤统一走 `get_tools_for_agent(agent_name)`，调用方不得直接访问 Provider 内部字段。
- 异步与同步 Provider 混用是合法的：聚合器用 `inspect.isawaitable` 判定，不要求实现方统一风格。
- 上层（[[repos/infra/submodules/deepagent运行时/overview]]）只消费 `list[BaseTool]` 与目录字符串，不感知 provider_id。
