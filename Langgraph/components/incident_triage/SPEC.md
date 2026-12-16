# `incident_triage` 架构与接口规格说明书（SPEC）

> 领域包：`components/incident_triage/`
> 定位：**构建与流水线故障分诊引擎**（Build & Pipeline Incident Triage Engine）
> 版本：1.0.0　｜　契约：不可变 Pydantic 模型 + `typing.Protocol` 依赖倒置

---

## 1. 领域边界与定位

### 1.1 领域使命

`incident_triage` 是一条**完全自治**的故障分诊流水线：从群聊/构建日志原文（`raw_log`）出发，完成

1. **噪声清洗**：剔除 `修复超时` 一类“已处理/无信息量”的运维噪声行；
2. **粗粒度定界**：用高区分度指纹（high-discriminative fingerprint）把故障收敛到有限的大类（`problem_type`）；
3. **Core 归因**：匹配 `convergence_rules` 产出结构化 `core_fields`（失败域、组件、动作提示等）；
4. **知识库修复建议**：按 `problem_type` + 实体检索外部知识库（`KnowledgeBridgeProtocol`）；
5. **下游动作路由**：生成 `DownstreamActionDirective`（派发修复任务 / 写人工待审卡 / 升级 AI 聚类）；
6. **未来自动修复预留**：`RepairSuggestion.mode` 预留 `auto_fix` 扩展点（本版本仅 `advise_only`）。

### 1.2 零外部业务包耦合原则（物理零耦合）

- 本包**严禁** `import` 主系统的 `components.*`、`graphs.*`、`app.*`、`schemas.*`、`infra.*`、`protocols.*`；
- 内部仅允许：Python 标准库、`pydantic`、`pathlib`；
- 包内模块之间**只使用相对导入**（`from .contracts import ...`），因此把整个 `components/incident_triage/` 目录拷到任意工程（甚至作为顶层包 `incident_triage/`）均可独立运行；
- 对外部系统的依赖全部收敛为**桥接协议**（`KnowledgeBridgeProtocol` / `TriageLLMProtocol`），由外部注入适配器实现（依赖倒置 DIP）。

### 1.3 内聚约束

| 约束项 | 规则 |
| --- | --- |
| 配置内聚 | 默认配置 `configs/taxonomy.json`、`configs/pipeline.json` 随包分发；构造函数可传外部路径覆盖 |
| 文件粒度 | 单个 `.py` 文件 < 200 行 |
| 可拔插 | 阶段算子、分类策略均通过注册中心自发现，支持 OCP 横向扩展 |

模块清单（实现与 SPEC 一一对应，均满足 < 200 行）：

| 文件 | 职责 |
| --- | --- |
| `contracts.py` | 不可变基类 `TriageImmutableModel`、桥接协议、领域协议、信封与结果契约 |
| `taxonomy.py` | `FaultTaxonomyConfig` 等分类配置模型与 C1–C11 构造期校验（独立成文件以控制行数） |
| `pipeline_config.py` | `PipelineConfig` / `ActionRule` 与 `load_taxonomy` / `load_pipeline` 加载器 |
| `registry.py` | `PluginRegistry`（阶段/策略注册、`discover()` 自发现、构造签名依赖注入） |
| `engine.py` | `TriageEngine`：加载内聚配置、按拓扑串联阶段、`default_config_dir()` 路径解析 |
| `stages/` | `coarse_classify.py` / `kb_advisor.py` / `post_route_action.py` |
| `strategies/` | `deterministic_rule.py` / `llm_clustering.py` |
| `configs/` | `taxonomy.json` / `pipeline.json`（默认随包分发） |

---

## 2. 形式化逻辑约束规范（11 条）

记：

- `H` = 全部高区分度指纹集合（`problem_types[*].patterns` 的正则字符串并集）；
- `L` = 低区分度词元池（`low_discriminative_pool`）；
- `N` = 噪声丢弃模式（`noise_drop_patterns`）；
- `P` = 已定义大类集合（`problem_types[*].problem_type`）；
- `f: H → P` = 指纹到大类的映射（由 `problem_types` 结构隐式定义）；
- `R` = 共现路由集合（`cooccurrence_routes`）。

### 2.1 配置期约束（`FaultTaxonomyConfig` 构造即校验，违反抛 `ValueError`）

