---
artifact_id: spec__log_triage__taxonomy_evolution_loop
title: 日志分类词典未知自演进闭环规范 (SPEC_02)
stage: release
layer: specification
domain: log_triage
target_goal: 建立“在线 LLM 兜底即时响应并写入 corpora/10_inbox/debug -> 离线受控环境批验证并晋升 corpora/10_inbox/release -> 人工审批按双下划线前缀原子合入 corpora/20_wiki”的拓扑同构自演进闭环。
upstream_ref:
  - "SPEC_01_Triage_Runtime.md (在线分诊引擎规范)"
  - "issues_category.md (形式化约束与分类契约)"
archive_mapping:
  inbox_debug: "corpora/10_inbox/debug/{issues_categorize, co_occurrence, evidence}"
  inbox_release: "corpora/10_inbox/release/{issues_categorize, co_occurrence, evidence}"
  inbox_archived: "corpora/10_inbox/archived/{merged, rejected}"
  production_target: "corpora/20_wiki/{issues_categorize, co_occurrence.yaml}"
created_at: 2026-12-17
status: approved
archived_at: 2026-12-17          # 新增：归档/废弃日期
status: deprecated               # 修改：由 approved 改为 deprecated（已废弃）或 archived（已归档）
superseded_by: "incident_triage SPEC v2.0.0.md"   # 新增：指向替代它新规范的 artifact_id 或文件名
deprecation_reason: "已合并" # 可选：简述原因
---

# 日志分类词典未知自演进闭环规范 (`SPEC_02`)

## 1. 架构定位与同构设计原则

本规范定义分诊引擎（`SPEC_01`）在遇到未命中确定性路由的未知日志时，如何通过**“在线即时兜底（低置信沉淀）”**与**“离线受控批验证（高置信晋升）”**双模闭环，持续扩充 `corpora/20_wiki/` 权威词典库。

### 1.1 核心设计原则
1. **读写物理隔离**：在线分诊主链路对正式词典 `corpora/20_wiki/` 严格只读；任何 AI 自动生成的规则草案均先落入 `corpora/10_inbox/` 缓冲区，严禁绕过验证门禁直接污染线上配置。
2. **拓扑同构与“多对一（N → 1）”归并契约**：
   * `corpora/10_inbox/debug/` 与 `corpora/10_inbox/release/` 之间保持**严格文件数与文件名 1:1 一致**（晋升即元数据刷新 + 原子移动）；
   * `corpora/10_inbox/` 与 `corpora/20_wiki/` 之间保持**目录拓扑与内部数据 Schema 同构**，但文件数量为**多对一（N → 1）**：`10_inbox` 存放独立可审核的增量补丁包（Delta Patches），通过人工审批后聚合归并（Merge）至 `20_wiki` 对应的单一事实来源（Single Source of Truth）文件中，避免并发覆盖冲突或正式目录碎裂。
3. **双下划线确定性寻址（Double-Underscore Routing）**：提案文件统一采用 `<目标正式文件主干>__<正则指纹哈希>.yaml` 命名，合入脚本无需解析复杂映射即可直接按 `__` 前缀定位 `20_wiki` 目标文件。

---

## 2. 拓扑同构目录与双下划线命名契约

```text
corpora/
  ├── 10_inbox/                                              # 知识蒸馏与演进缓冲区（增量补丁 N）
  │     ├── debug/                                           # 【阶段 A：在线 LLM 兜底落盘】低置信未验证
  │     │     ├── issues_categorize/
  │     │     │     └── .gitkeep                             # 运行时动态生成: build_dependency__8f3a1c.yaml
  │     │     ├── co_occurrence/
  │     │     │     └── .gitkeep                             # 运行时动态生成: co_occurrence__4a9c02.yaml
  │     │     └── evidence/                                  # 伴随存证（仅存在于 inbox，不合入 20_wiki）
  │     │           └── .gitkeep                             # 运行时动态生成: build_dependency__8f3a1c.json
  │     │
  │     ├── release/                                         # 【阶段 B：离线受控验证通过】高置信待合入（与 debug 严格 1:1）
  │     │     ├── issues_categorize/
  │     │     │     └── .gitkeep
  │     │     ├── co_occurrence/
  │     │     │     └── .gitkeep
  │     │     └── evidence/
  │     │           └── .gitkeep
  │     │
  │     └── archived/                                        # 【阶段 C：终态留痕】与 debug/release 保持对称子目录
  │           ├── merged/                                    # 已原子合入 20_wiki 的历史提案归档
  │           │     ├── issues_categorize/
  │           │     │     └── .gitkeep
  │           │     ├── co_occurrence/
  │           │     │     └── .gitkeep
  │           │     └── evidence/
  │           │           └── .gitkeep
  │           └── rejected/                                  # 验证失败或人工驳回的历史提案归档（防重复生成）
  │                 ├── issues_categorize/
  │                 │     └── .gitkeep
  │                 ├── co_occurrence/
  │                 │     └── .gitkeep
  │                 └── evidence/
  │                       └── .gitkeep
  │
  └── 20_wiki/                                               # 正式权威词典库（聚合终态 1，对在线主链路只读）
        ├── noise_pool.yaml                                  # 全局低区分度表征池（人工维护，不走自动演进）
        ├── relations.yaml                                   # 框架间拓扑关系 DAG（人工维护，不走自动演进）
        ├── co_occurrence.yaml                               # 接收 10_inbox/.../co_occurrence/ 的增量合入
        └── issues_categorize/                               # 接收 10_inbox/.../issues_categorize/ 的增量合入
              ├── build_dependency.yaml
              ├── code_concurrency.yaml
              └── compute_resource.yaml
```

