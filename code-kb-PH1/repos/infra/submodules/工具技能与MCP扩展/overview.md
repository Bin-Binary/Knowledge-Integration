---
title: 工具、技能与 MCP 扩展 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/tools/think_tools.py
  - sources/infra/tools/git_tools.py
  - sources/infra/skills/skill_loader.py
  - sources/infra/skills/catalog_loader.py
  - sources/infra/mcp/client_manager.py
  - sources/infra/mcp/tool_provider.py
confidence: high
status: active
depends-on:
  - infra/受控文件后端与路径安全
  - infra/异常体系与声明式映射
---

# 工具、技能与 MCP 扩展

结论先行：agent 的能力不是硬编码列表，而是**从三个包自动发现**（`DEFAULT_TOOL_PACKAGES = ("infra.tools", "infra.skills", "infra.mcp")`）再用过滤规则裁剪。技能（SKILL.md）与 MCP 服务在此被统一抽象成"工具来源"。

## 定位与边界

- 三个子目录合起来回答一个问题：**agent 能调什么**。
- `tools/` 提供内置工具（思考类、Git 类、文件类）；`skills/` 把文件系统里的人类可读技能包装成可发现的工具提供方；`mcp/` 把外部 MCP 服务桥接为工具。
- 不做权限裁决（交给 backend 守卫），不做工具执行沙箱（交给 backend）。

## 成员构成

| 文件 | 职责 |
|---|---|
| `tools/registry.py` | 工具自发现、注册、优先级、参数注入、可见性过滤 |
| `tools/think_tools.py` | 思考/规划类工具 |
| `tools/git_tools.py` | Git 只读/查询类工具集 |
| `skills/skill_loader.py` | 解析 `SKILL.md`（frontmatter + 正文 + 关联文件） |
| `skills/catalog_loader.py` | 技能目录（catalog）装载与索引 |
| `mcp/client_manager.py` | MCP 客户端生命周期管理 |
| `mcp/tool_provider.py` | 把 MCP 服务暴露的工具适配成内部工具契约 |

成员详页：[[repos/infra/submodules/工具技能与MCP扩展/api-both]]｜[[repos/infra/submodules/工具技能与MCP扩展/feature-coupling]]｜[[repos/infra/submodules/工具技能与MCP扩展/state-transition]]｜[[repos/infra/submodules/工具技能与MCP扩展/constrains]]｜[[repos/infra/submodules/工具技能与MCP扩展/data-models]]

## 设计要点

1. **发现优于注册**：新增工具只要放进约定包并满足工具协议即可被发现，无需改装配代码。代价是**隐式扩张**——必须用过滤规则控面。
2. **统一工具契约**：内置工具、技能工具、MCP 工具对 agent 完全同构，差异被 provider 吸收。
3. **SKILL.md 是人类资产**：技能以 Markdown 编写（frontmatter 描述元数据、正文是指导），代码只负责解析与装载，便于非工程角色维护。
4. **MCP 是外部依赖边界**：连接失败不应让装配失败，应以"该工具源不可用"降级。

## 依赖关系

- 上游：[[repos/infra/submodules/DeepAgent运行时装配/overview]]（装配期聚合工具集）、子智能体白名单。
- 依赖：[[repos/infra/submodules/受控文件后端与路径安全/overview]]（文件/Git 工具的执行底座）、[[repos/infra/submodules/异常体系与声明式映射/overview]]（工具失败出口）。
- 流程：工具技能与 MCP 装载流程（待深挖）｜所属仓库：[[repos/infra/overview]]
