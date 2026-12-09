---
title: skills 对外与内部接口清单
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/skills/catalog_loader.py:SkillCatalog.__init__()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.get_skill_instruction()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.all_skill_names()
  - sources/infra/skills/catalog_loader.py:_parse_frontmatter()
  - sources/infra/skills/catalog_loader.py:_strip_frontmatter()
  - sources/infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# skills 对外与内部接口清单
> 对外 3 个方法（`list_skills_for_agent` / `get_skill_instruction` / `all_skill_names`）+ 1 个目录路径桥接方法；内部 2 个 Frontmatter 纯函数与 3 个私有方法。契约实现自 `protocols.integration.SkillCatalogProtocol`。上游定义见 [[repos/infra/submodules/skills/overview]]。

## 对外接口（供执行框架调用）

| 接口 | 签名 | 语义 | 证据 |
|---|---|---|---|
| 列技能 | `SkillCatalog.list_skills_for_agent(agent_name) -> list[SkillMetadata]` | 返回该 Agent **有效技能集**内的元数据（`name`/`description`/`skill_dir`/`markdown_path`/`has_scripts`） | `catalog_loader.py:SkillCatalog.list_skills_for_agent()` |
| 取正文 | `SkillCatalog.get_skill_instruction(agent_name, skill_name) -> str` | 返回剥离 Frontmatter 后的技能正文；越权抛 `_SkillAccessDeniedError`，正文缺失抛 `_SkillParseError` | `catalog_loader.py:SkillCatalog.get_skill_instruction()` |
| 全量名 | `SkillCatalog.all_skill_names -> set[str]` | 调试属性，返回**已加载**技能名（不受权限过滤） | `catalog_loader.py:SkillCatalog.all_skill_names()` |
| 技能根目录 | `DeepAgentSkillLoader.get_skill_dirs_for_agent(agent_name, *, extra_dirs=(), workspace_root=None) -> List[str]` | 把授权技能的**父目录**去重后返回，供 `create_deep_agent(skills=...)` 使用 | `skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()` |

### 契约实现关系
- `SkillCatalog` implements `protocols.integration.SkillCatalogProtocol`。
- `DeepAgentSkillLoader` 通过**鸭子类型**消费该 Protocol（构造入参类型标注为 `Optional[SkillCatalogProtocol]`），因此可替换为任意同构实现。

### 返回路径格式约定（关键契约）
`get_skill_dirs_for_agent` 输出**POSIX 字符串路径**，且有两条分支：
1. 传入 `workspace_root` 且技能父目录位于其内 → 转为**相对虚拟根路径**，如 `/skills`（`Path.relative_to` + `as_posix()`，根目录特判为 `/`）；
2. `relative_to` 抛 `ValueError`（不在工作区内）或未传 `workspace_root` → 返回 `parent.as_posix()` 绝对路径。

## 内部接口（模块内协作）

| 函数/方法 | 语义 | 证据 |
|---|---|---|
| `_parse_frontmatter(markdown_text) -> Dict[str, str]` | 用 `_YAML_FRONTMATTER_RE` 匹配 `^---\n...\n---\n`，`yaml.safe_load` 后校验 `name` 非空字符串；失败抛 `ValueError` | `catalog_loader.py:_parse_frontmatter()` |
| `_strip_frontmatter(markdown_text) -> str` | 去掉头部 Frontmatter 返回正文；不匹配时原样返回 | `catalog_loader.py:_strip_frontmatter()` |
| `SkillCatalog._resolve_scan_dirs(dirs, manifest_dir)` | 相对路径按 `manifest_dir` 拼接并 `resolve()`；非目录 warning 后跳过 | `catalog_loader.py:SkillCatalog._resolve_scan_dirs()` |
| `SkillCatalog._scan_skills(scan_dir)` | 遍历子目录，命中 `<child>/SKILL.md` 即登记；`has_scripts = (child/"scripts").is_dir()` | `catalog_loader.py:SkillCatalog._scan_skills()` |
| `SkillCatalog._effective_skills(agent_name) -> set[str]` | `*` 通配 → 全量；否则 `global ∪ agents[agent]` | `catalog_loader.py:SkillCatalog._effective_skills()` |

## 异常契约
`_SkillParseError` / `_SkillAccessDeniedError` 均继承 `infra.exceptions.AgentBusinessError`，携带 `error_code`（`integration.skill_parse_error` / `integration.skill_access_denied`）、`user_friendly_hint` 与 `metadata`（`skill_name` / `agent_name` / `detail`）。

## 关联
- 装配与调用方：[[repos/infra/submodules/skills/feature-coupling]]
- 生命周期时序：[[repos/infra/submodules/skills/state-transition]]
- 边界条件：[[repos/infra/submodules/skills/constrains]]
