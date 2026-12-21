# `components/incident_triage` — 日志根因定位组件（外部接入指南）

> **定位**：零外部依赖的同步确定性分诊引擎。输入一段构建 / 测试 / 部署日志，输出不可变的 `TriageEnvelope` 诊断信封。
> **边界**：本组件是知识底座的**生产者 + 消费者**，但两者都不越界 —— 只读知识底座产出的框架，只把本次诊断语料投进 `10_inbox`，投完即结束。

---

## 1. 双角色边界

| 角色 | 数据流向 | 契约 | 本组件是否负责后续 |
|---|---|---|---|
| **消费者** | `20_wiki` 已验证框架 ➔ 本组件 | `KnowledgeBridgeProtocol` | 否，只读 |
| **生产者** | 本组件 ➔ `10_inbox/debug` 语料草案 | `TriageEvolutionBridgeProtocol` | 否，落盘即结束 |

**明确不负责**（不要在本组件内追加这些逻辑，否则破坏零依赖范式）：

- 不负责验真（同一指纹是否在后续真实故障中再次复现）
- 不负责 `status="draft" → "verified"` 晋升
- 不负责把 `10_inbox` 归并进 `20_wiki`
- 不负责 `10_inbox` 的清理、归档、TTL 回收

以上全部属于知识底座的离线流程。

### 为什么消费侧必须只读 verified

`20_wiki` 的 `frames/*.json` 里同时存在 `verified` 与 `draft`。分诊主链路若召回 draft，会把"一次故障的临时猜测"当成"历史经验"再喂给下一次诊断，形成自我强化污染。因此：

- `search_catalog` / `activate_prefix` 一律 `include_draft=False`（默认值，不要改）
- 桥接实现里禁止绕过该开关直接读 `frames/` 目录

---

## 2. 三种接入方式

### 方式 A：进程内同步调用（推荐，延迟 < 10ms）

适用于已在同一进程持有知识底座的宿主（如 LangGraph 执行节点、后台任务）。

```python
from components.incident_triage import TriageEngine, FrameVaultBridge, default_config_dir, load_taxonomy

taxonomy = load_taxonomy(default_config_dir() / "taxonomy.json")
bridge = FrameVaultBridge(knowledge_engine, taxonomy=taxonomy)

engine = TriageEngine(
    taxonomy=taxonomy,
    knowledge_bridge=bridge,      # 消费侧：召回 verified 框架
    evolution_bridge=bridge,      # 生产侧：投递 10_inbox 语料
    llm_client=llm,               # 可选：不传则未命中路径不做 AI 兜底
)
envelope = engine.triage(raw_log, incident_id="inc_001", source="ci/job/7788")
```

`TriageEngine` 构造参数全部可选，缺省从 `components/incident_triage/configs/` 加载：

| 参数 | 缺省 | 说明 |
|---|---|---|
| `taxonomy_path` / `taxonomy` | `configs/taxonomy.json` | 故障分类词典，传对象优先于传路径 |
| `pipeline_path` / `pipeline` | `configs/pipeline.json` | 阶段编排与动作规则 |
| `knowledge_bridge` | `None` | 消费侧桥接，为空则跳过知识召回 |
| `evolution_bridge` | `None` | 生产侧桥接，为空则跳过语料投递 |
| `llm_client` | `None` | 结构化 LLM，需实现 `TriageLLMProtocol` |

### 方式 B：HTTP 接口（跨进程 / 跨语言）

仓库内已由 `root_cause_diagnosis_agent` 封装为 Agent 插件，走统一对话接口：

```bash
# 日志正文直接内联
curl -X POST http://localhost:8000/v1/agent/chat \
  -H "Content-Type: application/json" \
  -d '{"user_message":"/diagnose <粘贴日志正文>","session_id":"s1"}'

# 指定工作区日志文件路径
curl -X POST http://localhost:8000/v1/agent/chat \
  -H "Content-Type: application/json" \
  -d '{"user_message":"/diagnose data/logs/sessions/r3_c1.log","session_id":"s2"}'
```

流式版本为 `/v1/agent/chat/stream`。返回的 `reply` 为面向用户的三段式结论，`metadata` 内含 `route_path`、`problem_type`、`diagnostics`。

### 方式 C：作为 Agent 插件被路由调度