| 编号 | 名称 | 形式化陈述 | 设计意图 |
| --- | --- | --- | --- |
| **C1** | 高区分度满射 | `∀ p ∈ P, ∃ h ∈ H : f(h) = p` | 任何大类都必须至少有一个可判定的强指纹，禁止“无法命中却存在”的类别 |
| **C2** | 共现歧义词子集闭合 | `∀ r ∈ R, r.ambiguous_tokens ⊆ L` | 歧义词只能来自低区分度池，禁止把强指纹当作弱证据使用 |
| **C3** | 指纹唯一归类（单值映射） | `∀ h ∈ H`，`h` 只出现在一个 `problem_type` 下 | 同一指纹不得同时激活两个大类，保证消歧 |
| **C5** | 高低区分度互斥划分 | `H ∩ L = ∅` | 强/弱证据集合严格互斥，防止“既强又弱”的双重语义 |
| **C6** | 类内指纹无重复（一对一） | `∀ p ∈ P`，`p.patterns` 内部两两不等 | 与 C3 合并构成 `H ↔ (p,h)` 双射，杜绝重复命中放大 |
| **C7** | 低区分度噪声隔离 | `N ∩ H = ∅ ∧ N ∩ L = ∅` | 噪声词不得污染强指纹或弱词池；运行时弱词单独出现**永不**产生候选 |
| **C9** | 滑窗合法性 | `∀ r ∈ R, r.window_lines ≥ 1` | 保证滑窗距离有下界 |
| **C10** | 共现上下文词子集闭合 | `∀ r ∈ R, r.context_tokens ⊆ L` | 上下文词同样必须来自低区分度池 |
| **C11** | 共现目标合法性 | `∀ r ∈ R, r.problem_type ∈ P ∧ r.ambiguous_tokens ≠ ∅` | 共现路由必须指向真实存在的大类，且歧义词非空 |

### 2.2 运行期约束（策略/引擎保证）

| 编号 | 名称 | 形式化陈述 | 实现位置 |
| --- | --- | --- | --- |
| **C4** | 首现行号确定性 | 候选 `first_seen_line ∈ ℕ⁺`，且候选列表按 `(first_seen_line, problem_type)` 升序 | `deterministic_rule` 候选构建与级联排序 |
| **C8** | 局部滑窗触发 | 共现仅在 `|line(ctx) − line(amb)| ≤ window_lines` 时触发；超窗不触发 | `deterministic_rule._match_cooccurrence` |

> **C5 与 C7 的区别**：C5 约束“强/弱词集合”互斥；C7 额外约束“噪声丢弃集”与两者都互斥，并在运行期禁止弱词单独定级。

---

## 3. 黑板数据流与不可变契约（`TriageEnvelope`）

### 3.1 不可变基类

```python
class TriageImmutableModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
```

所有契约均为 frozen + forbid-extra，状态跃迁通过 `evolve(**updates)`（内部 `model_copy(update=...)`）返回**新对象**，禁止原地修改。

### 3.2 信封字段与阶段增量填充

| 字段 | 类型 | 初始值 | 由谁填充 |
| --- | --- | --- | --- |
| `incident_id` | `str` | 必填 | 构造者 |
| `raw_log` | `str` | 必填 | 构造者（群聊/构建日志原文） |
| `source` | `str` | `""` | 构造者（来源 URL / 渠道） |
| `classification` | `Optional[ClassificationOutcome]` | `None` | `coarse_classify` |
| `repair_suggestions` | `List[RepairSuggestion]` | `[]` | `kb_advisor` |
| `action_directive` | `Optional[DownstreamActionDirective]` | `None` | `post_route_action` |
| `diagnostics` | `Dict[str, Any]` | `{}` | 任意阶段增量写入（追踪/提案） |
| `stage_trace` | `List[str]` | `[]` | 每个阶段追加自身 `stage_id` |

### 3.3 核心结构

- `RootCauseCandidate`：`problem_type`、`category`、`matched_pattern`、`first_seen_line`、`extracted_entities`、`evidence_lines`、`confidence`；
- `ClassificationOutcome`：`route_path`（四级枚举）、`candidates`、`core_fields`、`unknown_fragments`、`strategy_id`、`rationale`；
- `RepairSuggestion`：`problem_type`、`summary`、`solutions`、`mode`（`advise_only` / `auto_fix`，预留）、`auto_fix_ready`；
- `DownstreamActionDirective`：`directive`、`matched_action_id`、`requires_human_review`、`human_review_card_id`、`notes`；
- `KnowledgeSolution`：`solution_id`、`title`、`content`、`score`。

