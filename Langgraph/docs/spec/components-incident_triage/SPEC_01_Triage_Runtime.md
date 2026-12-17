---
artifact_id: spec__log_triage__framenet_declarative_engine
title: 日志智能分诊引擎架构与实现规范 (SPEC_01)
stage: release
layer: specification
domain: log_triage
target_goal: 制定基于轻量级 FrameNet（框架语义学）的声明式在线日志分诊运行时规范，替代硬编码瀑布流（cp2_quick.py），实现“确定性双路词元激活 -> 拓扑图上游根因剪枝 -> 混合槽位填充 -> 未知在线兜底发射”的完整在线链路，并与 SPEC_02 自演进闭环解耦对接。
baseline_ref:
  - "cp2_quick.py:1481 (_post_process_log)"
  - "单条日志分析链改造.md"
taxonomy_ref:
  - "issues_category.md (构建问题分类与一阶形式化约束)"
  - "FrameNet 1.7 Data Structure (Frame / FE / LU / frRelation)"
downstream_ref:
  - "SPEC_02_Taxonomy_Evolution.md (日志分类词典未知自演进闭环规范)"
created_at: 2026-12-17
status: approved
archived_at: 2026-12-17          # 新增：归档/废弃日期
status: deprecated               # 修改：由 approved 改为 deprecated（已废弃）或 archived（已归档）
superseded_by: "incident_triage SPEC v2.0.0.md"   # 新增：指向替代它新规范的 artifact_id 或文件名
deprecation_reason: "已合并" # 可选：简述原因
---

# 日志智能分诊引擎架构与实现规范 (`SPEC_01`)

## 1. 设计哲学与核心定位

本规范定义**在线分诊运行时（Online Deterministic Triage Runtime）**。引擎采用**工程化裁剪版 FrameNet（Lightweight FrameNet）**范式，将非结构化构建/运行日志转化为标准化的二维根因画像，并将未命中确定性词典的未知日志移交至下游自演进闭环（`SPEC_02`）。

### 1.1 概念映射契约

| FrameNet 概念 | 引擎实体 | 职责与边界 |
| :--- | :--- | :--- |
| **Frame (语义框架)** | 问题大类 (`FrameSpec`) | 独立 YAML 定义，描述一类故障的标准场景原型、核心因果及槽位结构。 |
| **Core FE (核心框架元素)** | 必填根因槽位 (`CoreSlot`) | 决定问题归属的必要条件（如 `Conflict_Type` + `Target_Component`），枚举值封闭可控。 |
| **Peripheral FE (外围元素)** | 选填上下文槽位 (`PeripheralSlot`) | 补充排障上下文（如 `Trigger_Source`、`Blocked_Stage`），不改变问题定性。 |
| **LU (词元单元, Lexical Unit)** | 表征词元 (`LexicalUnit`) | 分为**高区分度 LU**（强激活单射指纹）与**低区分度 LU**（弱激活多义噪声/共现修饰词）。 |
| **Frame Relation (`frRelation`)** | 框架关系有向图 (`RelationGraph`) | 显式定义框架间的 `Causative`（因果触发）、`Precedes`（阶段先后）与 `Inherits`（父子继承）拓扑边，用于多 Frame 激活时的上游根因剪枝。 |

### 1.2 核心架构原则
1. **声明式配置与运行时只读隔离**：所有词元、槽位枚举与拓扑关系全量外置为模块化配置文件；在线分诊运行时对 `config/taxonomy/` 严格只读，任何动态学习产物只能写入 `10_inbox/debug/`（由 `SPEC_02` 治理）。
2. **形式化约束启动期 Fail-Fast**：引擎加载配置时执行 O(N) 静态校验（单射正交性、共现子集约束、有向无环图校验），非法配置在启动期即拦截报错。
3. **确定性优先，LLM 仅做受限选择题**：路由激活与级联消歧完全由确定性词典与图算法完成；LLM 仅在“已知框架槽位存在空缺”或“未知特征在线兜底”时介入，且输出受严格枚举 Schema 约束。