### 2.1 提案文件结构契约 (`<target_stem>__<sig>.yaml`)
提案文件内部除携带与正式词典完全一致的 `lexical_units` 或 `co_occurrence_routes` 片段外，统一通过头部 `evolution_meta` 块记录生命周期状态：

```yaml
evolution_meta:
  proposal_id: "build_dependency__8f3a1c"
  stage: "debug"                     # debug | release | merged | rejected
  proposal_type: "append_lu"         # append_lu | new_frame | append_co_occurrence
  target_relpath: "issues_categorize/build_dependency.yaml"
  confidence: 0.45                   # 在线初始固定 <= 0.50；离线批验证通过后提升至 >= 0.85
  sample_size: 3                     # 累计命中同类未知日志的样本数（在线按 sig 去重累加）
  created_at: "2026-12-17T08:11:00Z"
  updated_at: "2026-12-17T08:45:12Z"
  verification_report: null          # 离线批验证通过后填充回放指标摘要

# 以下区域与 corpora/20_wiki/issues_categorize/build_dependency.yaml 保持 1:1 Schema 同构
lexical_units:
  - id: "lu_auto_cmake_find_package_fail"
    pattern: "CMake Error at .*: Could not find a package configuration file provided by .*"
    quick_fill:
      Conflict_Type: "Artifact_Missing"
      Target_Component: "3rd_Party"
```

### 2.2 伴随存证契约 (`evidence/<proposal_id>.json`)
```json
{
  "proposal_id": "build_dependency__8f3a1c",
  "samples": [
    {
      "job_name": "ci_build_x86_core",
      "captured_at": "2026-12-17T08:11:00Z",
      "windows_text": "...(±10行合并后的错误锚点窗口切片)...",
      "hit_low_tokens": ["Build failed"],
      "llm_predicted_core": {
        "Conflict_Type": "Artifact_Missing",
        "Target_Component": "3rd_Party"
      }
    }
  ]
}
```

---

## 3. 在线路径：LLM 兜底响应与 `corpora/10_inbox/debug` 静默沉淀

当 `SPEC_01` 分诊流水线在**阶段 2** 未命中任何高区分度 LU 且共现路由表无匹配时，触发在线兜底处理器（`OnlineUnknownFallbackHandler`）：

1. **构造受限推演上下文**：提取阶段 1 产出的合并错误窗口切片（`windows`）、命中的低区分度词元（`hit_low_tokens`）以及 `corpora/20_wiki/` 中所有已注册 `Frame` 的 `display_name` 与 `core_elements` 枚举列表。
2. **结构化 LLM 推理**：强制返回 `diagnose_summary`、`target_frame`（对应文件名主干如 `build_dependency`）、`core_elements` 枚举填槽及 `suggested_regex`。
3. **即时前端响应**：构造 `TriageResult(status="FALLBACK_LOW_CONFIDENCE", confidence_level="low_unverified", ...)` 返回前端，文案标注 **`【AI 兜底推演 · 待验证低置信】`**。
4. **语法预检与 `10_inbox/debug` 原子落盘**：
   * 校验 `suggested_regex` 可编译且非空；
   * 计算归一化哈希 `<sig>`，生成确定性文件名 `<target_stem>__<sig>.yaml` 与伴随存证 `evidence/<target_stem>__<sig>.json`；
   * 若 `corpora/10_inbox/debug/` 下已存在同名提案，则**原地累加 `sample_size` 并追加样本**（上限保留 20 条）；否则新建草案。

---

## 4. 离线路径：受控环境批验证与 `corpora/10_inbox/release` 晋升

由上游指令或定时调度触发离线批验证引擎（`OfflineTaxonomyVerifier`），对 `corpora/10_inbox/debug/` 中达到 sample_size 阈值的草案执行三道门禁验证：

1. **门禁一（形式化静态校验）**：将提案临时 Overlay 挂载至 `corpora/20_wiki/` 上，调用 `TaxonomyLoader` 校验高区分度 LU 单射约束与噪声池互斥约束。
2. **门禁二（正向召回验证）**：回放 `evidence/<proposal_id>.json` 中的全部存证切片，要求激活目标框架召回率 `>= 90%`。
3. **门禁三（负向零退化回归）**：在历史黄金测试集上对比挂载前后输出，要求已知分类篡改率严格为 `0%`。
4. **原子晋升**：验证通过后刷新 `evolution_meta`（`stage: "release"`, `confidence >= 0.85`），将 `.yaml` 与 `evidence/*.json` 原子移动至 `corpora/10_inbox/release/` 对应同构子目录。

---

## 5. 终态闭环：人工审批与双下划线原子合入 (`corpora/20_wiki/`)

1. **人工审阅**：专家检视 `corpora/10_inbox/release/` 下的提案 YAML 与验证指标摘要。
2. **一键原子合入（`merge_inbox_to_wiki.py`）**：
   * 按 `__` 前缀确定性定位 `corpora/20_wiki/` 目标文件（若 `proposal_type == "new_frame"` 则剥离 `evolution_meta` 后直接创建新文件）；
   * 对已有目标文件执行列表去重追加（`lexical_units` 或 `co_occurrence_routes`）；
   * 运行 `TaxonomyLoader` 对更新后的 `corpora/20_wiki/` 执行全量形式化校验（失败则自动回滚）；
   * 校验通过后，将 `release/` 下的提案文件及伴随 `evidence/*.json` 原子移入 `corpora/10_inbox/archived/merged/` 留痕。