### 3.4 状态流转

```text
TriageEnvelope(raw_log)
  └─[coarse_classify]→ classification 填充（route_path + candidates + core_fields）
      └─[kb_advisor]→ repair_suggestions 填充
          └─[post_route_action]→ action_directive 填充
```

阶段按 `pipeline.json.stages` 的拓扑顺序执行；任一阶段异常即中断（Fail-Fast），不做静默吞错。

---

## 4. 三级路由与级联扁平收口算法

### 4.1 四级 `route_path`

| 路由 | 触发条件 | 候选形态 | 后续动作（默认 pipeline） |
| --- | --- | --- | --- |
| `DIRECT_LOCKED` | 高区分度指纹命中且**仅一个** `problem_type` | 该大类的候选（含合并实体） | 按 `problem_type` + `core_fields` 路由修复任务 |
| `CASCADE_CANDIDATES` | 高区分度指纹命中**多个**大类 | **放弃跨大类因果推理**，全部候选按 `first_seen_line` 升序**扁平**输出 | 写人工待审卡（`emit_human_review_card`） |
| `COOCCURRENCE_FALLBACK` | 无任何高区分度命中，且某共现路由在局部滑窗内成立 | 由路由 `problem_type` 构造单候选 | 软诊断 / 人工确认 |
| `UNKNOWN_NEEDS_AI` | 以上均未命中 | 空候选 + `unknown_fragments`（报错行片段） | 升级 AI 聚类反哺 |

### 4.2 级联扁平收口（关键设计）

当一条日志同时包含多个大类的强指纹（例如编译缺头 + 链接未定义符号 + 找不到库），**不做**“编译失败必然导致链接失败”的跨大类因果链推理，而是：

1. 每个大类聚合出**一个**候选（`first_seen_line = min(命中行号)`，实体由命名捕获组合并）；
2. 全量候选按 `(first_seen_line, problem_type)` 升序**扁平**排列；
3. `core_fields` 取**排序后第一候选**（primary）的收敛结果；
4. 下游只做“待审卡”而非自动派发，避免错误因果推断引发误修。

### 4.3 确定性分类算法（`deterministic_rule`）

```text
1. 逐行扫描 raw_log（保留原始 1-based 行号）
2. 噪声行（匹配 N）跳过扫描
3. 双路扫描：
   a) 高区分度路：编译全部 problem_types.patterns 正则，记录 (problem_type, pattern, line, groupdict)
   b) 低区分度路：记录 L 中各词元的出现行号
4. 路由：
   - 命中 1 个 problem_type  → DIRECT_LOCKED
   - 命中 ≥2 个 problem_type → CASCADE_CANDIDATES（扁平升序）
   - 无强命中 → 逐条共现路由求“最近行距”，≤ window_lines 则 COOCCURRENCE_FALLBACK
   - 否则 → UNKNOWN_NEEDS_AI（报错行片段，最多 10 条）
5. Core 收敛：
   - 对目标 problem_type，优先匹配 low_token_patterns 全命中的“精确共现行”规则（取最具体者）
   - 未命中则回退 low_token_patterns == [] 的默认兜底行
   - 合并：default_core_fields ← specific_core_fields（后者覆盖前者）
```

### 4.4 共现滑窗

- 仅使用 `L` 中的词元（C2/C10）；
- `distance = |line(context_token) − line(ambiguous_token)|`，取该路由内**最小**距离；
- `distance ≤ window_lines` 才触发（C8），严格防止“第 1 行 pip、第 100 行 Timeout”式跨窗口误报。

---

## 5. 插件化扩展指南（OCP）

### 5.1 新增流水线阶段（`stages/*.py`）

```python
# components/incident_triage/stages/log_fetcher.py
from ..registry import TriageStageRegistry
from ..contracts import TriageEnvelope

@TriageStageRegistry.register("log_fetcher", description="从群聊 URL 抓取原始日志")
class LogFetcherStage:
    stage_id = "log_fetcher"

    def __init__(self, fetcher=None):        # 依赖按签名自动注入
        self._fetcher = fetcher

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        ...
```

