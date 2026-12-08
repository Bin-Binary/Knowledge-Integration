---
title: 工具与扩展注册 - 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/tools/registry.py
  - infra/tools/git_tools.py
  - infra/tools/think_tools.py
  - infra/mcp/client_manager.py
  - infra/mcp/tool_provider.py
  - infra/skills/catalog_loader.py
  - infra/skills/skill_loader.py
confidence: high
status: active
---

# 工具与扩展注册 - 设计约束与规格

> 底线：**工具提供方只能通过 `@register_provider` 自注册、通过 `__init__` 形参名声明依赖；工具名与保留名不可被随意占用或覆盖。** 覆盖范围：内置工具、MCP 外部工具、技能三类扩展的注册、装配、聚合与权限过滤。

## 设计原则与约束缘由
- **自注册而非集中配置**（低置信度）：用装饰器 + 包扫描替代手工清单，使新增扩展零改动装配点。
- **优先级而非顺序**：以显式 `priority` 数值裁决同名冲突，避免依赖导入顺序这种脆弱事实。
- **权限下沉**：spec 级 `agents`、provider 级 `allowed_agents`、manifest 级 mcp/skill 绑定三层各自守边界。
- **降级优先于崩溃**：MCP 单 server 拉取失败仅记录并跳过；技能解析失败跳过该技能；但**装配期缺依赖必须显式失败**。

## 约束分类索引