---

## 2. 模块化目录与配置契约 (`config/taxonomy/`)

采用类似 FrameNet 的**分治目录结构**（与 `SPEC_02` 的 `10_inbox/{debug, release}` 保持 1:1 镜像同构）：

```text
config/taxonomy/
  ├── noise_pool.yaml          # 全局低区分度表征池（多义噪声 + 直接丢弃词）
  ├── relations.yaml           # 框架间拓扑关系（Causative / Precedes / Inherits）
  ├── co_occurrence.yaml       # 跨框架共现降级路由表（仅限低区分度 LU 组合）
  └── frames/                  # 一类一文件，独立定义 Frame 与快捷填槽映射
        ├── build_dependency.yaml
        ├── code_concurrency.yaml
        └── compute_resource.yaml
```

### 2.1 `frames/<frame_id>.yaml` 契约示例
```yaml
frame_id: BUILD_DEPENDENCY_CONFLICT
display_name: 构建与依赖冲突
status: active # active | draft
causality: "构建/依赖解析异常 -> 编译链接/产物就位失败"

core_elements:
  Conflict_Type:
    required: true
    enum: [Artifact_Missing, Arch_Mismatch, Version_Conflict, ABI_API_Incompatible]
  Target_Component:
    required: true
    enum: [3rd_Party, Internal_Submodule, Toolchain, System_Shared_Lib]

peripheral_elements:
  Trigger_Source:
    enum: [MR/版本升级, 分支合并, 构建参数/架构切换, 制品库/镜像源变更]
  Blocked_Stage:
    enum: [依赖拉取, 编译, 链接, 打包部署, 构件测试]

# 高区分度 LU（满足单射约束：跨 Frame 严禁重复）
lexical_units:
  - id: lu_artget_not_exist
    pattern: "artget error.*source file not exist"
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party
  - id: lu_linker_lib_missing
    pattern: "cannot find -l.*"
    quick_fill:
      Target_Component: System_Shared_Lib
```

### 2.2 `relations.yaml` 契约示例
```yaml
relations:
  - source: COMPUTE_RESOURCE_BOTTLENECK
    target: BUILD_DEPENDENCY_CONFLICT
    type: Causative # source 引发 target（如 OOM 强杀导致编译/依赖中断）
    weight: 1.0
  - source: BUILD_DEPENDENCY_CONFLICT
    target: CODE_LOGIC_CONCURRENCY_DEFECT
    type: Precedes  # 构建阶段先于测试执行阶段
    weight: 0.8
```

---

## 3. 启动期形式化校验规范 (Load-Time Validation)

`TaxonomyLoader.load(dir_path)` 在初始化时必须强制校验以下 4 条不变量，任一失败抛出 `TaxonomyValidationError`：

1. **高区分度 LU 单射约束 (\(\forall S \in S_{high}, \exists! T \in \mathcal{T}\))**：扫描所有 `frames/*.yaml` 的 `lexical_units`，若相同 `pattern` 出现在不同 `frame_id` 中，立即报错阻断。
2. **互斥划分约束 (\(S_{high} \cap S_{low} = \emptyset\))**：校验所有高区分度 LU 的 `pattern` 未出现在 `noise_pool.yaml` 中。
3. **共现表子集约束 (\(\text{CoOccurrence} \subseteq S_{low}\))**：`co_occurrence.yaml` 中引用的所有核心多义词与上下文修饰词，必须在 `noise_pool.yaml` 中显式注册。
4. **拓扑图无环约束 (DAG Check)**：`relations.yaml` 中的 `Causative` 与 `Inherits` 边构成的有向图必须为 DAG（禁止循环因果）。

---

## 4. 运行时五阶段分诊流水线 (Runtime Pipeline)

输入：`raw_log: str`, `job_meta: dict`
输出：`TriageResult` 结构化对象

### 阶段 0：业务前置短路 (Pre-Triage Gate Short-Circuit)
* 保留原基线 `_check_gate_failure` 逻辑（如 CI 门禁拦截、权限配置错误）。若命中，直接构造 `TriageResult(status="GATE_BLOCKED", resolution_path="gate_short_circuit", ...)` 提前返回。

