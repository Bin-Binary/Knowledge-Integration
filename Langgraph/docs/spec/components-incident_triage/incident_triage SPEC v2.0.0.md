---
artifact_id: spec__incident_triage__v2_unified_architecture
title: incident_triage v2.0 统一架构与接口规格说明书（合并终版）
stage: release
layer: specification
domain: incident_triage
version: "2.0.0"
target_goal: 在保留 v1.0 物理零耦合、不可变黑板与 C1-C11 形式化校验底座的前提下，确立内核彻底无状态化（半开放 problem_type）、预编译正则双路匹配、可选 DAG 上游根因剪枝，以及通过 TriageEvolutionBridgeProtocol 对接 10_inbox/20_wiki 双库与 internal_knowledge 问题驱动闭环的统一架构。
consolidated_from:
  - "incident_triage SPEC v1.0.0"
  - "SPEC_01_Triage_Runtime.md"
  - "SPEC_02_Taxonomy_Evolution.md"
created_at: 2026-12-17
status: approved
---

# `incident_triage` v2.0 统一架构与接口规格说明书

## 1. 领域边界与三层落地形态

### 1.1 领域使命
`incident_triage` 是一条**彻底无状态（Stateless）、物理零耦合**的故障分诊流水线，覆盖从日志切片到知识演进的完整闭环：
1. **噪声过滤与锚点切片**：剔除运维噪声行，支持按错误锚点（`ERROR`/`FAILED`/`Exception`）执行 ±10 行滑动窗口区间合并；
2. **细粒度半开放定界**：以细粒度 `problem_type`（如 `artifact_missing`、`compile_error`、`link_error`）为分类单元，内核不硬编码任何具体故障枚举，所有类型定义均由外部词典注入；
3. **Core 多规则累加归因**：匹配 `convergence_rules` 产出结构化 `core_fields`；
4. **知识库修复建议**：通过 `KnowledgeBridgeProtocol` 检索外部知识库（对接 `internal_knowledge.fast_retrieve`）；
5. **下游动作路由**：生成 `DownstreamActionDirective`；
6. **双生命周期自演进闭环**：通过 `TriageEvolutionBridgeProtocol` 将在线低置信提案落盘 `10_inbox/debug/`（生命周期 1），并委托外部知识库/规划代理执行问题驱动的实战校验与晋升（生命周期 2）。

### 1.2 物理零耦合与三层落盘边界
* **`components/incident_triage/`（核心运行时包）**：严禁 `import` 主系统的 `components.*`、`graphs.*`、`app.*`、`schemas.*`、`infra.*`、`protocols.*`；内部仅允许标准库、`pydantic`、`pathlib`（可选 `pyyaml` 用于目录加载器），单文件严格 **< 200 行**。
* **`corpora/`（宿主数据目录，外部路径注入）**：
  * `corpora/20_wiki/`：正式权威词典库（对在线内核只读）；
  * `corpora/10_inbox/{debug, release, archived}`：增量提案缓冲区，**是所有新 `problem_type` 与新指纹正则的唯一合法入口**。
* **`app/adapters/` & `scripts/`（宿主集成与运维层）**：桥接 `internal_knowledge` 引擎与人工原子合入脚本，不混入分诊核心包。

### 1.3 包内模块清单（v2.0 完整结构，均 < 200 行）

| 文件 | 状态 | 职责 |
| :--- | :--- | :--- |
| `contracts.py` | 修订 | 不可变基类、信封模型、`KnowledgeBridgeProtocol`、`TriageLLMProtocol`、新增 `TriageEvolutionBridgeProtocol` |
| `taxonomy.py` | 修订 | `FaultTaxonomyConfig`（补充可选 `relations` 拓扑边定义）、C1–C11 + 弱词正则合法性 + DAG 无环校验 |
| `pipeline_config.py` | 保留 | `PipelineConfig` / `ActionRule` 与 JSON 加载器 |
| `wiki_loader.py` | **新增** | 目录加载适配器：读取外部 `corpora/20_wiki/` 分治 YAML 并编译为不可变 `FaultTaxonomyConfig` |
| `window_slicer.py` | **新增** | 错误锚点（±10 行）滑动窗口切片与区间合并纯算子 |
| `registry.py` | 保留 | `PluginRegistry`（自动发现与签名依赖注入） |
| `engine.py` | 修订 | `TriageEngine`：支持可选 `wiki_dir` 与 `evolution_bridge` 注入（保持既有签名零破坏） |
| `stages/coarse_classify.py` | 保留 | 粗粒度定界阶段（驱动策略链） |
| `stages/kb_advisor.py` | 保留 | 知识库建议检索阶段 |
| `stages/post_route_action.py` | 保留 | 下游动作指令路由阶段 |
| `stages/evolution_emitter.py` | **新增** | 演进发射阶段插件：消费 `llm_proposal`，调用 `TriageEvolutionBridgeProtocol` 落盘 `10_inbox/debug/` 并委托实战校验 |
| `strategies/deterministic_rule.py` | 修订 | 弱词池升级为预编译正则匹配；`CASCADE_CANDIDATES` 增加可选 DAG 上游根因剪枝；`ConvergenceRule` 改为多规则叠加 |
| `strategies/llm_clustering.py` | 修订 | 输入改为错误切片（非全量 `raw_log`）；提示词支持 `append_pattern` 与 `new_problem_type` 双模式提案 |