`root_cause_diagnosis_agent` 通过 `@AgentPluginCatalog.register_plugin(...)` 自注册，路由命中 `/diagnose` 意图时自动调度。宿主只需在装配阶段把 `knowledge_engine` 与 `llm_client` 注入构造函数，无需改动调用点。

---

## 3. 输入契约

```python
def triage(
    raw_log: str,           # 日志正文，必填
    incident_id: str,       # 幂等键，必填；同一故障重复诊断应传同一值
    source: str = "",       # 来源标识，如 ci/job/7788、session_id
    hints: dict | None = None,  # 调用方预置的诊断线索
) -> TriageEnvelope
```

**`hints` 的语义**：仅作为 `envelope.diagnostics` 的初始字典透传，引擎本身**不解释**其内容，从而保持零外部依赖。调用方可写入任意键，阶段自行按需读取。当前仓库内唯一使用者是切片台账摘要：

```python
engine.triage(body, incident_id, source, {"ledger_digest": ledger_text})
```

**日志正文要求**：

- 必须包含错误锚点（`ERROR` / `FAILED` / `Exception`），否则确定性链无法定界，走 `UNKNOWN_NEEDS_AI`
- 单次调用建议 ≤ 120,000 字符（Agent 层 `MAX_INLINE_LOG_CHARS`）；超长日志应由上游先切片
- 台账摘要类 hints 建议 ≤ 8,000 字符（`MAX_LEDGER_DIGEST_CHARS`）

---

## 4. 输出契约

`TriageEnvelope` 为冻结模型（`frozen=True`、`extra="forbid"`），阶段间通过 `evolve()` / `with_diagnostic()` 生成新实例，禁止原地修改。

| 字段 | 类型 | 说明 |
|---|---|---|
| `incident_id` | `str` | 原样回传 |
| `raw_log` / `source` | `str` | 原样回传 |
| `classification` | `ClassificationOutcome \| None` | 定界结果，含路由路径、候选、核心槽位、未识别片段 |
| `repair_suggestions` | `List[RepairSuggestion]` | 知识召回结果，按候选逐条组织 |
| `action_directive` | `DownstreamActionDirective \| None` | 下游处置指令 |
| `diagnostics` | `dict` | 自由诊断字典（含 `llm_proposal`、`inbox_proposal_id` 等） |
| `stage_trace` | `List[str]` | 已执行的阶段 ID 序列 |

### 四条路由路径

| `RoutePath` | 触发条件 | 下游默认动作 |
|---|---|---|
| `DIRECT_LOCKED` | 单一高区分度指纹独占命中 | `dispatch_repair_task` |
| `CASCADE_CANDIDATES` | 多类命中，经因果边剪枝后仍有多个候选 | `emit_human_review_card` |
| `COOCCURRENCE_FALLBACK` | 仅弱词共现，无高区分度指纹 | `request_human_confirmation` |
| `UNKNOWN_NEEDS_AI` | 指纹全未命中 | `escalate_ai_clustering` |

四条路径**都**由 AI 组织面向用户的话术（同一大类下每次故障的日志内容、触发位置、级联表现各不相同，模板覆盖不了差异）；确定性链只负责判定故障大类。

---

## 5. 双桥接协议

两个 Protocol 均定义于 [contracts.py](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/components/incident_triage/contracts.py)，宿主可自行实现，无需依赖 `FrameVaultBridge`。

### 5.1 消费侧 `KnowledgeBridgeProtocol`

```python
def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]: ...
def solutions_by_frame(self, frame_name: str, limit: int = 3) -> Sequence[KnowledgeSolution]: ...
def save_debug_card(self, payload: dict) -> str: ...
```

调用顺序（`kb_advisor` 阶段）：

1. **精确直取**：`solutions_by_frame(taxonomy.frame_name_of(problem_type))`，命中即返回
2. **模糊兜底**：`search_solutions(pipeline.kb_query_template.format(...))`
3. **写复核卡**：`CASCADE_CANDIDATES` 路径按动作规则调 `save_debug_card`

`KnowledgeSolution` 必填 `solution_id`；`title` / `content` / `score` 可选但强烈建议填充，否则用户侧无可展示内容。

### 5.2 生产侧 `TriageEvolutionBridgeProtocol`

```python
def emit_debug_proposal(self, payload: dict) -> str:      # 返回 proposal_id
def delegate_verification(self, proposal_id: str, problem_context: dict) -> str:  # 返回 task_id
```