### 阶段 1：错误锚点滑动窗口切片 (Anchor-Triggered Sliding-Window Slicing)
1. **噪声行预过滤**：剔除匹配 `noise_pool.discard_patterns` 的非日志管理噪声行（如 `修复超时`）。
2. **锚点定位**：使用忽略大小写正则 `(ERROR|FAILED|Exception)` 扫描全文，记录所有命中行号 `anchor_lines`。
3. **窗口扩展与区间合并**：
   * 对每个 `idx` 生成闭区间 `[max(0, idx - 10), min(total_lines - 1, idx + 10)]`；
   * 按起始行号排序并执行**区间合并（Interval Merging）**，消除重叠行，按自然时序输出高信噪比切片列表 `windows: List[LogWindow]`（供后续正则扫描与 LLM 兜底共用）。

### 阶段 2：双路词元激活 (Dual-Track LU Activation)
在 `windows` 文本上并行执行编译好的正则集合匹配：
* **Track A（高区分度直达）**：匹配所有 `FrameSpec.lexical_units`，得到命中集合 `hit_high_lus` 及激活的候选框架集合 `active_frames: Set[str]`。
* **Track B（低区分度收集）**：匹配 `noise_pool.low_discriminative_tokens`，得到上下文词元集合 `hit_low_tokens: Set[str]`。
* **路由分支决策**：
  * **分支 2.1**：若 `len(active_frames) >= 1` → 进入 **阶段 3（拓扑消歧）**。
  * **分支 2.2**：若 `len(active_frames) == 0` → 查询 `co_occurrence.yaml`，若某条共现规则的 `ambiguous_patterns` 与 `context_any_patterns` 均在 `hit_low_tokens` 中命中，将对应的 `target_frame` 加入 `active_frames` 并进入 **阶段 3**。
  * **分支 2.3（未知在线兜底移交）**：若 `active_frames` 仍为空 → 移交 **阶段 5（在线兜底与自演进发射器）**。

### 阶段 3：拓扑图上游根因剪枝 (Topology Disambiguation)
当 `len(active_frames) > 1`（发生多帧级联报错）时，在 `RelationGraph` 上执行确定性剪枝：
1. **寻找上游根因**：对于集合中的任意两个框架 \(F_u, F_v \in \text{active\_frames}\)，若在 `relations.yaml` 中存在从 \(F_u\) 指向 \(F_v\) 的 `Causative`（因果）或 `Precedes`（阶段先后）有向路径，则认定 \(F_v\) 为下游派生现象，将其从根因候选集中剔除（剪枝）。
2. **收敛结果判定**：
   * 剪枝后若仅剩 **1 个** 框架 → 锁定为 `primary_frame`（`confidence_level="high"`）；
   * 剪枝后仍剩 **多个** 互不连通的框架 → 放弃无依据的跨大类猜测，如实输出 `primary_frame`（按命中 LU 权重排序首位）+ `candidate_frames`（扁平候选列表）。

### 阶段 4：混合框架元素填槽 (Hybrid Frame Element Slot Filling)
针对锁定的 `primary_frame`，填充 `Core` 必填槽位与 `Peripheral` 选填槽位：
1. **Step 4.1 确定性快捷填槽**：合并命中的 `LexicalUnit.quick_fill` 以及命中 `co_occurrence` 规则的 `default_core_fill`。
2. **Step 4.2 轻量弹性语义填槽（仅当 Core 槽位仍有空缺时触发）**：
   * 仅提取 `primary_frame` 的 `core_elements` 与 `peripheral_elements` 枚举定义 + `windows` 切片（通常 < 2KB），构造受限结构化输出请求（Structured Output / JSON Schema）调用轻量 LLM；
   * 强制模型从给定枚举值中选择填槽（禁止自由发挥），并执行 Pydantic 枚举校验；若校验失败或未配置 LLM，则回退使用 `FrameSpec` 默认兜底枚举值，确保 `Core` 必填字段 100% 完备。

