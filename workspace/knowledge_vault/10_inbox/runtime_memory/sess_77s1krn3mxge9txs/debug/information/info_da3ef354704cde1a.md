---
info_id: "info_da3ef354704cde1a"
cognizer_id: "working_memory_agent"
topic: "okl_contract_calibration_infra_step1"
source: "chat://runtime/sess_77s1krn3mxge9txs#okl_contract_calibration_infra_step1"
trace_id: "tr_tmpjwg1wmxgea6jm"
---

# sess_77s1krn3mxge9txs (okl_contract_calibration_infra_step1)

## 核心摘要

> [!abstract] 一句话摘要
> [okl_contract_calibration_infra_step1] 来自 `chat://runtime/sess_77s1krn3mxge9txs#okl_contract_calibration_infra_step1` 的原始符号切片。

## 原始切片明细

<!-- summary: okl契约校准完成:kbRoot=code-kb(默认),repo=infra,okl.mjs CLI缺失需降级手写;Tier1八字段+枚举、关系字段、落点判据、10阶段序列已固化 -->
# okl-authoring 契约校准基线（Step#1 产出，供后续所有 stage 引用）

## 1. 基线定位
- okl.mjs CLI：**本环境不存在**（/skills/okl-authoring 下无 scripts/ 目录，全盘 glob `okl.mjs` 无结果；`/skills/okl-authoring copy/` 仅含 SKILL.md+registry.yaml，且被明令禁止使用）。
  → 降级决策：所有 `okl.mjs resolve / pipeline status|next / describe / scaffold` 调用改为**静态 registry 推导 + 原生 read_file/write_file 手写落盘**。
- {kb-root} 判定：workspace 根下无 `code-kb/`（root ls 仅有 AGENTS.md、INFRA_CODEBASE_SCALE_REPORT.md、data/、knowledge_vault/、skills/、sources/）。
  → 等价 resolve 结果：`found:false` + `source:default` → 采用默认落点
  **kbRoot = C:\lbyier\code_repo\knowledge-integration\workspace\code-kb**（虚拟路径 `/code-kb`），首次写入时新建。
- {repo} = **infra**，仓库根 = `/sources/infra`（另有 aI-about、frame-net、linux-about、python About、skills 等无关仓，禁止越界扫描）。

## 2. pipeline 序列（源自 registry.yaml stages 静态部分）
ingest 管道 stage 完整序列（10 个）：
1. terrain — 仓库地形扫描；产出 `repos/{repo}/overview.md` + `repos/{repo}/architecture.md`
2. submodules — 仓内子模块六件套
3. candidate-flows — 候选流程筛选
4. repo-usecases — 仓内用例
5. supplements — 补充视图页（data-models/specifications/constraints/resource-analysis/human-interfaces…）
6. global-relate — 跨仓关联/契约页
7. backlinks — 反向双链补齐
8. coverage — 覆盖记录 append
9. deep-dive — 重点流程深挖
10. global-synthesis — 收尾综合重写 index.md + system-architecture.md
deep-analysis 管道（另一条）：调用树 → 主干流程 → 分支主题 → 跨边界数据流 → 数据结构 → 自查报告。
- 首个 ready stage = **terrain**（requires 为空）。其 instruction 正文 = `pipelines/general/input-consume.md` + `pipelines/ingest/terrain.md`：
  · input-consume：动手写页前先检查本次调用是否生成过「外部材料文件夹」；无则该节跳过走纯源码流程；有则先读其 `index.md`。
  · terrain：产出 `repos/{repo}/overview.md` + `repos/{repo}/architecture.md`；原本应 `scaffold overview --repo infra` / `scaffold architecture --repo infra` 取骨架 → 降级为读 `templates/overview.template.md` / `templates/architecture.template.md` 填空后 Write。

## 3. Tier1 frontmatter 必含字段（registry.schema.requiredFrontmatter，8 项）
`title, type, repo, created, updated, confidence, status, sources`
- confidence 枚举：`high | medium | low`
- status 枚举：`active | partial | draft | deprecated`
- created 创建日期；**updated 每次写入必须刷新为当天**
- sources：源码证据 durable 引用、**不带行号**，形如 `repos/order-service/src/orders/create.ts:createOrder()`；外部知识可用文档路径/URL 或 `external: {简述} ({日期})`
- 视图（用例/逻辑/实现/运行/契约）**不是 frontmatter 字段**，由 `type` 派生。