`payload` 由 `evolution_emitter` 阶段构造，字段固定：

| 字段 | 类型 | 说明 |
|---|---|---|
| `incident_id` | `str` | 幂等键 |
| `source` | `str` | 来源标识 |
| `unknown_fragments` | `List[str]` | 未识别片段（原始证据行） |
| `llm_proposal` | `dict` | AI 拟议：`proposal_type` / `problem_type` / `category` / `patterns` / `core_fields` / `root_cause` / `summary` |
| `ledger_digest` | `str` | 切片台账摘要，信息密度高于裸行，优先作为证据正文落盘 |

两个方法的返回值只写入 `diagnostics`（`inbox_proposal_id` / `verification_task_id`），**不参与用户侧正文渲染**。`delegate_verification` 在本组件内只做登记，不得同步执行验真。

---

## 6. 语料产出契约（`10_inbox`）

本组件只写 `debug/` 缓冲层，目录拓扑与 `20_wiki` 保持同构但**文件数 N → 1**（多份增量草案经离线审批后归并为单一事实源）：

```text
../workspace/knowledge_vault/10_inbox/
├── debug/
│   ├── issues_categorize/<problem_type>__<md5>.yaml   # 指纹草案（append_pattern / new_problem_type）
│   ├── co_occurrence/<problem_type>__<md5>.yaml       # 共现规则草案
│   └── evidence/info_<hash>.md                        # 证据切片（优先写 ledger_digest 正文）
├── release/                                            # 离线批验证通过后由底座搬入，本组件不写
└── archived/{merged, rejected}/                        # 人工审批后由底座搬入，本组件不写
```

**落盘规则**：

- `proposal_id` 形如 `<problem_type>__<md5>`，md5 取首条指纹正则去空白后的小写摘要，保证同名草案可幂等归并
- 同名草案已存在时**原地累加** `sample_size` 并追加样本（保留上限 20 条），不新建文件
- 证据切片与草案**分目录存放**，草案通过 `evidence/` 内的 `info_id` 反查原文

> **接入现状**：当前 `FrameVaultBridge.emit_debug_proposal` 走的是 `storage.create_frame(status="draft")`，即草案直接落在 `20_wiki/frames/` 的 draft 位，尚未迁到上述 `10_inbox/debug/` 目录。目录契约以上表为准，迁移在下一阶段（打通知识底座使用流程）一并完成。

---

## 7. 配置契约

### `configs/taxonomy.json`（故障分类词典，运行期严格只读）

| 键 | 说明 |
|---|---|
| `problem_types` | 故障大类定义：`problem_type` / `category` / `patterns`（命名组正则）/ `description` / `frame_name`（指向底座框架的外键，留空按命名规范推导） |
| `low_discriminative_pool` | 低区分度词元池，命中不得单独定界 |
| `noise_drop_patterns` | 噪声行剔除模式 |
| `cooccurrence_routes` | 弱词共现路由：`ambiguous_tokens` + `context_tokens` + `window_lines` |
| `convergence_rules` | 收敛规则：按低区分度词元补全 `core_fields` |
| `relations` | 类型层因果边：`source_frame` / `target_frame` / `relation_type`，仅 `Precedes`、`Is Causative of`、`Is Inchoative of` 参与剪枝 |

### `configs/pipeline.json`（阶段编排）

| 键 | 说明 |
|---|---|
| `stages` | 阶段执行顺序，缺省 `coarse_classify → kb_advisor → post_route_action → evolution_emitter` |
| `classifier_chain` | 分类策略链，缺省 `deterministic_rule → llm_clustering` |
| `kb_query_template` | 模糊检索查询串模板，可用占位符 `{problem_type}` `{category}` `{entities}` `{evidence}` |
| `kb_limit` | 知识召回条数上限 |
| `default_directive` | 未匹配动作规则时的兜底指令 |
| `post_classification_actions` | 路由 → 动作规则，按 `route_paths` 与可选 `problem_types` 匹配 |

---

## 8. 扩展点

三类插件均通过 `PluginRegistry` 自发现，注册即生效，无需改动 `engine.py`：

```python
@TriageStageRegistry.register("my_stage", description="...")
class MyStage:
    stage_id = "my_stage"
    def __init__(self, taxonomy, pipeline): ...   # 按签名自动注入
    def process(self, envelope: TriageEnvelope) -> TriageEnvelope: ...

@ClassifierStrategyRegistry.register("my_strategy", description="...")
class MyStrategy:
    strategy_id = "my_strategy"
    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope: ...
```

