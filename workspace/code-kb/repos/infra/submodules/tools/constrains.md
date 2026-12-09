---
title: tools 约束与失败模式
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/git_tools.py:_find_git_executable()
  - sources/infra/tools/git_tools.py:GitToolProvider._run_git()
  - sources/infra/tools/git_tools.py:GitToolProvider._resolve_safe_path()
  - sources/infra/tools/git_tools.py:_GitLogInput
  - sources/infra/tools/git_tools.py:_GitShowBatchInput
  - sources/infra/tools/memory_tools.py:_SearchMemoryInput
confidence: high
status: active
---

# tools 约束与失败模式
> 修改工具层前必须遵守的硬约束：注册期 3 条、装配期 2 条、运行期常量 8 组。上游定义见 [[repos/infra/submodules/tools/overview]]。

## 注册/发现期约束

| # | 约束 | 强制方式 | 证据 |
|---|---|---|---|
| C1 | `provider_id` 全局唯一 | 重复即 `ValueError("Duplicate tool provider_id registered")` | `registry.py:ToolProviderCatalog.register_provider()` |
| C2 | Provider 类必须能被模块级 import 才注册 | 装饰器在 import 时执行；下划线开头模块段被跳过 | `registry.py:ToolProviderCatalog.discover()` |
| C3 | `discover()` 以**包名**为单位幂等，不会重扫新增模块 | `_discovered_packages` 集合 | 同上 |

## 装配期约束

| # | 约束 | 强制方式 | 证据 |
|---|---|---|---|
| C4 | `__init__` 所有**无默认值**形参必须能从 `available_dependencies` 按名注入 | `inspect.signature` 遍历 + `RuntimeError("Missing required dependency ...")` | `registry.py:AggregatedToolRegistry.build_from_catalog()` |
| C5 | Provider 返回须为 `List[BaseTool]` 或可等待对象 | `inspect.isawaitable(result)` 后才 `await` | `registry.py:AggregatedToolRegistry.get_tools_for_agent()` |

## 运行期硬常量（改这些等于改行为契约）

| 常量 | 值 | 作用 |
|---|---|---|
| `_LOCAL_GIT_TIMEOUT_SEC` | 30.0 | 本地 git 子命令超时，超时抛 `RuntimeError`（含强制终止提示） |
| `_REMOTE_GIT_TIMEOUT_SEC` | 120.0 | `fetch`/`pull`/`clone`/`push` 等远程操作超时 |
| `_DEFAULT_LOG_LIMIT` / `_MAX_LOG_LIMIT` | 20 / 100 | `git__log.limit` Pydantic `ge=1, le=100` |
| `_DEFAULT_SHOW_MAX_CHARS` / `_MAX_SHOW_CHARS_LIMIT` | 4000 / 20000 | `git__show_batch.max_chars_per_commit`（`ge=500, le=20000`）；**写文件时保留完整内容** |
| `_MAX_DIFF_OUTPUT_CHARS` | 12000 | `git__status_diff` 的 diff 截断阈值（附加截断说明） |
| `_DEFAULT_REMOTE_NAME` | `"origin"` | `pull`/`push` 默认 remote |
| `_REQUIRE_APPROVAL_FOR_PUSH` | `True` | `git__push` 的 `metadata={"requires_approval": True}` |
| `memory__search.top_k` | 1..20（默认 6） | `_SearchMemoryInput` 边界 |
| `_MAX_STATUS_PREVIEW_CHARS` | 120 | `think__reflect_and_plan` 状态预览截断（纯展示） |

## 失败模式

| 失败模式 | 触发 | 表现 | 可观测性 |
|---|---|---|---|
| F1 Provider 重名注册 | 两个类用同一 `provider_id` | **进程启动期** `ValueError` | 异常栈 |
| F2 依赖缺失 | Provider 必填形参未注入（如忘了传 `runtime_memory`） | 整个 `build_from_catalog` 抛 `RuntimeError`，**所有工具不可用** | 异常栈 |
| F3 工具静默缺失 | `runtime_memory is None` 或 `agent_name` 不在白名单 | 该 Provider 返回 `[]`，工具列表变短 | 无日志 |
| F4 同名工具被覆盖 | 两个 Provider 注册同名 `BaseTool` | 低优先级被 shadow，仅 `logger.debug` | **弱可观测**，需开 DEBUG |
| F5 越权路径 | `repo_path`/`output_dir`/`target_dir` 落在 `allowed_roots` 之外 | 返回字符串 `[SECURITY] 拒绝越权路径访问: '...'`（**不是异常**） | 工具返回值 |
| F6 git 不可用 | `_find_git_executable` 兜底 `"git"` 且 PATH 中无 git | 首次调用返回 `[GIT_ERROR] ...`；定位失败仅 `logger.warning` | 返回值 + warning |
| F7 git 需要凭据/交互 | 远程仓库无免密凭据 | 因 `GIT_TERMINAL_PROMPT=0` 等注入**不会挂起**，直接失败返回 `[GIT_ERROR]` | 返回值 |
| F8 超时 | 网络慢于 120s（远程）或本地操作慢于 30s | `RuntimeError("Git 命令执行超时 ...")` → 被 `_exec` 捕获转 `[GIT_ERROR]` | 返回值 |
| F9 clone 目标非空 | `dest.exists() and any(dest.iterdir())` | 直接返回 `克隆取消: 目标目录 ... 已存在且非空。`，不执行 git | 返回值 |

## 语义陷阱（改代码前必读）
- **异常策略不统一**：`PermissionError`/参数错误在工具内被转成**字符串**返回，而 `build_from_catalog` 的注入失败是**真异常**；上层若只 catch 异常会漏掉 `[GIT_ERROR]`/`[SECURITY]` 前缀的字符串。
- **`allowed_roots` 默认 `Path.cwd()`**：随进程启动目录变化，测试与产线行为可能不同；空列表/空串会回退 cwd，不会报错。
- **Windows 虚拟根路径特例**：仅 win32 且以单 `/` 或 `\` 开头才映射到 `_roots[0]`；`//` 开头的 UNC 路径不被映射（置信度：高，依据代码分支）。
- **`git__checkout` 自动剥 `origin/` 前缀**且默认 `fetch_first=True`；`create=True` 时忽略 `fetch_first`。
- **`git__show_batch` 与 `git__log` 的截断规则不同**：前者落盘不截断、返回摘要；后者无截断，仅 `limit` 控量。
- **`reset()` 会清空全局 `_specs`**：生产代码严禁调用，否则工具永久消失（无自动重注册）。

## 关联
- 工具清单与 Schema：[[repos/infra/submodules/tools/api-both]]
- 装配时序与终态：[[repos/infra/submodules/tools/state-transition]]
- 优先级与安全耦合：[[repos/infra/submodules/tools/feature-coupling]]
