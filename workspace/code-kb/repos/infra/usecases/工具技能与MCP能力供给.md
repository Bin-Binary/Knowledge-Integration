---
title: 工具技能与MCP能力供给
type: repo-usecase
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/think_tools.py
  - sources/infra/tools/git_tools.py
  - sources/infra/skills/catalog_loader.py:SkillCatalog
  - sources/infra/skills/skill_loader.py
  - sources/infra/mcp/client_manager.py:McpClientManager
  - sources/infra/mcp/tool_provider.py
  - sources/infra/deepagent/middlewares/tool_sanitizer.py
  - sources/infra/middlewares/deepagent_tool_sanitizer.py
confidence: medium
status: active
entry-point:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/mcp/client_manager.py:McpClientManager
domain:
  - 能力供给
---

# 工具技能与MCP能力供给

**场景ID**: infra-UC-05
**模块**: `tools/`、`skills/`、`mcp/`、`deepagent/middlewares/tool_sanitizer.py`
**分类**: 装配期供给 + 调用期净化
**入口**: `AggregatedToolRegistry.build_from_catalog()`、`McpClientManager`、`SkillCatalog`

> 结论先行：能力供给有**三条来源、一个收口**：本地工具（`@register_provider` 自发现）、技能目录（SKILL.md → 虚拟根 `/skills`）、MCP 远程工具（连接池 + 描述转换）。三者最终汇入 `AggregatedToolRegistry`，按 agent 名裁剪并剔除保留名冲突，再经工具入参净化中间件后交给执行层。

## 业务流程概览

**流程列表**
1. 递归发现 `@register_provider` 声明的工具，用 `inspect.signature` 做依赖注入。
2. 加载技能目录：解析 `integration.json` 与 `*/SKILL.md` frontmatter，做权限隔离后映射为虚拟根 `/skills` 视图。
3. MCP 客户端建连（`stdio` / `sse` / `streamable_http` 自动降级），拉取远程工具描述并转换为本地注册契约。
4. 按 agent 名聚合工具，剔除与内建保留名冲突者。
5. 调用期经工具入参净化中间件透传规范化（不改语义）。

**流程图**
```mermaid
graph TD
    A[本地工具: @register_provider] --> R[AggregatedToolRegistry]
    B[技能目录: SKILL.md] --> R
    C[MCP 远程工具] --> R
    R --> D[按 agent 名裁剪]
    D --> E[保留名剔除]
    E --> F[工具入参净化]
    F --> G[执行层]
```

## 整体架构

```mermaid
sequenceDiagram
    participant F as build_worker
    participant TR as 工具注册表
    participant SK as 技能加载
    participant MC as MCP 客户端
    participant SAN as 工具净化中间件
    F->>TR: build_from_catalog(agent 名)
    TR->>TR: 递归发现 + signature 注入
    F->>SK: 加载技能目录 → /skills 视图
    F->>MC: 建连并拉取工具
    MC-->>TR: 远程工具描述
    TR-->>F: 裁剪后的工具集
    F->>SAN: 调用期入参净化
```

## 前置约束

**环境要求**
- 技能目录结构须符合 `integration.json` + `*/SKILL.md` 约定，缺失时降级而非崩溃。
- MCP server 需可达；三传输方式按可用性自动降级。
- Git 工具依赖可执行的 git 与工作区路径守卫放行。

**输入校验**
- 工具名冲突（内建保留名）在装配期剔除。
- `inspect.signature` 注入要求工具签名可解析，不可解析者跳过。

## 详细业务流程

1. **本地工具自发现** `[标签:照搬或调用]`
   - 操作: `sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()`
   - 分支: 保留名冲突 → 剔除
2. **技能目录加载与桥接** `[标签:需进一步拆解]`
   - 操作: `sources/infra/skills/catalog_loader.py:SkillCatalog`、`sources/infra/skills/skill_loader.py`
   - 读写: 读 SKILL.md frontmatter；桥接为虚拟根 `/skills`
   - 分支: 缺失/权限不足 → 降级
3. **MCP 连接与工具供给** `[标签:照搬或调用]`
   - 操作: `sources/infra/mcp/client_manager.py:McpClientManager`、`sources/infra/mcp/tool_provider.py`
   - 分支: `stdio` → `sse` → `streamable_http` 降级链
4. **按 agent 裁剪聚合** `[标签:自由新增]`
   - 分支: 同一工具注册表服务多个 agent，按名裁剪
5. **调用期入参净化** `[标签:模糊待澄清]`
   - 操作: `sources/infra/deepagent/middlewares/tool_sanitizer.py`、`sources/infra/middlewares/deepagent_tool_sanitizer.py`（双落点）
   - 标签说明: 双落点活跃版本待核，误判将双跑

## 输入输出

| 类型 | 字段 | 数据结构 | 来源 | 必填 | 约束 |
|---|---|---|---|---|---|
| 输入 | agent 名 | `str` | spec | 是 | 决定裁剪结果 |
| 输入 | 技能目录路径 | `str` | spec | 否 | 缺失则跳过技能 |
| 输入 | MCP 配置 | 连接参数 | spec | 否 | 不可达则降级/跳过 |
| 输出 | 工具集 | 工具对象列表 | 注册表 | 是 | 已去保留名冲突 |
| 输出 | `/skills` 视图 | 虚拟目录 | skill_loader | — | 权限隔离后 |

## 异常与边界

| 情形 | 行为 |
|---|---|
| 工具名与保留名冲突 | 装配期剔除 |
| 技能目录缺失 | 降级跳过，不阻断装配 |
| MCP server 不可达 | 传输降级后仍失败则跳过该 server |
| 入参非法 | 净化中间件规范化，不改语义 |

## 相关页面

- 流程追踪表：[[repos/infra/candidate-flow]]（行 9、10、11、12）
- 上游 submodule：[[repos/infra/submodules/工具自发现注册/overview]]
- 相关场景：[[repos/infra/usecases/装配并执行受控子智能体]]、[[repos/infra/usecases/受控文件与Shell命令执行]]、[[repos/infra/usecases/Git操作与思考规划工具]]、[[repos/infra/usecases/向量检索记忆与质量评估]]