**两条硬性约束**：

1. **文件必须物理位于 `stages/` 或 `strategies/` 目录内**。自发现通过 `pkgutil.iter_modules` 扫描这两个包，放在其他路径不会被加载。
2. **构造函数参数名必须能对上注入上下文**。可用键为 `taxonomy`、`pipeline`、`knowledge_bridge`、`llm_client`、`evolution_bridge`、`engine`；无默认值的参数若不在上下文中会直接抛 `TypeError`。

新增阶段或策略后，需在 `configs/pipeline.json` 的 `stages` / `classifier_chain` 中显式登记才会执行。

---

## 9. 硬约束

| 约束 | 说明 |
|---|---|
| **零外部依赖** | 包内不得 import 宿主或知识底座模块；与外部的一切交互只经两个 Protocol |
| **单文件 ≤ 220 行** | 包内所有 `.py` 文件（含桥接参考实现）均不超过该上限 |
| **同步无状态** | `triage()` 为同步方法，引擎不持有跨请求可变状态；并发安全由宿主保证 |
| **不可变信封** | 阶段只能返回新实例，禁止原地改字段 |
| **运行期只读** | `configs/` 与 `20_wiki/` 严格只读，动态学习产物只能进 `10_inbox/debug/` |

---

## 10. 接入检查清单

**必查**

- [ ] `knowledge_bridge` 与 `evolution_bridge` 是否都已注入？只注入一个会静默跳过另一半能力（诊断里会留 `kb_advisor: skipped: no bridge`）
- [ ] 消费侧实现是否严格 `include_draft=False`？召回 draft 会造成自我污染
- [ ] `problem_types[].frame_name` 是否与底座 `frames/*.json` 的文件名一致？不一致会导致精确直取永远为空，只能退化为模糊检索

**异步 LLM 客户端专项**

`triage()` 是同步方法，宿主通常在 `asyncio.to_thread` 里调用它。若 `llm_client` 是绑定在某个事件循环上的异步客户端（连接池共享），在线程内 `asyncio.run` 新建并关闭循环会抛 `Event loop is closed`。必须提供循环亲和适配器，把协程调度回原循环：

```python
class LoopAffineLLM:
    def __init__(self, client, loop): ...
    async def generate_structured(self, messages, response_schema, **kwargs):
        future = asyncio.run_coroutine_threadsafe(
            self._client.generate_structured(messages, response_schema, **kwargs), self._loop)
        return await asyncio.wrap_future(future)
```

参考实现见 [root_cause_diagnosis_agent.py](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/components/agents/root_cause_diagnosis_agent.py) 的 `_LoopAffineLLM`。

**语义检查**

- [ ] `incident_id` 是否稳定？同一故障重复诊断传不同值会打散 `10_inbox` 的幂等归并
- [ ] `raw_log` 是否含错误锚点？纯 INFO 日志必然落到 `UNKNOWN_NEEDS_AI`，属于预期行为而非缺陷
- [ ] 宿主是否自行渲染了 `metadata["diagnostics"]` 中的内部字段（`inbox_proposal_id`、`verification_task_id`、`stage_trace`）？这些属于诊断内部元数据，只应落盘，不应出现在用户正文

---

## 11. 目录速览

```text
components/incident_triage/
├── README.md                  # 本文档：外部接入契约
├── contracts.py               # 不可变模型 + 四条 RoutePath + 三个 Protocol
├── engine.py                  # TriageEngine：配置装载 + 阶段编排 + hints 透传
├── registry.py                # PluginRegistry：签名注入 + pkgutil 自发现
├── taxonomy.py                # 词典模型：11 条形式化约束 + 因果边投影
├── pipeline_config.py         # 阶段编排模型 + 动作规则匹配
├── window_slicer.py           # 纯算子：错误锚点 ±N 行滑窗切片
├── configs/
│   ├── taxonomy.json          # 故障大类 / 低区分度池 / 共现 / 收敛 / 因果边
│   └── pipeline.json          # 阶段顺序 / 策略链 / 动作规则
├── stages/                    # 四阶段管道（自发现）
├── strategies/                # 分类策略链（自发现）
└── bridges/
    └── frame_vault_bridge.py  # 参考实现：同时实现两个 Protocol
```