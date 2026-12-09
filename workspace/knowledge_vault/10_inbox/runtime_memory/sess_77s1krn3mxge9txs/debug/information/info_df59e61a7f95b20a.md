---
info_id: "info_df59e61a7f95b20a"
cognizer_id: "working_memory_agent"
topic: "step_1_local_sandbox_agent"
source: "chat://runtime/sess_77s1krn3mxge9txs#step_1_local_sandbox_agent"
trace_id: "tr_tmpjwg1wmxgea6jm"
---

# sess_77s1krn3mxge9txs (step_1_local_sandbox_agent)

## 核心摘要

> [!abstract] 一句话摘要
> [step_1_local_sandbox_agent] 来自 `chat://runtime/sess_77s1krn3mxge9txs#step_1_local_sandbox_agent` 的原始符号切片。

## 原始切片明细

## 编排结论（Step #1，只读，无写入）

### 环境降级事实（已实证）
- `node {skills}/scripts/okl.mjs` **不存在**（`glob okl.mjs` 全盘无命中）→ `pipeline status` / `pipeline next` **不可执行**。按降级契约，改用 **静态注册表推导**：`/skills/okl-authoring/registry.yaml:177-304` 的 `pipelines.ingest` 声明（requires DAG + done 闸门）。
- `/code-kb` **不存在**（`path_not_found`），`/knowledge_vault` 内无 infra 产物 → **全部 10 个 stage 均 not-done**，仅 `terrain` 为 ready（`requires: []`），其余按 requires 阻塞。
- 所有 instruction 中的 `scaffold <shape>` 命令同属缺失 CLI → 写页批次必须改读 `/skills/okl-authoring/templates/` + `references/{page-shapes,directory-contract,frontmatter-schema,link-contract,view-model}.md` 取骨架与契约。

### 有序 Stage 队列（kb-root = `/code-kb`，repo = `infra`）

| # | stage | 类型 | requires | 完成闸门 | 目标产物 | instruction 摘要 |
|---|---|---|---|---|---|---|
| 1 | `terrain` | 写页类·广度 | — | exists | `repos/infra/overview.md`、`repos/infra/architecture.md` | 先吞输入（input-consume），再扫仓库地形，产出概览+架构两页 |
| 2 | `submodules` | 写页类·重 | terrain | exists | `repos/infra/submodules/{topic}/{overview, api-both, feature-coupling, constrains, data-models, state-transition}.md` | 逐件写：写哪件取哪件骨架；state-transition/feature-coupling 为 optional |
| 3 | `candidate-flows` | 写页类·清单 | submodules | exists | `repos/infra/candidate-flow.md` | 先全量枚举流程再排「分析顺序」，作为唯一追踪表 |
| 4 | `repo-usecases` | 写页类·场景 | candidate-flows | **instructionSelfReport** | `repos/infra/usecases/{title}.md` | 按 candidate-flow 清单归并本仓可独立理解的行为场景，一场景一页 |
| 5 | `supplements` | 写页类·9页串行 | repo-usecases | exists | `repos/infra/{glossary, api-surface, api-depend, data-models, specifications, constraints, resource-analysis, human-interfaces}.md` + `repo-usecase.md` | 9 类全部必生成、**逐页串行禁并行**；不适用也建页标 `confidence: low` |
| 6 | `global-relate` | 自查/提升类 | submodules, supplements, repo-usecases | **instructionSelfReport** | `global/domains/{域}.md`、`global/contracts/{契约}.md`、`global/use-cases/{场景}.md` | 三视图必须逐一扫过（域+契约+用例），只新增不回改；单端契约用 `--partial` 不造假对端 |
| 7 | `backlinks` | 自查类·双向链 | global-relate | **instructionSelfReport** | 全库双链修复（按 `references/link-contract.md`） | 子模块↔子模块/流程/契约/数据/域全部双向；新页至少一条入链 |
| 8 | `coverage` | 写页类·只追加 | global-relate | exists | `global/architecture/coverage.md`（+`log.md` 追加） | append 覆盖度行/待接合边/盲区，不回改旧行 |
| 9 | `deep-dive` | 写页类·子流水线 | candidate-flows, coverage, backlinks | **tracksAllComplete=已深挖 + tracksEachProduces=deep-analysis** | `repos/infra/flows/{流程名}/{调用树, 主干流程, 分支主题, 跨边界数据流, 数据结构, 自查报告}.md` | 每条流程一个专职子 agent，子 agent 自行跑 `deep-analysis` 六阶段；六件不齐即判 not-done |
| 10 | `global-synthesis` | **综合重写类** | deep-dive | exists + self-report | `index.md`、`global/architecture/system-architecture.md` | 重读全库骨架后**综合重写**两份顶层视图（非追加、非空壳过闸） |

**执行顺序铁律**：#1→#2→#3→#4→#5 为严格串行（DAG 无并联空间）；#6 需 2/4/5 全绿；#8 与 #7 可同批但 #9 必须等 7+8；#10 收尾。

### 写页任务 A/B/C 三批分组边界（按模块均分，4/3/3）

代码承载目录（剔除 `__pycache__`）共 10 个 → 每模块 6 件套 ≈ 60 页：

- **批次 A**（`terrain` + `submodules`: `backends`, `deepagent`, `event_bus`, `llm`）—— 4 模块 × 6 件
- **批次 B**（`submodules`: `mcp`, `middlewares`, `observability`）—— 3 模块 × 6 件
- **批次 C**（`submodules`: `skills`, `tools`, `vector` + 根级单文件模块 `deepagent_runtime.py`/`adapters.py`/`exceptions.py`/`sanitization_pipeline.py`/`quality_evaluator.py` 归入就近主题）—— 3 目录 × 6 件
- 批次间边界仅限 `repos/infra/submodules/{topic}/`，互不交叉；`candidate-flows`(#3) 必须等 A/B/C 全绿后才开，`supplements`(#5) 内部再按 9 页**单页闭环串行**，不并入 A/B/C 并行。

本步**未进入任何写页循环**，未创建任何文件；下游批次可直接按上表逐 stage 领取任务。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
