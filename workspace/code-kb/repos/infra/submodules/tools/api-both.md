---
title: tools 对外与内部接口清单
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - sources/infra/tools/registry.py:ToolProviderCatalog.discover()
  - sources/infra/tools/registry.py:ToolProviderCatalog.get_specs()
  - sources/infra/tools/registry.py:ToolProviderCatalog.reset()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - sources/infra/tools/git_tools.py:GitToolProvider.get_tools_for_agent()
  - sources/infra/tools/memory_tools.py:IsomorphicMemoryToolProvider.get_tools_for_agent()
  - sources/infra/tools/think_tools.py:ThinkToolProvider.get_tools_for_agent()
confidence: high
status: active
---

# tools 对外与内部接口清单
> 对外只有 **2 个类 5 个方法**：`ToolProviderCatalog`（注册/发现/查询/重置）与 `AggregatedToolRegistry`（建造/聚合）；其余全是 Provider 契约与工具入参 Schema。上游定义见 [[repos/infra/submodules/tools/overview]]。

## 1. 注册目录 `ToolProviderCatalog`（类级全局状态）

| 接口 | 签名 | 语义 | 证据 |
|---|---|---|---|
| 注册 | `register_provider(provider_id, priority=100, agents=None, enabled=True) -> Callable[[cls], cls]` | 装饰器，写入 `_specs[provider_id]`；`provider_id` 重复 → `ValueError` | `registry.py:ToolProviderCatalog.register_provider()` |
| 发现 | `discover(packages=DEFAULT_TOOL_PACKAGES) -> None` | 对每个包 `import_module`，再用 `pkgutil.walk_packages` 递归导入子模块，**跳过任一路径段以下划线开头的模块**；`_discovered_packages` 保证幂等 | `registry.py:ToolProviderCatalog.discover()` |
| 查询 | `get_specs() -> List[ToolProviderSpec]` | 过滤 `enabled=False` 后按 `priority` 升序 | `registry.py:ToolProviderCatalog.get_specs()` |
| 重置 | `reset() -> None` | 清空 `_specs` 与 `_discovered_packages`，**仅单元测试隔离用** | `registry.py:ToolProviderCatalog.reset()` |

`ToolProviderSpec`（frozen dataclass）：`provider_id` / `provider_cls` / `priority=100` / `agents: Optional[tuple]` / `enabled=True`。`agents=None` 表示不做目录级过滤，交由 Provider 内部自行过滤。

## 2. 聚合注册器 `AggregatedToolRegistry`（实现 `ToolRegistryProtocol`）

| 接口 | 签名 | 语义 | 证据 |
|---|---|---|---|
| 建造 | `build_from_catalog(packages=DEFAULT_TOOL_PACKAGES, **available_dependencies) -> AggregatedToolRegistry` | 先 `discover()`，再对每个 spec 用 `inspect.signature(provider_cls.__init__)` 按形参名注入；必填形参缺失 → `RuntimeError` | `registry.py:AggregatedToolRegistry.build_from_catalog()` |
| 聚合 | `async get_tools_for_agent(agent_name) -> list[BaseTool]` | 逐 Provider 过滤 `spec.agents`，`inspect.isawaitable(result)` 统一同步/异步；同名工具**先到先得**（已按 priority 升序） | `registry.py:AggregatedToolRegistry.get_tools_for_agent()` |

## 3. Provider 契约

```python
@runtime_checkable
class ToolProviderProtocol(Protocol):
    def get_tools_for_agent(self, agent_name: str) -> Union[List[BaseTool], Awaitable[List[BaseTool]]]: ...
```

## 4. 内置工具族（对外暴露的 tool name）

| Provider (`provider_id` / priority) | 工具名 | 关键入参 Schema |
|---|---|---|
| `git_tools` / 20 | `git__log`、`git__show_batch`、`git__status_diff`、`git__branch`、`git__checkout`、`git__clone`、`git__pull`、`git__add_commit`、`git__push` | `_GitLogInput`、`_GitShowBatchInput`、`_GitStatusDiffInput`、`_GitBranchInput`、`_GitCheckoutInput`、`_GitCloneInput`、`_GitPullInput`、`_GitAddCommitInput`、`_GitPushInput` |
| `isomorphic_memory_tools` / 15 | `memory__store_note`、`memory__search`、`memory__read_refs`、`memory__promote_to_wiki_candidate` | `_StoreNoteInput`、`_SearchMemoryInput`、`_ReadMemoryRefsInput`、`_PromoteCandidateInput` |
| `think_tools` / 10 | `think__plan_todos`（仅 `agent_name == "plan_governor"`）、`think__reflect_and_plan`（其余 Agent） | `GovernorPlanInput`（`schemas.plan.ExecutionPlan`）、`_ReflectAndPlanInput` |
| `mcp_tools` / 30 | 无固定工具名：**原样透出远端 MCP 服务声明的工具**（由 `langchain-mcp-adapters` 构造 `BaseTool`） | 远端服务自带 JSON Schema；本仓不改写名称与前缀 → [[repos/infra/submodules/MCP 工具集成/api-both]] |

### Provider 级过滤语义
- `GitToolProvider.__init__(allowed_roots, allowed_agents, require_approval_for_push=True)`：`allowed_agents` 非空时非白名单 Agent 返回 `[]`。
- `IsomorphicMemoryToolProvider.__init__(runtime_memory, memory_allowed_agents)`：`runtime_memory is None` 时**直接返回 `[]`**（工具不出现，而非报错）。
- `ThinkToolProvider.__init__(runtime_memory, think_allowed_agents)`：按 `agent_name` **二选一**分发规划台或微观思考工具。

## 5. 返回值契约
- 全部工具均为 `langchain_core.tools.StructuredTool.from_function(...)`，异步 Provider 走 `coroutine=`，同步走 `func=`。
- 业务失败**不抛异常而是返回字符串**（如 `"[GIT_ERROR] ..."` / `"参数错误: ..."` / `"[MEMORY_DISABLED] ..."`），仅 `PermissionError` 与参数校验在函数内被转成字符串上抛；`get_tools_for_agent` 层才可能抛异常。

## 关联
- 装配时序：[[repos/infra/submodules/tools/state-transition]]
- 优先级/安全耦合：[[repos/infra/submodules/tools/feature-coupling]]
- 常量与上限约束：[[repos/infra/submodules/tools/constrains]]
