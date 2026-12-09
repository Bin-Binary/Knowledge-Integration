---
title: tools 功能耦合点
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - sources/infra/tools/git_tools.py:GitToolProvider._resolve_safe_path()
  - sources/infra/tools/memory_tools.py:IsomorphicMemoryToolProvider.get_tools_for_agent()
  - sources/infra/tools/think_tools.py:ThinkToolProvider.get_tools_for_agent()
confidence: high
status: active
---

# tools 功能耦合点
> 五条耦合面：**优先级去重**、**构造器签名注入**、**包扫描隐式导入**、**记忆/规划协议桥接**、**Git 白名单安全边界**。上游定义见 [[repos/infra/submodules/tools/overview]]。

## 1. 优先级去重耦合（强，名字即契约）
- 生效顺序 = `sorted(spec.priority)` 升序（`think=10 < memory=15 < git=20 < 默认 100`）。
- `get_tools_for_agent` 用 `if tool.name not in deduped_tools` 实现**先到先得**：高优先级 Provider 先占位，低优先级同名工具仅 `logger.debug` 记录 shadow。
- **后果**：任何新 Provider 想覆盖 `git__push` 之类既有工具，只需声明更小的 `priority`；但工具名是**跨 Provider 的全局命名空间**，重名即静默覆盖，无编译期检查。

## 2. 构造器签名注入耦合（强，形参名=依赖键）
`build_from_catalog(**available_dependencies)` 以 `inspect.signature(provider_cls.__init__)` 的**参数名**匹配注入：
- 命中 → 注入；未命中且有默认值 → 用默认值；未命中且必填 → `RuntimeError("Missing required dependency ...")` 使整个装配失败。
- **后果**：`GitToolProvider(allowed_roots=...)`、`IsomorphicMemoryToolProvider(runtime_memory=...)`、`ThinkToolProvider(runtime_memory=...)` 的形参名成为**调用方必须遵守的约定**；重命名形参等于破坏装配（无向后兼容层）。

## 3. 包扫描隐式导入耦合（中，跨子模块）
`DEFAULT_TOOL_PACKAGES = ("infra.tools", "infra.skills", "infra.mcp")`：
- 触发 `infra.skills`、`infra.mcp` 的模块级 import（见 [[repos/infra/submodules/skills/feature-coupling]] 第 4 条）。
- `pkgutil.walk_packages` 会递归子包并跳过下划线开头段，因此新增文件**无需改注册表**即自动生效；反之，任何新模块的顶层 import 异常都会连带使工具装配失败。
- `_discovered_packages` 幂等集合 → 同一次进程内重复 `discover()` 不会重复导入，但**也不会重新扫描**新增模块。

## 4. 记忆与规划协议桥接（强，反向依赖为零）
- `memory__*` 全部转发至 `RuntimeMemoryProtocol`（`store_note` / `search` / `read_refs` / `promote_to_wiki_candidate`），`session_id` 由 `get_current_session_id() or get_current_trace_id() or "default_session"` 三级回退解析。
- `think__plan_todos` 在 `runtime_memory` 已装配时把 `reasoning_trace` 外置落盘（`topic="plan_governor_think"`），返回 `ref` 句柄；未装配则仅返回 `"Thought recorded."`。
- **后果**：`runtime_memory=None` 时记忆工具**静默消失**（返回 `[]`），而非降级为不可用工具——依赖缺失表现为"工具少了一组"，排查时需先看注入。

## 5. Git 白名单安全边界耦合（强，含平台分支）
`GitToolProvider._resolve_safe_path` 是所有 `git__*` 的唯一入口守卫：
- Windows：以 `/` 或 `\` 开头（且非 `//`）的路径被解释为**沙箱虚拟根**，拼接 `self._roots[0] / clean.lstrip("/\\")`；其他平台按普通路径处理。
- 非绝对路径 → 拼 `self._roots[0]`；最终 `resolve()` 后必须 `relative_to` 至少一个白名单 root，否则 `PermissionError("[SECURITY] 拒绝越权路径访问")`。
- `_roots` 来自 `allowed_roots`（默认 `[Path.cwd()]`），空值回退 `Path.cwd().resolve()`。
- **后果**：`allowed_roots` 直接决定工具能力面；把 root 设成盘符根等于取消沙箱。

## 6. 平台与运行环境耦合
- `_find_git_executable`：`GIT_EXECUTABLE`/`GIT_BIN` 环境变量 → `shutil.which` → Windows 注册表 `SOFTWARE\GitForWindows` 与 `ProgramFiles*`/`LocalAppData` 候选 → Unix 标准 bin 目录 → 兜底字面量 `"git"`（此时失败延后到首次调用，返回 `[GIT_ERROR]`）。
- `_run_git` 注入 `GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、`GIT_ASKPASS=""`、`SSH_ASKPASS=""` 并把 git 目录前置进 `PATH`，避免无免密凭据时挂死。

## 耦合矩阵
| 耦合对象 | 方向 | 强度 | 风险 |
|---|---|---|---|
| Provider `__init__` 形参名 | 入（框架约定） | 强 | 改名即装配失败 |
| 工具名（`git__*` 等） | 内部全局命名空间 | 强 | 重名静默覆盖 |
| `infra.skills` / `infra.mcp` 包 | 出（扫描导入） | 中 | 导入异常拖垮装配 |
| `RuntimeMemoryProtocol` | 出 | 强 | 未装配 → 工具静默缺失 |
| 宿主 git 二进制与网络 | 外部 | 强 | 超时/凭据 → `[GIT_ERROR]` |
| `infra.observability` | 出 | 弱 | 状态上报失败不影响工具返回 |

## 关联
- 工具清单与 Schema：[[repos/infra/submodules/tools/api-both]]
- 装配时序：[[repos/infra/submodules/tools/state-transition]]
- 常量与硬上限：[[repos/infra/submodules/tools/constrains]]