### Tier2（路径推导，取值由路径决定，勿手维护）
`repo`（仓内为仓名，工作区层为 `global`）、`topic`/`domain` 等由 `repos/{repo}/…`、`global/…` 路径推导。

### Tier3（关系，单一来源 = 正文双链；仅按需提升到 frontmatter）
- `contracts:` / `providers:` `consumer:`（契约页，含 `version: v1`；status:partial 时未知一端留空并在 coverage.md 记录）
- `depends-on:`（submodule overview 主锚承载）
- `public-entry:`（overview / submodule 页，形如 `src/module/...`）
- `actors:`（use-case 页，如「开通用户」）
明确**不使用**字段：`scope`、`module-owner`、`analysis-depth`。

### Tier4（可选 Obsidian UX）
`tags`（仅供图谱/检索，禁止编码 type/repo/domain）、`aliases`。

## 4. link-contract 关系字段（双链是关系唯一真相源）
- 关系只在正文用 wikilinks 表达；frontmatter 仅提升高频影响边。
- 必须双向：缺一条反向链 → 影响面静默漏报。
- 关键边：`depends-on`（依赖/被依赖）、contract provider↔consumer、flow→submodule、use-case→flow/contract、`uses`、风险页引用。
- 导航/影响分析靠双链遍历，不靠目录。

## 5. 目录落点判据（directory-contract）
- 双层：**工作区层**（`global/`，跨仓 catalog，repo: global）+ **仓库层**（`repos/{repo}/`，仓内细节）。
- 顶层目录 ≈ 视图 catalog；**仓内不复刻视图文件夹，保持扁平**，视图维度由 type 派生。
- 只有 `usecases/`、`submodules/`、`flows/` 这类多实例单元成文件夹；folder vs 单文件判据：每实例是"独立大页"→文件夹；实例小而多→单文件分 section。
- 工作区层全部住 `global/`（use-cases/ domains/ contracts/ architecture/ extra/）；`index.md`/`log.md`/`repos/` 与 `global/` 并列。
- 不物化成页：依赖图、技术栈、影响面（由 query 沿 depends-on + 反向双链即时推导）。
- `global/architecture/coverage.md` 是唯一覆盖记录（只追加）；跨仓边只有一端 → `status: partial` 单边契约 + coverage 待接合边。
- `glossary` 仅术语→链接索引；`specifications.md` 合并规格/配置/feature flag；`constraints.md` 收错误处理/设计约束；`resource-analysis.md` 收资源/容量/退化。
- `global/extra/` 最后手段（能进五视图的不许塞 extra）。
- submodule 六件套以 `submodules/{topic}/overview.md` 为主锚（承载 depends-on）；`state-transition.md` 可选，无状态机则删。
- 维护方式三档：综合重写（index.md、system-architecture.md，仅 global-synthesis/okl-update）｜只新增+最小接线（global/contracts|domains|use-cases）｜只追加（coverage.md、log.md）。
- 全局认识阅读顺序：index.md → system-architecture.md → coverage.md → query。

## 6. type → view 映射与 target（registry types 段）
- use-case → usecase；target `global/use-cases/{title}.md`
- domain → logical；contract → contract；extra → logical/contract 兜底
- overview → development；architecture → development；system-architecture → development
- submodule/overview、submodule/api-surface（+ feature-coupling、state-transition）→ logical
- flow（调用树/主干流程/分支主题/跨边界数据流/数据结构/自查报告）→ runtime；target `repos/{repo}/flows/{topic}/{x}.md`
- data-models / specifications / constraints / resource-analysis / human-interfaces → development / contract 视具体（registry 逐条 view 字段）
- risk（风险页）→ runtime
- index / log / coverage → meta
- 布局占位符：`{title}` `{repo}` `{topic}`

## 7. templates 清单与 scaffold 用法
顶层 19 个模板：api-depend, api-surface, architecture, candidate-flow, constraints, contract, coverage, data-models, domain, extra, glossary, human-interfaces, index, overview, repo-usecase, resource-analysis, specifications, system-architecture, use-case
子目录：`flow/`（主干流程、分支主题、数据结构、自查报告、调用树、跨边界数据流）；`submodule/`（overview、api-both、feature-coupling、state-transition）
- 正规用法：`scaffold {type}` / `scaffold {type} --repo {repo}` 取骨架文本 → 填好后 Write 到 registry target。
- 本环境降级用法：`read_file /skills/okl-authoring/templates/{type}.template.md` → 填充 → `write_file` 到 `registry.types.{type}.target` 展开后的路径。模板是页面 section 结构与 lint 的单一来源，禁止自创 section。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