| 约束类型 | 归属 section | 条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 2 |
| 功能特性约束 | [[#2. 功能特性约束]] | 4 |
| 业务规则约束 | [[#3. 业务规则约束]] | 6 |
| 规格约束 | [[#4. 规格约束]] | 6 |
| 硬件约束 | [[#5. 硬件约束]] | 1 |
| 安全约束 | [[#6. 安全约束]] | 2 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅扫描 `DEFAULT_TOOL_PACKAGES` 覆盖的包 | `infra.tools`/`infra.skills`/`infra.mcp`，其他包需显式传 `packages` | code:infra/tools/registry.py:DEFAULT_TOOL_PACKAGES | [[repos/infra/flows/工具聚合与注册发现/主干流程]] |
| 接口规格 | provider 可同步或异步返回工具 | registry 用 `inspect.isawaitable` 兼容两种实现 | code:infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() | [[repos/infra/submodules/工具与扩展注册/api-both]] |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|---|
| 初始化恢复 | `discover` 必须在装配前执行 | `build_from_catalog` 内部先 `discover` 再读 specs | 未 discover 则 provider 列表为空，工具静默缺失 | code:infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog() |
| 初始化恢复 | 递归扫描跳过下划线段模块 | 子包相对路径任一段以 `_` 开头则不导入 | 私有/测试模块被意外注册 | code:infra/tools/registry.py:ToolProviderCatalog.discover() |
| 特性开关 | `enabled=False` 的 spec 被整体过滤 | `get_specs` 只返回启用的 provider | 关闭后其工具不可用且不报错 | code:infra/tools/registry.py:ToolProviderCatalog.get_specs() |
| 回退策略 | 扩展失败降级、装配失败上报 | MCP server 失败跳过；技能解析失败跳过；必填依赖缺失抛 `RuntimeError` | 混淆两类失败会导致「静默无工具」 | code:infra/mcp/client_manager.py:McpClientManager.startup() |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|---|
| 业务逻辑 | `provider_id` 全局唯一 | 重复注册立即 `ValueError` | 启动失败（显式优于静默） | code:infra/tools/registry.py:ToolProviderCatalog.register_provider() |
| 业务逻辑 | 同名工具按 priority 升序先到先得 | 数值小者先入表，后到同名被遮蔽并记 debug | 工具来源与预期不符且无报错 | code:infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() |
| 业务逻辑 | 框架保留工具名不可被覆盖 | `DEEPAGENTS_RESERVED_TOOL_NAMES` 中的内置名不得作为扩展工具名 | 与框架内建能力冲突 | code:infra/tools/registry.py（约定，低置信度） |
| 业务逻辑 | 注入键等于形参名 | `build_from_catalog` 以形参名匹配依赖；registry 自身亦可被注入 | 改名后静默注不到（有默认值）或启动失败 | code:infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog() |
| 并发 | 注册表为进程度共享类级字典 | `_specs`/`_discovered_packages` 为类属性，无锁 | 并发注册/测试互相污染 | code:infra/tools/registry.py:ToolProviderCatalog |
| 取舍缺陷 | 工具去重只按 name，不校验 schema | 同名不同入参的覆盖会被静默接受 | 调用方按旧 schema 传参报错 | code:infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent() |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 |
|---|---|---|---|---|---|---|
| 容量 | `_DEFAULT_LOG_LIMIT` / `_MAX_LOG_LIMIT` | 20 / 100 | 编译期固定 | pydantic 校验 `le=100` 拒绝 | code:infra/tools/git_tools.py:_GitLogInput | — |
| 容量 | `_DEFAULT_SHOW_MAX_CHARS` / `_MAX_SHOW_CHARS_LIMIT` | 4000 / 20000 | 编译期固定 | 校验 500~20000 | code:infra/tools/git_tools.py:_GitShowBatchInput | — |
| 容量 | `_MAX_DIFF_OUTPUT_CHARS` | 12000 | 编译期固定 | 截断并追加提示 | code:infra/tools/git_tools.py:GitToolProvider._git_status_diff() | — |
| 性能 | `_LOCAL_GIT_TIMEOUT_SEC` / `_REMOTE_GIT_TIMEOUT_SEC` | 30s / 120s | 编译期固定 | 超时抛 `RuntimeError` | code:infra/tools/git_tools.py:GitToolProvider._run_git() | 远程操作（fetch/clone/pull/push）用长超时 |
| 容量 | `_MAX_STATUS_PREVIEW_CHARS` | 120 | 编译期固定 | 截断加 `...` | code:infra/tools/think_tools.py:_reflect_and_plan() | — |
| 容量 | 默认优先级 | think=10 < git=20 < mcp=30 | 每 provider 可配 | — | code:infra/tools/think_tools.py、git_tools.py、mcp/tool_provider.py | 数值越小越优先 |

## 5. 硬件约束

| 类别 | 约束 | 描述 | 来源 | 影响 |
|---|---|---|---|---|
| 板型能力 | 全平台 git 可执行文件定位 | 依次尝试 `GIT_EXECUTABLE`/`GIT_BIN` 环境变量、`PATH`、Windows 注册表 `GitForWindows`/标准安装目录、类 Unix 标准 bin 目录 | code:infra/tools/git_tools.py:_find_git_executable() | 都找不到时回退裸 `git` 命令并告警 |

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 |
|---|---|---|---|
| 路径必须落在 `allowed_roots` 白名单内 | `_resolve_safe_path` 用 `relative_to` 校验，越权抛 `PermissionError` | code:infra/tools/git_tools.py:GitToolProvider._resolve_safe_path() | 越权读写仓库/落盘目录 |
| 非交互与高危审批 | 注入 `GIT_TERMINAL_PROMPT=0` 等禁用交互；`git__push` 带 `requires_approval` | code:infra/tools/git_tools.py:_GIT_NON_INTERACTIVE_ENV、GitToolProvider.get_tools_for_agent() | 卡死在凭据提示；未审批推送 |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 |
|---|---|---|
| 新增/改名 provider `__init__` 形参 | 所有 `build_from_catalog` 调用点关键字 | 初始化恢复 |
| 新增 provider 模块 | 包位置、文件名下划线前缀、`provider_id` 唯一性 | 场景支持/业务逻辑 |
| 新增/改名工具 | Agent 工具调用点、保留名冲突、schema 兼容 | 业务逻辑 |
| 调整 priority | 同名工具归属（git 与 MCP 可能撞名） | 业务逻辑 |
| 修改 `SkillMetadata.skill_dir` | `DeepAgentSkillLoader` 父目录推导、workspace_root 虚拟路径换算 | 场景支持 |
| 调整 MCP 启停时序 | 先 `startup()` 后 `build_from_catalog` | 回退策略 |
| 修改 `allowed_roots` | 沙箱虚拟路径转换分支（Windows 以 `/` 开头） | 安全约束 |