---

## 2. 形式化逻辑约束规范（C1–C12）

记：`H` = 高区分度指纹正则集，`L` = 低区分度弱词正则池，`N` = 噪声丢弃正则集，`P` = 已定义 `problem_type` 集合，`R` = 共现路由集合，`E` = 框架关系有向边集合。

### 2.1 构造期不变量（`FaultTaxonomyConfig` 加载即校验，违反抛 `ValueError`）
* **C1（高区分度满射）**：`∀ p ∈ P, ∃ h ∈ H : f(h) = p`（每类至少 1 条强指纹，且 `problem_type` 全局唯一）。
* **C2（共现歧义词子集闭合）**：`∀ r ∈ R, r.ambiguous_tokens ⊆ L`。
* **C3（指纹唯一归类）**：`∀ h ∈ H`，`h` 仅归属于唯一 `problem_type`（单射消歧）。
* **C5（高低区分度互斥）**：`H ∩ L = ∅`（且 `L` 中所有词元均需通过 `re.compile` 合法性校验）。
* **C6（类内指纹无重复）**：`∀ p ∈ P`，`p.patterns` 内部两两不等。
* **C7（噪声严格隔离）**：`N ∩ H = ∅ ∧ N ∩ L = ∅`；弱词单独出现永不产生候选。
* **C9（滑窗合法性）**：`∀ r ∈ R, r.window_lines ≥ 1`。
* **C10（共现上下文词子集闭合）**：`∀ r ∈ R, r.context_tokens ⊆ L`。
* **C11（共现目标合法性）**：`∀ r ∈ R, r.problem_type ∈ P ∧ r.ambiguous_tokens ≠ ∅`。
* **C12（拓扑关系无环性，v2.0 新增）**：`relations` 构成的 `Causative` / `Precedes` 有向图必须为 DAG（无环），且端点均属于 `P`。

### 2.2 运行期约束
* **C4（首现行号确定性）**：候选保留原始 1-based 行号，按 `(first_seen_line, problem_type)` 升序排列。
* **C8（局部滑窗触发）**：共现仅在 `|line(ctx) - line(amb)| ≤ window_lines` 时触发。

---

## 3. 核心数据契约与三组桥接协议 (`contracts.py`)

### 3.1 不可变黑板信封 (`TriageEnvelope`)
继承 `TriageImmutableModel`（`frozen=True, extra="forbid"`），所有状态推进通过 `evolve(**updates)` 返回新实例：
* `incident_id` / `raw_log` / `source`
* `classification: Optional[ClassificationOutcome]`
* `repair_suggestions: List[RepairSuggestion]`
* `action_directive: Optional[DownstreamActionDirective]`
* `diagnostics: Dict[str, Any]`（记录 `pruned_downstream_types`、`llm_proposal`、`inbox_proposal_id` 等可解释性溯源）
* `stage_trace: List[str]`

### 3.2 对外三组最小桥接协议（DIP）

```python
@runtime_checkable
class KnowledgeBridgeProtocol(Protocol):
    def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]: ...
    def save_debug_card(self, payload: Dict[str, Any]) -> str: ...

@runtime_checkable
class TriageLLMProtocol(Protocol):
    def generate_structured_json(self, system_prompt: str, user_content: str) -> Dict[str, Any]: ...

@runtime_checkable
class TriageEvolutionBridgeProtocol(Protocol):
    """演进闭环桥接协议（v2.0 新增）：隔离底层分诊内核与外部 inbox 存储 / 离线问题驱动校验系统"""

    def emit_debug_proposal(self, payload: Dict[str, Any]) -> str:
        """生命周期 1：将在线 LLM 兜底产出的规则草案与错误切片写入 10_inbox/debug/，返回 proposal_id"""
        ...

    def delegate_verification(self, proposal_id: str, problem_context: Dict[str, Any]) -> str:
        """生命周期 2（委托模式）：向下游知识库/规划代理派发问题驱动的实战校验任务，返回 task_id"""
        ...
```

---

## 4. 运行时流水线与核心算法升级

### 4.1 确定性分类与级联剪枝 (`deterministic_rule.py`)
1. **错误锚点滑动窗口预切片（`window_slicer.py`）**：
   * 过滤匹配 `N` 的噪声行（保留原始 1-based 行号）；
   * 定位 `(ERROR|FAILED|Exception)` 锚点行，扩展 `±10` 行并执行**区间合并（Interval Merging）**（若全文无锚点则回退全量行扫描）。