### 阶段 5：在线未知兜底与自演进发射器 (Online Fallback & Evolution Emitter)
当阶段 2 未命中任何已知框架或共现规则时，调用遵循 **`SPEC_02` 契约** 的 `OnlineUnknownFallbackHandler` 适配器（保持分诊核心引擎对演进存储细节的无感知）：
1. **即时推演响应**：将 `windows` 切片与 `hit_low_tokens` 传入在线 LLM，生成带显式低置信标识（`confidence_level="low_unverified"`）的 `TriageResult`，确保前端即时获得诊断结果，不阻塞当前 CI 排障。
2. **异步同构落盘**：由适配器将 LLM 提炼的规则草案与原始错误窗口存证，按 1:1 同构目录契约回写至 **`10_inbox/debug/{frames, co_occurrence, evidence}`**（累加 `sample_size`），供 `SPEC_02` 离线受控批验证晋升至 `10_inbox/release/`。

---

## 5. 核心输出数据契约 (`TriageResult`)

```python
class TriageResult(BaseModel):
    job_name: str
    status: Literal[
        "RESOLVED",                  # 确定性命中（单一框架或拓扑剪枝后唯一）
        "AMBIGUOUS_CANDIDATES",      # 多框架并发无因果边，返回并列候选
        "FALLBACK_LOW_CONFIDENCE",   # 未知类型，由在线 LLM 兜底生成（已写入 10_inbox/debug）
        "GATE_BLOCKED"               # 前置业务门禁拦截
    ]
    confidence_level: Literal["high", "medium", "low_unverified"] = "high"
    primary_frame: Optional[str] = None          # 如 "BUILD_DEPENDENCY_CONFLICT"
    primary_frame_name: Optional[str] = None     # 如 "构建与依赖冲突"
    candidate_frames: List[str] =             # 级联剪枝后的并列候选大类
    core_elements: Dict[str, str] = {}           # 必填根因画像，如 {"Conflict_Type": "Artifact_Missing", "Target_Component": "3rd_Party"}
    peripheral_elements: Dict[str, str] = {}     # 选填上下文，如 {"Blocked_Stage": "依赖拉取"}
    matched_lu_ids: List[str] =               # 命中的表征词元 ID 列表（可解释性溯源）
    pruned_downstream_frames: List[str] =     # 被拓扑图剪枝掉的下游级联大类（审计用）
    inbox_proposal_id: Optional[str] = None      # 若走在线兜底，关联写入 10_inbox/debug 的提案 ID
    key_error_snippet: str = ""                  # 合并后的核心错误窗口片段
    resolution_path: str = ""                    # 溯源路径，如 "high_lu_direct -> topology_pruned -> quick_fill"

    def to_legacy_markdown(self) -> str:
        """向后兼容原 cp2_quick.py 下游消费方的 Markdown 文本格式；
        当 confidence_level == 'low_unverified' 时，自动附加【AI 兜底推演 · 待验证低置信】提示。
        """
        ...
```

---

## 6. 与原基线 (`cp2_quick.py`) 的集成边界

1. **适配器替换**：在 `cp2_quick.py:1481` 的 `_post_process_log` 中，保留 `策略 0（_check_gate_failure）` 与 `策略 C（_format_guest_analysis）`；将整个 `策略 A（_llm_analyze_log）` 替换为对 `LogTriageEngine.triage(log_content, job_name).to_legacy_markdown()` 的单行调用。
2. **代码体积收敛与边界解耦**：
   * 在线分诊引擎按模块拆分为 `loader.py`（配置加载与形式化校验）、`window_slicer.py`（锚点切片与区间合并）、`router.py`（双路匹配与拓扑剪枝）、`slot_filler.py`（快捷与弹性填槽），单模块严格控制在 150 行以内；
   * 未知兜底落盘逻辑完全封装在 `evolution_emitter.py`（遵循 `SPEC_02`），使在线分诊核心与离线演进存储彻底解耦。
