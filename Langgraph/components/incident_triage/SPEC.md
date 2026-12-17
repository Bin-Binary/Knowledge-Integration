---
artifact_id: spec__incident_triage__v1_to_v2_evolution_guide
title: incident_triage v1.0 → v2.0 增量演进改造指引
stage: release
layer: specification
domain: incident_triage
target_goal: 在零破坏性变更的前提下，以现有 components/incident_triage/ (v1.0) 为运行时底座，增量接入 corpora/20_wiki/ 模块化语料加载、DAG 级联上游剪枝与 corpora/10_inbox/ 未知自演进落盘闭环。
spec_ecosystem:
  base_runtime_spec: "incident_triage 架构与接口规格说明书 (v1.0.0)"
  online_semantics_spec: "SPEC_01_Triage_Runtime.md (轻量 FrameNet 与双路路由语义)"
  offline_evolution_spec: "SPEC_02_Taxonomy_Evolution.md (10_inbox/20_wiki 双库演进闭环)"
created_at: 2026-12-17
status: approved
---

# `incident_triage` v1.0 → v2.0 增量演进改造指引

## 1. 三份 SPEC 的全景关系与分工定位

三份文档并非互相替代或重复造轮子，而是共同构成**“引擎内核 + 领域本体 + 演化闭环”**的完整三层架构：

```text
┌─────────────────────────────────────────────────────────────────────────┐
│  [上层演进规范] SPEC_02_Taxonomy_Evolution.md                           │
│  定位：知识蒸馏与生命周期管理（异步 / 离线 / 持久化存储）                   │
│  职责：在线兜底写 10_inbox/debug -> 离线批验证晋升 release -> 合入 20_wiki │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ 产出聚合权威词典 (corpora/20_wiki/)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  [领域本体与语义规范] SPEC_01_Triage_Runtime.md                         │
│  定位：领域模型、目录结构与高级语义算法（轻量 FrameNet 范式）              │
│  职责：模块化 YAML 契约 (issues_categorize/noise_pool/relations) +      │
│        锚点滑动窗口切片 + DAG 上游根因剪枝 + 混合槽位填充                  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ 通过适配器编译为内存契约
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  [底层运行时骨架] incident_triage SPEC v1.0.0                           │
│  定位：物理零耦合的微服务级执行内核（同步 / 内存态 / 插件化 OCP）           │
│  职责：不可变黑板 TriageEnvelope + C1-C11 形式化校验 + PluginRegistry +  │
│        DIP 桥接协议 (KnowledgeBridgeProtocol / TriageLLMProtocol)       │
└─────────────────────────────────────────────────────────────────────────┘
```

### 1.1 职责边界对照表

| 架构关注点 | `incident_triage` v1.0（底座） | `SPEC_01`（语义增强） | `SPEC_02`（演进闭环） | v2.0 融合策略 |
| :--- | :--- | :--- | :--- | :--- |
| **工程骨架与耦合度** | 物理零耦合、不可变信封、插件自发现 | 要求模块化拆分、<200行/文件 | 读写物理隔离 | **完全保留 v1.0 骨架**，不改动核心协议签名 |
| **词典加载源** | 随包分发单一 `configs/taxonomy.json` | `corpora/20_wiki/` 分治目录树 | 定期从 `10_inbox` 合并更新 | **新增目录加载适配器**，向后兼容单文件 JSON |
| **级联多命中处理** | `CASCADE_CANDIDATES`（全部扁平输出待审卡） | 引入 `relations.yaml` DAG 裁剪下游派生错误 | — | **保留扁平兜底**，有拓扑边时优先上游剪枝，无边仍走扁平待审 |
| **未知日志演化** | `llm_clustering` 写入内存态 `diagnostics["llm_proposal"]` | 阶段 5 发射未知溢出事件 | `10_inbox/debug` 落盘 → `release` 批验证 → 合并 | **新增阶段插件 `inbox_emitter`**，消费 `llm_proposal` 持久化落盘 |

---

## 2. 零破坏性变更约束（Non-Breaking Guarantees）

为确保主系统现有集成方与已有单元测试 100% 兼容，v2.0 演进严格遵守以下三条铁律：
1. **既有接口签名零修改**：`TriageEngine.__init__`、`TriageEngine.triage()`、`KnowledgeBridgeProtocol`、`TriageLLMProtocol` 的既有必填参数与返回类型 `TriageEnvelope` 保持完全不变（新增能力均通过可选参数或插件注册接入）。
2. **形式化校验不变量（C1–C11）零削弱**：无论词典来自单一 `taxonomy.json` 还是 `corpora/20_wiki/` 目录树，最终均编译为 `FaultTaxonomyConfig` 实例并执行完整的 C1–C11 构造期校验。
3. **单文件 < 200 行红线**：所有新增能力均以**独立新文件（适配器 / 插件）**形式挂载，不向 `engine.py`、`taxonomy.py` 或 `deterministic_rule.py` 堆砌臃肿逻辑。

---

## 3. 四项增量演进改造明细（精确接口契约）

### 改造一：新增 `20_wiki` 分治目录加载适配器（`wiki_loader.py`）
* **目标**：在不修改 `FaultTaxonomyConfig` 模型的前提下，支持从 `corpora/20_wiki/` 目录树加载并组装分类配置。
* **新增文件**：`components/incident_triage/wiki_loader.py`（< 150 行）
* **接口契约**：
  ```python
  def load_taxonomy_from_wiki(wiki_dir: str | Path) -> FaultTaxonomyConfig:
      """读取 corpora/20_wiki/ 分治目录树并编译为不可变 FaultTaxonomyConfig（自动触发 C1-C11 校验）：
      1. noise_pool.yaml -> 映射为 noise_drop_patterns 与 low_discriminative_pool；
      2. issues_categorize/*.yaml -> 映射为 problem_types 与 convergence_rules；
      3. co_occurrence.yaml -> 映射为 cooccurrence_routes；
      4. relations.yaml (可选) -> 解析为拓扑边字典存入扩展字段或独立 RelationGraph。
      """
  ```
