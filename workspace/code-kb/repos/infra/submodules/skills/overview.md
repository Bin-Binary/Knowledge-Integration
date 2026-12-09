---
title: 外部技能装载与权限隔离（skills）
type: overview
created: 2026-12-10
updated: 2026-12-10
repo: infra
confidence: high
status: active
public-entry:
  - sources/infra/skills/catalog_loader.py:SkillCatalog
  - sources/infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
---

# infra / skills 子模块概览
> `infra/skills` 是"外部技能（SKILL.md 目录）"的**装载与授权层**：把磁盘上的 Markdown 技能目录解析成带权限的 `SkillMetadata` 目录，并把授权结果桥接给 DeepAgents 原生 `SkillsMiddleware` 做渐进式披露。它不执行技能逻辑，只决定"哪个 Agent 能看见/读取哪些技能"。

## 模块定义
`infra/skills` 负责实现 `infra` 执行框架中的**外部技能目录装载（SkillCatalog）与 DeepAgents 技能根目录桥接（DeepAgentSkillLoader）**，把 manifest 声明的 `skills.dirs` 扫描为内存目录，并按 `skills.global` / `skills.agents` 做可见性隔离。

## 子模块上下文
- 所属仓：[[repos/infra/overview]]；在仓级"模块职责与组织"中对应**集成层（integration）**节点，与 `infra/mcp`（MCP 工具接入）、`infra/tools`（工具注册）同属"能力注入"一族。
- 本子模块被 [[repos/infra/submodules/tools/overview]] 间接纳入工具发现范围：`infra/tools/registry.py:ToolProviderCatalog.discover()` 的默认扫描包 `DEFAULT_TOOL_PACKAGES = ("infra.tools", "infra.skills", "infra.mcp")` 显式包含 `infra.skills`，因此本包被 import 时会参与 Provider 自注册扫描（当前包内未注册 Provider，仅为扫描占位）。
- 与 `infra/mcp` 的关系：同属"外部能力目录"，但 mcp 面向工具进程协议，skills 面向 Markdown 指令披露，二者互不调用。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: skills"]
    Self -->|被扫描纳入| Tools["兄弟子模块: tools"]
    Self -.同族.-> Mcp["兄弟子模块: mcp"]
    Self -->|实现| Proto["protocols.integration.SkillCatalogProtocol"]
    Self -->|消费| Manifest["schemas.integration.IntegrationManifest / SkillMetadata"]
```

## 模块职责与组织
两个职责单元，前者负责"解析+授权"，后者负责"路径桥接"，单向依赖：

```mermaid
graph TD
    A["SkillCatalog: 扫描 SKILL.md 并做权限隔离, 产出 SkillMetadata 与正文"] --> B["DeepAgentSkillLoader: 将授权结果的父目录转换为 DeepAgents 可用的技能根目录"]
    A --> C["_parse_frontmatter / _strip_frontmatter: YAML 头与正文分离"]
```

## 名词解释
- **SKILL.md**：技能目录下的技能定义文件，由 `---` 包裹的 YAML Frontmatter（`name`、`description`）+ 正文 Markdown 组成。
- **技能目录（skills root）**：`<skills_root>/<skill_name>/SKILL.md` 的父层目录，是 `SkillsMiddleware` 的扫描单位，而非单个技能目录。
- **渐进式披露（Progressive Disclosure）**：Agent 先只看到技能名与描述，按需再读取正文，避免长文撑爆上下文。
- **权限隔离**：通过 `skills.global` 与 `skills.agents.{agent}` 两组白名单（含 `*` 通配）决定某 Agent 的**有效技能集**。

## 职责边界
**负责：**
- 解析 `IntegrationManifest.skills.dirs`、递归/单层扫描 `<dir>/*/SKILL.md`、解析 Frontmatter、登记 `SkillMetadata`。
- 计算 `(global ∪ agent)` 有效技能集，并抛出越权/解析类业务异常。

**不负责：**
- 技能正文的注入与 tool 化（由 DeepAgents `SkillsMiddleware` 及 [[repos/infra/submodules/tools/overview]] 的工具装配负责，置信度：高）。
- 技能的下载、版本与安装（仓内无对应实现，置信度：中）。
- 技能执行结果的校验（由各技能自身脚本负责，置信度：中）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `protocols.integration.SkillCatalogProtocol` | 目录对外契约（`list_skills_for_agent`） | [[repos/infra/api-depend]] |
| `schemas.integration.IntegrationManifest` | `skills.global / skills.agents / skills.dirs` 配置结构 | [[repos/infra/api-depend]] |
| `schemas.integration.SkillMetadata` | 技能元数据载体 | [[repos/infra/api-surface]] |
| `infra.exceptions.AgentBusinessError` | 统一业务异常基类（错误码 + 用户提示） | [[repos/infra/api-surface]] |
| DeepAgents `SkillsMiddleware` | 消费技能根目录，实现渐进式披露 | [[repos/infra/api-depend]] |

## 相关流程
- 扫描与授权主干：[[repos/infra/submodules/skills/state-transition]]
- 对外接口清单：[[repos/infra/submodules/skills/api-both]]
- 与执行链路的耦合点：[[repos/infra/submodules/skills/feature-coupling]]
- 约束与失败模式：[[repos/infra/submodules/skills/constrains]]
