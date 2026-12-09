---
title: 技能装载与披露状态流转
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/skills/catalog_loader.py:SkillCatalog.__init__()
  - sources/infra/skills/catalog_loader.py:SkillCatalog._scan_skills()
  - sources/infra/skills/catalog_loader.py:_parse_frontmatter()
  - sources/infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
---

# 技能装载与披露状态流转
> 技能从"磁盘目录"到"Agent 可见"经历 6 个状态：**声明 → 目录解析 → 扫描 → 解析 → 登记 → 授权 → 披露**。装载在构造期一次性完成，后续状态流转全部是**只读派生**（无状态机回写）。上游定义见 [[repos/infra/submodules/skills/overview]]。

## 状态定义

| 状态 | 判定依据 | 载体 |
|---|---|---|
| `DECLARED` | `manifest.skills.dirs` 中存在该扫描目录条目 | `IntegrationManifest.skills.dirs` |
| `RESOLVED` | 目录存在且已 `resolve()` 为绝对路径 | `_resolve_scan_dirs` 返回列表 |
| `SCANNED` | `<dir>/<child>/SKILL.md` 命中 | 文件系统 |
| `PARSED` | Frontmatter 合法且 `name` 非空 | `_parse_frontmatter` 返回值 |
| `REGISTERED` | 元数据 + 正文已入内存字典 | `_skill_metadata` / `_skill_bodies` |
| `AUTHORIZED` | 命中 `*` 或 `global ∪ agents[agent]` | `_effective_skills(agent)` |
| `DISCLOSED` | 技能根目录已交给 `SkillsMiddleware` | `get_skill_dirs_for_agent` 返回值 |

## 主干流转

```mermaid
stateDiagram-v2
    [*] --> DECLARED: manifest 提供 skills.dirs
    DECLARED --> RESOLVED: _resolve_scan_dirs 拼接 manifest_dir 并 resolve
    DECLARED --> SKIPPED_DIR: 目录不存在 (warning 跳过)
    RESOLVED --> SCANNED: 遍历子目录命中 SKILL.md
    RESOLVED --> SKIPPED_ENTRY: 非目录 / 无 SKILL.md (静默跳过)
    SCANNED --> PARSED: YAML Frontmatter 解析且 name 非空
    SCANNED --> FAILED_PARSE: 正则不匹配 / name 缺失 / 非 dict (error 跳过)
    PARSED --> REGISTERED: 写入 _skill_metadata 与 _skill_bodies
    REGISTERED --> REGISTERED: name 重复 -> 后者覆盖前者 (warning)
    REGISTERED --> AUTHORIZED: 调用 list_skills_for_agent / get_skill_instruction
    AUTHORIZED --> DISCLOSED: get_skill_dirs_for_agent 输出技能根目录
    AUTHORIZED --> DENIED: 技能不在有效集 -> _SkillAccessDeniedError
    REGISTERED --> FAILED_BODY: 有效集命中但正文缺失 -> _SkillParseError
```

## 关键流转说明

1. **构造期单点装载**：`SkillCatalog.__init__` 内 `for scan_dir in scan_dirs: self._scan_skills(scan_dir)` 是唯一写路径；装载完成后对象进入稳定只读态，权限判定与正文读取均不修改内部字典。
2. **扫描容错分层**：目录级失败（`RESOLVED → SKIPPED_DIR`）与文件级失败（`FAILED_PARSE`）都只 `logger` 告警/报错并 `continue`，**不中断整体装载**；单个坏技能不会导致启动失败。
3. **同名覆盖语义**：`if skill_name in self._skill_metadata` 时打印 warning 后继续赋值 —— 后扫描者胜出，`ordered(sorted(scan_dir.iterdir()))` 保证同目录内顺序可复现，但**跨扫描目录的胜负取决于 `skills.dirs` 的顺序**。
4. **授权是纯函数派生**：`AUTHORIZED` 状态不落库，每次调用 `_effective_skills` 现算；因此 `global`/`agents` 变更（同一实例内不可变）不会产生状态漂移。
5. **披露为终态且带平台分支**：`DISCLOSED` 输出虚拟路径（命中 `workspace_root`）或绝对路径（未命中），见 [[repos/infra/submodules/skills/api-both]] 的路径格式约定。

## 终态与不可达态
- 终态：`DISCLOSED`、`SKIPPED_DIR`、`SKIPPED_ENTRY`、`FAILED_PARSE`、`DENIED`、`FAILED_BODY`。
- 不可达：任何"卸载/重载"态（无对应实现）；"技能执行"态（不在本子模块职责内，见 [[repos/infra/submodules/skills/overview]] 职责边界）。

## 关联
- 接口与异常：[[repos/infra/submodules/skills/api-both]]
- 边界条件与静默失败：[[repos/infra/submodules/skills/constrains]]
- 耦合影响面：[[repos/infra/submodules/skills/feature-coupling]]
