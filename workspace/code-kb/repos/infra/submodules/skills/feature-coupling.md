---
title: skills 功能耦合点
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/skills/catalog_loader.py:SkillCatalog._effective_skills()
  - sources/infra/skills/catalog_loader.py:SkillCatalog._scan_skills()
  - sources/infra/skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
  - sources/infra/tools/registry.py:ToolProviderCatalog.discover()
confidence: high
status: active
---

# skills 功能耦合点
> 本子模块的耦合面只有三条：**manifest 配置耦合**、**权限模型耦合**、**DeepAgents 中间件耦合**；另有一条由 `infra.tools` 反向引入的**包扫描耦合**。上游定义见 [[repos/infra/submodules/skills/overview]]。

## 1. 与 `IntegrationManifest` 的配置耦合（强）
`SkillCatalog.__init__` 一次性快照 manifest 的三个字段：
- `skills.global` → `_global_skills: set[str]`
- `skills.agents` → `_agent_skills: Dict[str, set[str]]`
- `skills.dirs` → 经 `_resolve_scan_dirs` 解析为绝对目录后立即扫描

**耦合后果：** 目录在**构造期完成一次性装载**，manifest 变更后必须重建 `SkillCatalog` 实例才能生效（无热加载/重扫入口）。这是排查"新增技能不生效"这类问题的首要落点。

## 2. 与权限模型的耦合（强，含通配语义）
`_effective_skills()` 是唯一授权判定点，两条规则：
1. `"*" in self._global_skills` 或 `"*" in agent_configured` → 直接返回**已扫描到的全量技能名**（新增技能目录无需改配置）；
2. 否则返回 `global ∪ agent_configured`。

- `list_skills_for_agent` 与 `get_skill_instruction` **共用同一判定函数**，只有当技能既"已装载"又"在有效集"时正文可取——即**未扫描到的技能即使配置里写了也无法列出**（配置不创造技能）。
- 越权读取的失败点在 `get_skill_instruction`，抛出带用户提示的业务异常而非 `KeyError`，便于上层统一转译。

## 3. 与 DeepAgents `SkillsMiddleware` 的路径耦合（强，平台相关）
`DeepAgentSkillLoader.get_skill_dirs_for_agent` 是唯一桥接点，耦合细节：
- 输入是 `SkillMetadata.skill_dir`（`<skills_root>/<skill_name>`），**取 `parent`** 上升一层得到 `skills_root`，再跨技能去重 —— 因此同一 skills_root 下多个技能只会产生一个扫描目录。
- `workspace_root` 命中时输出 `/skills` 形式的**虚拟根路径**，这是沙箱内工具（如 `read_file`）能直接访问 `/skills/...` 的前提；未命中则退化为宿主绝对路径，在沙箱化执行环境中将不可见。
- `extra_dirs` 只接受**已存在目录**，否则 `logger.warning` 跳过，不抛异常（弱失败，易静默漏配）。

## 4. 与 `infra.tools` 的反向包扫描耦合（弱，隐性）
`infra/tools/registry.py:ToolProviderCatalog.discover()` 的默认包列表包含 `infra.skills`，并递归 `pkgutil.walk_packages` 导入所有非下划线模块。当前 `infra/skills` 内**没有** `@ToolProviderCatalog.register_provider` 标注的类，因此该包被扫描但不注册任何 Provider：
- 影响 1：`skills` 的三方依赖（`yaml`、`schemas.integration`）会在工具发现阶段被一并 import，导入失败将连带拖垮工具装配（跨模块故障传播，置信度：中）。
- 影响 2：未来若在本包注册 Provider，其 `provider_id` 会进入全局 `_specs`，与 [[repos/infra/submodules/tools/overview]] 的优先级去重逻辑耦合。

## 5. 耦合矩阵
| 耦合对象 | 方向 | 强度 | 变更传播风险 |
|---|---|---|---|
| `IntegrationManifest.skills` | 入 | 强 | manifest 结构或字段改名 → 构造期立即失败 |
| `SkillCatalogProtocol` | 出（implements） | 强 | 协议方法变更 → 目录与 loader 双向改动 |
| DeepAgents `SkillsMiddleware` | 出（duck-typed） | 强 | 上游要求目录列表语义变化 → 虚拟路径逻辑需改 |
| `infra.tools` 包扫描 | 入（被动） | 弱 | 模块级 import 异常即污染工具装配 |
| `infra.exceptions` | 出 | 中 | 异常码/字段变更影响前端提示 |

## 关联
- 接口签名：[[repos/infra/submodules/skills/api-both]]
- 装载时序：[[repos/infra/submodules/skills/state-transition]]
- 约束清单：[[repos/infra/submodules/skills/constrains]]
- 兄弟子模块：[[repos/infra/submodules/tools/overview]]