2. **双路预编译正则扫描**：
   * 高区分度路：`H` 正则匹配，捕获命名实体 `groupdict()`；
   * 低区分度路：`L` 预编译正则匹配（支持 `\d+` 等模式），记录命中行号。
3. **四级路由与 DAG 级联剪枝**：
   * `len(hits) == 1` → `DIRECT_LOCKED`；
   * `len(hits) >= 2` → 若配置了 `relations` DAG，先裁剪存在上游 `Causative`/`Precedes` 路径的下游派生类（记入 `diagnostics["pruned_downstream_types"]`）：
     * 若剪枝后仅剩 **1 类** → 升级为 `DIRECT_LOCKED`；
     * 若剪枝后仍剩 **≥2 类**无因果关联 → 保持 `CASCADE_CANDIDATES` 扁平升序排列并生成人工待审卡；
   * 无强命中 → 局部滑窗共现匹配 → `COOCCURRENCE_FALLBACK`；
   * 均未命中 → `UNKNOWN_NEEDS_AI`（输出最多 10 条报错窗口片段至 `unknown_fragments`）。
4. **Core 多规则累加收敛**：
   * 先加载 `low_token_patterns == []` 的默认 `core_fields`；
   * 再将所有命中的 `low_token_patterns` 特化规则按 `len(low_token_patterns)` **升序逐条 `merged.update(rule.core_fields)`**，避免多修饰词同时命中时属性互相覆盖丢失。

### 4.2 双生命周期自演进闭环（`llm_clustering.py` + `evolution_emitter.py`）

```text
[UNKNOWN_NEEDS_AI]
   │
   ├─► 生命周期 1（在线低置信推演与落盘，同步/轻量）
   │     1. llm_clustering 仅消费 unknown_fragments（切片上下文，非全量 raw_log）与现有 problem_type 列表；
   │     2. 输出提案 JSON: {"proposal_type": "append_pattern" | "new_problem_type",
   │                        "problem_type": str, "patterns": [str], "core_fields": dict, "summary": str}；
   │     3. evolution_emitter 阶段调用 bridge.emit_debug_proposal(...)：
   │        按 <problem_type>__<sig>.yaml 写入 corpora/10_inbox/debug/issues_categorize/
   │        并存证错误切片至 corpora/10_inbox/debug/evidence/<problem_type>__<sig>.json（标注低置信）。
   │
   └─► 生命周期 2（问题驱动实战校验与晋升，异步委托模式）
         1. 当同簇提案 sample_size 达到阈值（或由定时任务触发），调用 bridge.delegate_verification(...)；
         2. 宿主适配器构造问题驱动任务（PipelineEnvelope(problem=...)）委托给 internal_knowledge.execute()
            或 plan_solve_agent，享受预算反射与知识图谱沉淀红利，在受控环境中执行沙盒召回与零退化回归；
         3. 校验通过后晋升至 corpora/10_inbox/release/，最终由人工审批执行 merge_inbox_to_wiki.py 合入 20_wiki/。
```

---

## 5. 双库目录契约（外部注入，物理隔离）

```text
corpora/
  ├── 10_inbox/                                         # 增量补丁演进缓冲区（唯一新类型定义入口）
  │     ├── debug/{issues_categorize, co_occurrence, evidence}
  │     ├── release/{issues_categorize, co_occurrence, evidence}
  │     └── archived/{merged, rejected}/{issues_categorize, co_occurrence, evidence}
  │
  └── 20_wiki/                                          # 正式权威词典库（对分诊内核只读）
        ├── noise_pool.yaml                             # 映射 noise_drop_patterns & low_discriminative_pool
        ├── relations.yaml                              # 映射因果/先后 DAG 拓扑边
        ├── co_occurrence.yaml                          # 映射 cooccurrence_routes
        └── issues_categorize/<problem_type>.yaml       # 映射 ProblemTypeDefinition & convergence_rules
```

* **双下划线确定性寻址**：`10_inbox` 提案统一命名为 `<problem_type>__<6位哈希>.yaml`，合并工具直接按 `__` 前缀定位 `20_wiki/issues_categorize/<problem_type>.yaml` 执行去重追加与 C1–C12 全量校验。

---

## 6. 宿主系统集成示例（零破坏性向后兼容）

```python
# 1. 保持 v1.0 默认零外部依赖用法（完全兼容）
engine_standalone = TriageEngine()

# 2. v2.0 注入外部 20_wiki 目录与演进桥接适配器
engine_v2 = TriageEngine(
    wiki_dir="corpora/20_wiki",
    knowledge_bridge=adapter,      # 对接 internal_knowledge.fast_retrieve
    llm_client=structured_llm,     # 对接结构化 LLM
    evolution_bridge=adapter,      # 对接 10_inbox/debug 落盘 & internal_knowledge.execute 委托校验
)
envelope = engine_v2.triage(raw_log=build_log, incident_id="CI-20261217-01")
```
