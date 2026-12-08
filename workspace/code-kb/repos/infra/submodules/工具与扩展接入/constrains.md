---
title: 工具与扩展接入 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - tools/registry.py:ToolProviderCatalog.register_provider()
  - tools/registry.py:ToolProviderCatalog.discover()
  - tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - tools/git_tools.py:GitToolProvider._resolve_safe_path()
  - tools/git_tools.py:GitToolProvider._run_git()
  - tools/git_tools.py:GitToolProvider.get_tools_for_agent()
  - mcp/client_manager.py:McpClientManager.startup()
  - mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - skills/catalog_loader.py:_parse_frontmatter()
  - skills/catalog_loader.py:SkillCatalog.get_skill_instruction()
  - skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# infra 工具与扩展接入 设计约束与规格
> 最不可违反的底线：**任何 Provider 都不得绕过 `get_tools_for_agent(agent_name)` 这一唯一权限出口，任何文件路径都不得越过 Git 工具白名单根目录**。约束覆盖插件注册、依赖注入、MCP 接入、技能加载与高危 Git 操作五个方面；上游边界见 [[repos/infra/overview]]、[[repos/infra/architecture]]。

## 设计原则与约束缘由
- **自注册优于中心化清单**：能力方自带 `@register_provider`，新增工具不改调度核心（低置信度，依据装饰器设计推断）。
- **签名即契约**：依赖通过 `__init__` 形参名注入，避免全局单例与隐式 import 循环。
- **默认拒绝 + 显式放行**：权限裁剪（agents / mcpBindings / skills.global）与路径白名单均为"未声明即不可用"。
- **故障隔离优先于强一致**：单个 MCP 服务或单个技能包异常不得阻断主服务启动。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 4 |
| 功能特性约束 | [[#2. 功能特性约束]] | 5 |
| 业务规则约束 | [[#3. 业务规则约束]] | 4 |
| 规格约束 | [[#4. 规格约束]] | 8 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |
| 安全约束 | [[#6. 安全约束]] | 4 |
| 版本限定约束 | [[#7. 版本限定约束]] | 2 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅支持已注册 Provider 的工具 | 未通过装饰器注册的类型无法被聚合器发现，也不接受运行期手工注册 | code:tools/registry.py:ToolProviderCatalog.discover() | [[repos/infra/submodules/工具与扩展接入/api-both]] |
| 场景支持 | MCP 需额外依赖 | 未安装 `langchain-mcp-adapters` 时启用 MCP 会抛 `ImportError` 并提示 pip 安装 | code:mcp/client_manager.py:McpClientManager.startup() | — |
| 可配置参数 | `priority` 数值越小越优先 | 默认 100；内置工具实际取值 10(think) / 20(git) / 30(mcp) | code:tools/registry.py:ToolProviderSpec | — |
| 接口规格 | `agents=None` 表示不限制 | 传空序列则等价于"全部拒绝"，语义差异须由调用方明确 | code:tools/registry.py:ToolProviderSpec | — |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 初始化恢复 | 发现先于注入 | 必须先 `ToolProviderCatalog.discover()` 填充 `_specs`，`build_from_catalog` 才有候选 | Provider 集合为空，Agent 无任何工具 | code:tools/registry.py:AggregatedToolRegistry.build_from_catalog() | — |
| 特性开关 | `enabled=False` 为软关闭 | `get_specs()` 直接过滤，实例不会创建 | 配置里看似存在但永不生效 | code:tools/registry.py:ToolProviderCatalog.get_specs() | — |
| 特性开关 | MCP `enabled` 逐服务生效 | `_build_client_config` 跳过 `enabled=false`；全部跳过则 `startup` 直接返回 | 关闭全部服务时不建 client，`_all_tools` 为空 | code:mcp/client_manager.py:McpClientManager._build_client_config() | — |
| 兼容性 | 同步/异步 Provider 共存 | 聚合器 `isawaitable` 判定，不强制统一返回类型 | 若聚合器假定异步，同步实现将 `await` 非 awaitable 而报错 | code:tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() | — |
| 回退策略 | Git 可执行文件三级回退 | ENV(`GIT_EXECUTABLE`/`GIT_BIN`) → `which` → 平台目录 → 裸 `git` | 回退失败在命令执行期才暴露，错误延后 | code:tools/git_tools.py:_find_git_executable() | — |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | `provider_id` 全局唯一 | 重复注册立即 `raise ValueError("Duplicate tool provider_id ...")` | 后注册者无法生效，且启动期中断 | code:tools/registry.py:ToolProviderCatalog.register_provider() | — |
| 业务逻辑 | 必需依赖不得缺失 | `__init__` 中无默认值且不在 `available_dependencies` 的形参触发 `RuntimeError` | 整个注册流程中断，所有工具不可用 | code:tools/registry.py:AggregatedToolRegistry.build_from_catalog() | — |
| 业务逻辑 | 同名工具「先到先得」 | 按 priority 升序首次出现即保留，后续同名仅记 debug | 覆盖行为静默，无法通过返回值感知 | code:tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() | [[repos/infra/submodules/工具与扩展接入/feature-coupling]] |
| 可靠性 | 单 MCP 服务失败降级跳过 | 拉取异常时 `_all_tools.pop(server_id)`，不影响其余服务 | 该服务工具永久缺失直至重启，需查日志 | code:mcp/client_manager.py:McpClientManager.startup() | — |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `_DEFAULT_LOG_LIMIT` | 20 | 运行时可配（入参） | 超出 `_MAX_LOG_LIMIT` 由 pydantic `le` 拒绝 | code:tools/git_tools.py | — | — |
| 容量 | `_MAX_LOG_LIMIT` | 100 | 编译期固定 | 校验失败返回 schema 错误 | code:tools/git_tools.py | — | — |
| 容量 | `_DEFAULT_SHOW_MAX_CHARS` | 4000 | 运行时可配 | 超长截断并附 `[已截断]` | code:tools/git_tools.py | — | — |
| 容量 | `_MAX_SHOW_CHARS_LIMIT` | 20000 | 编译期固定 | `le` 校验拒绝 | code:tools/git_tools.py | — | — |
| 容量 | `_MAX_DIFF_OUTPUT_CHARS` | 12000 | 编译期固定 | 截断并插入说明文本 | code:tools/git_tools.py | — | — |
| 性能 | 本地/远端 Git 超时 | 30s / 120s | 编译期固定 | `TimeoutExpired` 转 `RuntimeError` 强制终止 | code:tools/git_tools.py:GitToolProvider._run_git() | — | — |
| 容量 | 思考状态预览截断 | 120 字符 | 编译期固定 | 超出以 `...` 结尾 | code:tools/think_tools.py | — | — |
| 容量 | 单次 `commits` 建议批量 | 10~30 个 | 运行时可配 | 无硬校验，仅文档建议 | code:tools/git_tools.py:_GitShowBatchInput | — | — |

## 5. 硬件约束
| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
| 板型能力 | 全平台 Git 定位 | Windows 走注册表 `SOFTWARE\GitForWindows` 与 Program Files；Unix 走 `/usr/bin`、`/opt/homebrew/bin` 等 | code:tools/git_tools.py:_find_git_executable() | 非登录 Shell / 精简镜像可能回退失败 | [[repos/infra/architecture]] |

## 6. 安全约束
| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 路径白名单强制 | 所有 Git 工具入参先 `resolve()` 再 `relative_to(root)`，越界抛 `PermissionError` | code:tools/git_tools.py:GitToolProvider._resolve_safe_path() | 越权读写工作区外文件 | — |
| push 需审批标记 | `git__push` 携带 `metadata={"requires_approval": bool}`，默认 True | code:tools/git_tools.py:GitToolProvider.get_tools_for_agent() | 高危操作绕过人工确认 | — |
| Git 强制非交互 | 注入 `GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、清空 `*_ASKPASS`、`stdin=DEVNULL` | code:tools/git_tools.py:GitToolProvider._run_git() | 无凭据时进程挂死直至超时 | — |
| 技能越权拒绝 | 未授权技能名访问抛 `_SkillAccessDeniedError`（`integration.skill_access_denied`） | code:skills/catalog_loader.py:SkillCatalog.get_skill_instruction() | 提示词越权读取他人技能正文 | — |

## 7. 版本限定约束
| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| MCP 适配版本下限 | 依赖 `langchain-mcp-adapters >= 0.1.0`（`MultiServerMCPClient` 按 server_name 拉取） | 未声明 | code:mcp/client_manager.py:McpClientManager | — |
| 技能目录层级 | 仅支持 `<dir>/<name>/SKILL.md` 一层，不递归子目录 | 未声明 | code:skills/catalog_loader.py:SkillCatalog._scan_skills() | — |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改 Provider `__init__` 形参名 | `build_from_catalog` 注入键、默认值、`available_dependencies` 提供方 | 业务逻辑 | [[repos/infra/submodules/工具与扩展接入/api-both]] |
| 新增 Provider 模块 | 是否落在 `DEFAULT_TOOL_PACKAGES` 内、文件名是否 `_` 前缀、provider_id 是否唯一 | 初始化恢复 | — |
| 调整 priority | 同名工具覆盖结果、以及各 Provider 的 `agents` 白名单 | 特性开关 | — |
| 修改 MCP transport/字段 | `_build_client_config` 分支、`timeout` 毫秒换算、`enabled` 开关 | 兼容性 | — |
| 修改 Git 工具路径解析 | 白名单 `roots` 顺序、Windows 虚拟根分支、所有 9 个工具的入参传递 | 安全约束 | — |
| 修改技能扫描/权限 | `"*"` 通配符语义、同名覆盖、`skill_loader` 的父目录反推 | 业务逻辑 | [[repos/infra/data-models]] |
| 提升 `requires_approval` 默认值 | 审批链路能否处理、Agent 工作流是否被阻断 | 安全约束 | [[repos/infra/submodules/deepagent运行时/overview]] |

## 取值变更影响
| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `DEFAULT_TOOL_PACKAGES` | 改包列表 | 全部 Provider 发现结果 | — |
| `priority` | 改注册参数 | 同名工具归属、聚合顺序 | [[repos/infra/submodules/工具与扩展接入/feature-coupling]] |
| `_REMOTE_GIT_TIMEOUT_SEC` | 改超时 | clone/pull/push/fetch 全链路 | — |
| `mcpBindings` | 改配置 | 各 Agent 可见 MCP 工具集 | [[repos/infra/api-surface]] |

## 约束影响的页面
- 业务场景约束 → [[repos/infra/submodules/工具与扩展接入/api-both]] [[repos/infra/api-surface]]
- 功能特性约束 → [[repos/infra/submodules/工具与扩展接入/feature-coupling]] [[repos/infra/api-depend]]
- 业务规则约束 → [[repos/infra/submodules/工具与扩展接入/data-models]]
- 规格约束 → [[repos/infra/data-models]]
- 硬件约束 → [[repos/infra/architecture]]
- 安全约束 → [[repos/infra/submodules/工具与扩展接入/constrains]]
- 版本限定约束 → [[repos/infra/architecture]] [[repos/infra/overview]]