只需在 `pipeline.json.stages` 中加入 `"log_fetcher"`，`TriageStageRegistry.discover()` 会用 `pkgutil` 扫描 `stages/` 目录自动加载该模块，**无需改动引擎**。
同理可新增 `auto_remediator.py`（自动提 MR），消费 `repair_suggestions` 中 `mode="auto_fix"` 的建议。

### 5.2 新增分类策略（`strategies/*.py`）

```python
from ..registry import ClassifierStrategyRegistry
from ..contracts import TriageEnvelope
from ..taxonomy import FaultTaxonomyConfig

@ClassifierStrategyRegistry.register("embedding_cluster", description="向量聚类兜底")
class EmbeddingClusterStrategy:
    strategy_id = "embedding_cluster"

    def __init__(self, taxonomy: FaultTaxonomyConfig, embedder=None):
        ...

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        ...
```

将策略 id 追加到 `pipeline.json.classifier_chain` 即生效；链式后写覆盖，内置策略约定“仅在 `UNKNOWN_NEEDS_AI` 时介入”。

### 5.3 配置横向扩展（零代码）

| 目标 | 修改位置 |
| --- | --- |
| 新增故障大类 | `taxonomy.json.problem_types` 追加（必须至少 1 条强指纹，C1） |
| 新增强指纹/命名实体 | 对应 `patterns` 追加正则，命名捕获组会自动进入 `extracted_entities` |
| 新增弱词 | `low_discriminative_pool` 追加（不得与 `H`/`N` 冲突，C5/C7） |
| 新增共现路由 | `cooccurrence_routes` 追加（`ambiguous_tokens`/`context_tokens` ⊆ `L`，C2/C10） |
| 新增 Core 收敛 | `convergence_rules` 追加（保留每类唯一 `low_token_patterns == []` 兜底行） |
| 新增下游动作 | `pipeline.json.post_classification_actions` 追加匹配条件与指令 |
| 新增阶段/策略链 | `pipeline.json.stages` / `classifier_chain` |

### 5.4 外部路径覆盖

```python
engine = TriageEngine(
    taxonomy_path="/etc/triage/taxonomy.json",
    pipeline_path="/etc/triage/pipeline.json",
)
# 或直接注入已校验对象
engine = TriageEngine(taxonomy=my_taxonomy, pipeline=my_pipeline)
```

---

## 6. 未来主系统集成预留接口

本包对外仅暴露两个**最小桥接协议**，主系统集成时只需在 `app/container.py` 等处提供适配器并注入，**无需修改本包任何代码**。

### 6.1 `KnowledgeBridgeProtocol`

```python
@runtime_checkable
class KnowledgeBridgeProtocol(Protocol):
    def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]: ...
    def save_debug_card(self, payload: Dict[str, Any]) -> str: ...
```

- `search_solutions`：由 `kb_advisor` 调用，入参为“大类 + 实体 + 首条证据”拼装的检索 query；
- `save_debug_card`：由 `post_route_action` 在命中 `emit_human_review_card` 动作时调用，返回待审卡 ID；
- 适配器示例：包装主系统 `InternalKnowledgeEngineProtocol.fast_retrieve` 与 wiki 写卡能力。

### 6.2 `TriageLLMProtocol`

```python
@runtime_checkable
class TriageLLMProtocol(Protocol):
    def generate_structured_json(self, system_prompt: str, user_content: str) -> Dict[str, Any]: ...
```

- 由 `llm_clustering` 调用，仅在 `UNKNOWN_NEEDS_AI` 时介入；
- 期望返回：`{"problem_type": str, "patterns": [str], "summary": str}`，用于拟议新指纹（写入 `diagnostics["llm_proposal"]`，不自动修改 `taxonomy`）；
- 未注入时**安全降级**：原样返回信封，不抛错、不阻塞流水线。

### 6.3 注入示例

```python
engine = TriageEngine(
    knowledge_bridge=MyKnowledgeAdapter(engine),
    llm_client=MyStructuredLLMAdapter(llm),
)
envelope = engine.triage(raw_log=chat_text, incident_id="INC-42", source="group://build")
```

> 集成方只依赖本包导出的协议与 `TriageEnvelope` 契约；本包对主系统保持 100% 物理零耦合。