---
title: skills 约束与失败模式
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/skills/catalog_loader.py:_parse_frontmatter()
  - sources/infra/skills/catalog_loader.py:SkillCatalog._scan_skills()
  - sources/infra/skills/catalog_loader.py:SkillCatalog._effective_skills()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.get_skill_instruction()
  - sources/infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# skills 约束与失败模式
> 修改技能装载逻辑前必须遵守的硬约束（7 条）与已知失败模式（6 类）。上游定义见 [[repos/infra/submodules/skills/overview]]。

## 硬约束

| # | 约束 | 强制方式 | 证据 |
|---|---|---|---|
| C1 | SKILL.md 必须以 `---` 包裹 YAML Frontmatter，且以换行结尾 | 正则 `^---\s*\n(.*?\n)---\s*\n`（`DOTALL`）不匹配即 `ValueError` | `_parse_frontmatter()` |
| C2 | Frontmatter 必须是 YAML **映射**，且 `name` 为非空字符串 | `isinstance(data, dict)` + `name.strip()` 校验 | `_parse_frontmatter()` |
| C3 | `description` 非必填，缺失取 `""`，非字符串强制 `str()` | 显式类型归一 | `_parse_frontmatter()` |
| C4 | 技能目录层级固定为 `<skills_root>/<skill_name>/SKILL.md`，**不递归更深层** | `_scan_skills` 只 `iterdir()` 一层 | `SkillCatalog._scan_skills()` |
| C5 | 同名技能允许存在，**后者覆盖前者**并 warning | `if skill_name in self._skill_metadata` | `SkillCatalog._scan_skills()` |
| C6 | 运行期无重载入口，manifest 变更须重建实例 | 装载仅在 `__init__` | `SkillCatalog.__init__()` |
| C7 | `has_scripts` 只探测 `<skill_dir>/scripts` 是否为目录 | `(child / "scripts").is_dir()` | `SkillCatalog._scan_skills()` |

## 失败模式

| 失败模式 | 触发条件 | 表现 | 可观测性 |
|---|---|---|---|
| F1 解析失败静默 | SKILL.md 头非法 / `name` 缺失 | 该技能**不装载**，其余技能正常 | `logger.error("[SkillCatalog] 解析失败: ...")`，无异常上抛 |
| F2 目录不存在 | `skills.dirs` 配了不存在路径 | 整个扫描目录被丢弃 | `logger.warning("扫描目录不存在，已跳过")` |
| F3 技能不可见 | 技能已装载但不在 `global ∪ agents[agent]` | `list_skills_for_agent` 不返回；`get_skill_instruction` 抛 `_SkillAccessDeniedError`（`integration.skill_access_denied`） | 业务异常含 `user_friendly_hint` |
| F4 正文缺失 | 有效集中的技能在 `_skill_bodies` 无记录 | 抛 `_SkillParseError`（`integration.skill_parse_error`） | 业务异常 + `metadata.detail` |
| F5 配置写了但技能不存在 | `skills.global` 含未扫描到的名字 | **无报错、无效果**（配置不创造技能） | 无日志，属静默语义（低可观测性） |
| F6 路径退化 | 未传 `workspace_root` 或技能目录不在其内 | 输出宿主绝对路径，沙箱内按 `/skills` 访问将 404 | 无日志，调用侧表现 |

## 语义陷阱（改代码前必读）
- **`extra_dirs` 的弱失败**：`DeepAgentSkillLoader.get_skill_dirs_for_agent` 对不存在的 `extra_dirs` 仅 `logger.warning`，配置错误不会让装配失败，容易在沙箱中表现为"技能突然消失"。
- **`*` 通配的双向放大**：全局配 `"*"` 会同时放大 `list_skills_for_agent` 与 `get_skill_instruction` 的可见面（新增技能目录立即对所有 Agent 生效，无需改配置），属安全敏感项。
- **`all_skill_names` 不受权限过滤**：仅用于调试，禁止把它当授权结果使用。
- **`_skill_bodies` 与 `_skill_metadata` 同源**：两者在同一 `_scan_skills` 分支内写入，不存在"只有元数据没有正文"的正常路径；若出现 F4，说明扫描与登记被绕过（外部改内部字典）。
- **Windows 虚拟路径**：`relative_to(workspace_root)` 成功才转 `/xxx`，盘符不同会抛 `ValueError` 并静默退化为绝对路径。

## 关联
- 装载时序与终态：[[repos/infra/submodules/skills/state-transition]]
- 接口签名：[[repos/infra/submodules/skills/api-both]]
- 耦合影响面：[[repos/infra/submodules/skills/feature-coupling]]