* **引擎接入（向后兼容）**：
  * 在 `TriageEngine.__init__` 中增加可选参数 `wiki_dir: Optional[str | Path] = None`。
  * 优先级：`taxonomy` 实例 > `wiki_dir` 目录加载 > `taxonomy_path` 单文件 > 包内默认 `configs/taxonomy.json`。

### 改造二：新增错误锚点滑动窗口预清洗算子（`window_slicer.py`）
* **目标**：解决超长构建日志噪声过多导致正则扫描耗时与 LLM 兜底上下文超限的问题（对齐 `SPEC_01` 阶段 1）。
* **新增文件**：`components/incident_triage/window_slicer.py`（< 100 行）
* **接口契约**：
  ```python
  def slice_error_windows(
      raw_log: str,
      *,
      anchor_regex: str = r"(?i)\b(ERROR|FAILED|Exception)\b",
      noise_patterns: Sequence[str] = (),
      window_radius: int = 10,
  ) -> List[Tuple[int, str]]:
      """返回按自然时序合并后的 (1_based_line_no, line_text) 高信噪比行列表：
      1. 过滤匹配 noise_patterns 的噪声行（保留原始 1-based 行号以满足 C4）；
      2. 定位错误锚点并扩展 ±window_radius 行；
      3. 执行区间合并（Interval Merging）消除重叠窗口。
      """
  ```
* **策略接入**：在 `deterministic_rule.py` 扫描前调用 `slice_error_windows`（若未命中任何错误锚点，安全回退为全量行扫描，保证零漏报）。

### 改造三：级联多命中上游剪枝增强（`deterministic_rule.py` 微调）
* **目标**：在 `CASCADE_CANDIDATES` 路径中引入 `relations.yaml` 有向图剪枝（对齐 `SPEC_01` 阶段 3）。
* **逻辑契约**：
  1. 当命中多个 `problem_type` 且存在已加载的 `relations`（`Causative` / `Precedes` 有向边）时，若存在从候选大类 `U` 到候选大类 `V` 的有向路径，则将派生下游大类 `V` 移入 `diagnostics["pruned_downstream_types"]` 并从活跃候选集剔除；
  2. 若剪枝后仅剩 **1 个** 大类，将 `route_path` 升级为 `DIRECT_LOCKED`；
  3. 若剪枝后仍剩 **≥ 2 个** 无因果关联的大类，**无缝退回 v1.0 原有的 `CASCADE_CANDIDATES` 扁平升序输出与人工待审卡机制**。

### 改造四：新增未知自演进落盘阶段插件（`stages/inbox_emitter.py`）
* **目标**：复用 v1.0 的 `TriageStageRegistry` 插件机制，将 `llm_clustering` 产出的内存态提案持久化写入 `corpora/10_inbox/debug/`（对齐 `SPEC_02` 阶段 3）。
* **新增文件**：`components/incident_triage/stages/inbox_emitter.py`（< 150 行）
* **插件契约**：
  ```python
  @TriageStageRegistry.register("inbox_emitter", description="将未知日志的 AI 聚类提案持久化写入 10_inbox/debug")
  class InboxEmitterStage:
      stage_id = "inbox_emitter"

      def __init__(self, inbox_dir: Optional[str | Path] = None) -> None:
          self._inbox_dir = Path(inbox_dir) if inbox_dir else None

      def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
          """仅当 inbox_dir 已配置、route_path == UNKNOWN_NEEDS_AI 且 diagnostics 含 llm_proposal 时触发：
          1. 计算归一化正则短哈希 <sig>，生成 <target_stem>__<sig>.yaml；
          2. 写入或原地累加 sample_size 至 10_inbox/debug/{issues_categorize|co_occurrence}/；
          3. 同步追加错误切片存证至 10_inbox/debug/evidence/<target_stem>__<sig>.json；
          4. 在 envelope.diagnostics['inbox_proposal_id'] 中记录提案 ID 后返回新信封。
          """
  ```
* **流水线挂载**：在 `pipeline.json` 的 `stages` 列表末尾追加 `"inbox_emitter"`；当外部未注入 `inbox_dir` 时，插件自动空操作透传（No-Op），保证无存储依赖环境下的纯粹性。

---

## 4. 离线治理工具边界（独立于在线运行包）

离线批验证（`10_inbox/debug` → `10_inbox/release`）与人工原子合入（`10_inbox/release` → `corpora/20_wiki`）属于低频运维管理动作，**严禁混入 `components/incident_triage/` 运行时包内**，统一收口至 `scripts/` 目录：
* `scripts/init_inbox_dirs.py` & `scripts/init_wiki_dirs.py`：双库目录与模板初始化；
* `scripts/verify_inbox_batch.py`（离线批验证器）：加载 `corpora/20_wiki` + Overlay 挂载 `10_inbox/debug` 提案，执行形式化校验、存证样本召回验证（`>= 90%`）与黄金集零退化回归（`drift == 0%`），通过后晋升至 `10_inbox/release`；
* `scripts/merge_inbox_to_wiki.py`（人工审批合入）：按 `__` 前缀原子合并 `10_inbox/release` 提案至 `corpora/20_wiki`，执行全量 C1–C11 校验并归档至 `10_inbox/archived/merged/`。
