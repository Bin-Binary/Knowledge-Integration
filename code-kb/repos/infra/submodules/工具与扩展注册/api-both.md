---
title: 工具与扩展注册 - 接口清单
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - infra/tools/registry.py:ToolProviderCatalog.discover()
  - infra/tools/registry.py:ToolProviderCatalog.get_specs()
  - infra/tools/registry.py:ToolProviderCatalog.reset()
  - infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - infra/tools/git_tools.py:GitToolProvider.get_tools_for_agent()
  - infra/tools/think_tools.py:ThinkToolProvider.get_tools_for_agent()
  - infra/mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - infra/skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# 接口清单：工具与扩展注册

## 1. 契约类型

| 名称 | 形式 | 说明 |
|---|---|---|
| `ToolProviderProtocol` | `runtime_checkable Protocol` | `get_tools_for_agent(agent_name) -> list[BaseTool] \| Awaitable[...]`，同步异步皆可 |
| `ToolRegistryProtocol` | 外部协议（`protocols.integration`） | `AggregatedToolRegistry` 实现，Agent 侧只依赖该协议 |
| `ToolProviderSpec` | `frozen dataclass` | `provider_id / provider_cls / priority=100 / agents=None / enabled=True` |
| `SkillCatalogProtocol` | 外部协议 | `SkillCatalog` 实现，`DeepAgentSkillLoader` 消费 |

## 2. 注册表 API（`ToolProviderCatalog`，类方法）

| 签名 | 行为 | 约束 |
|---|---|---|
| `register_provider(provider_id, priority=100, agents=None, enabled=True) -> decorator` | 登记 provider 类并原样返回 | `provider_id` 重复 → `ValueError` |
| `discover(packages=DEFAULT_TOOL_PACKAGES) -> None` | `importlib` 导入包并 `pkgutil.walk_packages` 递归其子包 | 已发现包跳过；相对路径任一段以 `_` 开头的模块不导入 |
| `get_specs() -> list[ToolProviderSpec]` | 过滤 `enabled` 后按 `priority` 升序 | 顺序即裁决顺序 |
| `reset() -> None` | 清空 `_specs` 与 `_discovered_packages` | 仅测试隔离用 |

`DEFAULT_TOOL_PACKAGES = ("infra.tools", "infra.skills", "infra.mcp")`。

## 3. 聚合器 API（`AggregatedToolRegistry`）

| 签名 | 行为 |
|---|---|
| `build_from_catalog(packages=DEFAULT_TOOL_PACKAGES, **available_dependencies)` | 先 `discover`，再对每个 spec 用 `inspect.signature(provider_cls.__init__)` 匹配形参名注入；无默认值且未提供 → `RuntimeError` |
| `get_tools_for_agent(agent_name) -> list[BaseTool]`（async） | 跳过 `spec.agents` 不含该 Agent 的 provider；逐个取工具，`await` 可等待结果；`tool.name` 首次出现者保留，后续同名被遮蔽并记 debug 日志 |
| `__init__(providers: list[tuple[ToolProviderSpec, ToolProviderProtocol]])` | 直接注入已实例化 provider 列表（便于测试） |

## 4. 内置 provider

### `GitToolProvider`（`provider_id="git_tools"`, priority=20）
`__init__(allowed_roots=None, allowed_agents=None, require_approval_for_push=True)`；`allowed_roots` 缺省取 `Path.cwd()`。工具集（均 `StructuredTool` + pydantic `args_schema`）：

| 工具名 | 入参要点 | 性质 |
|---|---|---|
| `git__log` | `repo_path, limit(1~100), since, until, path_filter` | 只读 |
| `git__show_batch` | `repo_path, commits[], output_dir?, max_chars_per_commit(500~20000)` | 只读（可写导出文件） |
| `git__status_diff` | `repo_path, staged` | 只读 |
| `git__branch` | `repo_path, include_remote, fetch_first` | 只读 |
| `git__checkout` | `repo_path, branch, create, fetch_first` | 变更工作区 |
| `git__clone` | `repo_url, target_dir, branch?, depth?` | 变更磁盘 |
| `git__pull` | `repo_path, remote, branch?` | 变更工作区 |
| `git__add_commit` | `repo_path, message, paths?` | 变更仓库 |
| `git__push` | `repo_path, remote, branch?` | 高危，`metadata.requires_approval` 受 `require_approval_for_push` 控制 |

### `ThinkToolProvider`（`provider_id="think_tools"`, priority=10）
`__init__(think_allowed_agents=None)`；输出单个 `think__reflect_and_plan`（同步 `func`），入参 `thought / current_status / next_actions[]`，副作用仅为 `emit_component_status` 状态回显。参数名为 `think_allowed_agents` 以免被全局 `allowed_agents` 误拦截。

### `McpToolProvider`（`provider_id="mcp_tools"`, priority=30）
`__init__(mcp_manager: McpClientManager | None)`；`async get_tools_for_agent` 直接委托 `mcp_manager.get_tools_for_agent`，manager 为 `None` 时返回 `[]`（降级不报错）。

## 5. 技能侧 API

| 类 | 方法 | 说明 |
|---|---|---|
| `SkillCatalog` | `list_skills_for_agent(agent_name) -> list[SkillMetadata]` | 权限过滤后的技能元信息 |
| `SkillCatalog` | `get_skill_instruction(agent_name, skill_name) -> str` | 未授权 → `_SkillAccessDeniedError`；正文缺失 → `_SkillParseError` |
| `SkillCatalog` | `all_skill_names`（property） | 调试用全量名集合 |
| `DeepAgentSkillLoader` | `get_skill_dirs_for_agent(agent_name, *, extra_dirs=(), workspace_root=None)` | 返回去重后的技能根目录（POSIX），位于 `workspace_root` 内则转为 `/skills` 形式虚拟路径 |

## 6. 调用侧约定
- 调用方只持有 `ToolRegistryProtocol`，不得感知具体 provider；
- 依赖注入键 = `__init__` 形参名，改形参名即等于改装配契约；
- 工具名（`git__*` / `think__*` / MCP 原名）是对 Agent 的稳定契约，改名等同破坏契约。
