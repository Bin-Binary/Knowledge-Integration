# 架构对齐规范（Spec）：执行预算归一化与三层持久化收口（D1 ~ D16）

- **文档版本**: `v1.3.1`（第 1~5 批已全部落地，含 L3 消费侧注入）
- **文档状态**: `ALIGNED / FULL IMPLEMENTATION`（D1~D16 全部落地，含 D10 L3 用户级存储与消费侧注入；文件变更记录见 §11，配置使用指南见 §12）
- **建议落点**: `/spec/Execution_Budget_And_Persistence_Alignment_Spec.md`
- **上游规范**: [`Agent_Memory_And_Planning_Bus_Spec.md`](./Agent_Memory_And_Planning_Bus_Spec.md)（v3.3.0，本规范是其"持久化 + 预算 + 核验"维度的增量收口，不推翻其三层解耦与双轨记忆结论）
- **关联组件**: `infra/backends`（`WorkspacePathGuard` / `BackendFactory`）、`infra/deepagent`（`DeepAgentWorkerRunner` / `DeepAgentContextWindowMiddleware`）、`components/planning`（`CyberneticDagPlanner` / `DagTaskDispatcher`）、`components/internal_knowledge`（`SessionVaultPool` / `LocalMarkdownStorage` / `IsomorphicMemoryRouter` / `UserMemoryStore`）、`app`（`AgentApplication` / 装配阶段）、`config`（`AgentSystemConfig` / `agent_settings.json`）

---

## 0. 文档定位

本规范只回答三个问题，且只对这三个问题做收口：

1. **一次任务该花多少预算**（轮次、并发、重规划、接力）——由谁定、怎么定、如何审计与回放。
2. **状态该存多久、存在哪一层**——线程级 / 会话级 / 用户级三层如何隔离、如何回收。
3. **收口与核验如何不走两套逻辑**——硬熔断与工具调用两条路径如何共享同一套路径安全语义。

**不在本规范范围内**：意图识别准确率优化、知识图谱提炼算法、LLM 模型选型、前端交互。这些分别由既有规范或既有实现承载。

---

## 1. 实证依据（本规范全部结论的事实基础）

> 铁律：本规范不建立在假设之上。以下 F/E 系列事实均由源码逐行核对或实测得出，后续实现若与之冲突，以新实证为准并回改本规范。

### 1.1 三条硬约束事实

| 编号 | 事实 | 证据位置 | 对本规范的影响 |
| :--- | :--- | :--- | :--- |
| **F1** | 硬熔断轮**物理剥离全部工具**（`tools=[]`），该轮 LLM 无法调用任何内部工具做校验 | [`context_window.py`](../infra/deepagent/middlewares/context_window.py) 硬熔断分支 `request.override(..., tools=[])` | 决定 **D1 必须双轨**：不能只靠"LLM 调工具校验" |
| **F2** | 图入口 `context_guard` 默认传 `None`，历史裁剪中间件**从未装配**；`execute_window_pipeline` 的 `max_turns=20 / ttl_seconds=1800` 属死代码 | [`application.py`](../app/application.py) 构造调用、[`container.py`](../app/container.py) `entry_mws` 构造、[`chat_window_manager.py`](../persistence-instances/core/chat_window_manager.py) `execute_window_pipeline` 默认参数 | 决定 **D9 必须补裁剪**：`messages` 是 `add_messages` reducer，线程级落盘后 state 单调增长且无兜底 |
| **F3** | 线程级持久化依赖原本缺失，现已补齐：`langgraph-checkpoint-sqlite 3.2.0` + `aiosqlite 0.22.1` 安装成功，`AsyncSqliteSaver` 可导入 | 实测 `pip install` + 导入验证；[`requirements.txt`](../requirements.txt) 已追加 | 决定 **D3 走 `AsyncSqliteSaver`**，无需自研 JSON saver |

### 1.2 三条范式事实

| 编号 | 事实 | 证据位置 | 对本规范的影响 |
| :--- | :--- | :--- | :--- |
| **E1** | "`str` 类型 + 配置注册表白名单"已是本仓库既定范式：`IntentResult.intent` 为 `str`，值域由 `intent_catalog.json` 定义；`PlanStep.assigned_node` 为 `str`，值域由 `default_workers.json` 定义 | [`decision.py`](../schemas/decision.py) `IntentResult`、[`plan.py`](../schemas/plan.py) `PlanStep`、[`intent_catalog.json`](../config/intent_catalog.json) | 决定 **D12 采用 `str` + 白名单**，不引入新机制 |
| **E2** | `intent` 已经流入 dispatcher：路由成功分支把 `"intent": intent_name` 写入 `RouteDecision.params` | [`router.py`](../components/routing/router.py) 成功分支 | 决定 **D12 的 task_type 由既有封闭信号派生**，无需 LLM 再输出一次 |
| **E3** | 同一处 `params` 构造为 `{"intent": intent_name, **intent.slots}`，`slots` 在后——若 LLM 吐出名为 `intent` 的槽位会覆盖主键 | [`router.py`](../components/routing/router.py) 成功分支 | 决定 **D12 必须同时做顺序修正 + 白名单兜底** |

### 1.3 性能实测基线

| 实验 | 配置 | 结果 |
| :--- | :--- | :--- |
| A/B 对照 | 仅将 `max_rounds` 由 8 调至 24 | 任务耗时 **600.1s → 290.3s**，降幅 **51.6%** |
| 熔断归因 | 统计一次完整会话 | 99% 的接力熔断由中间件硬熔断直接抛出；LLM 主动调用 `cybernetics__culminate_process` 仅 22 次（占 5.7%） |

**结论**：当前耗时主因不是"任务本身重"，而是**欠预算**（`max_rounds=8` 提前熔断 → 接力 → 上下文重建）。因此预算治理的第一优先级是"不欠预算"，而不是"省预算"。

---

## 2. 总体架构

### 2.1 两条正交轴：记忆轴 vs 知识轴（D8 的结构基础）

```text
┌──────────────────────────────── 记忆轴（关于"这次 / 这个人"的事实）────────────────────────────────┐
│  L1 线程级   thread_id = session_id    → AsyncSqliteSaver（检查点：对话态、图节点态）   TTL 短（D3/D9）│
│  L2 会话级   runtime_memory/sess_<id>/ → LocalMarkdownStorage（工作记忆卡片）           TTL 中（D4）  │
│  L3 用户级   user_memory/<t>/<u>/      → 事件流 + 画像快照（跨会话长期偏好/约束）        TTL 长（D10） │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────── 知识轴（关于"这类任务怎么做"的能力，属于 RAG）──────────────────────┐
│  RAG 四层图谱  20_wiki/{debug, gold, release}/{information, labeling, relating, ontology}             │
│  治理：debug → gold → release 三阶段；gold/release 强制只读（WIKI_THREE_STAGE_RULES）                  │
│  扩展接口：反思 agent 后续写入"最优执行方案 / 最优参数 / 最短路径"（D5/D11）                            │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

**关键结论**：`knowledge_rag` 前置召回**继续只扫 20_wiki，一行不改**。会话记忆的自动加载由独立切面承担，不扩 `knowledge_rag` 的检索域，避免记忆污染知识召回。

### 2.2 收口双轨（D1 的结构基础）

```text
                      ┌──────────────────────────────────────────┐
   轮次正常推进 ─────► │ 轨道 A（默认）：LLM 调内部工具核验        │
                      │ ls / glob / read_file → 走 WorkspacePathGuard │
                      │ 再调 cybernetics__culminate_process 收口   │
                      └──────────────────────────────────────────┘

                      ┌──────────────────────────────────────────┐
   轮次耗尽硬熔断 ───► │ 轨道 B（兜底）：代码侧核验（tools=[]）     │
                      │ verify_claims(guard, claims)              │
                      │ 同一 guard 实例 → 挂入 imprint_legacy      │
                      └──────────────────────────────────────────┘
```

**设计原因**：F1 证明硬熔断轮无法走轨道 A；而 `Path.exists()` 会绕过 `WorkspacePathGuard.resolve_and_validate` 的四层保护（虚拟根映射、白名单、敏感文件黑名单、声明式只读规则）。因此轨道 B 必须复用同一个 guard 实例，而不是新写一套路径判断。

### 2.3 预算两相位（D14 的结构基础）

```text
路由完成 ──► 【相位 1】planner 自身运行
               可用信号：RouteDecision.params["intent"]（粗粒度，3 值）
               消费参数：planner.max_probe_rounds / planner 自身 max_rounds
               预算键：key_level_1 或 key_level_2/3
                    │
                    ▼
             plan 产出（ExecutionPlan.steps 已确定 assigned_node 集合）
                    │
                    ▼
           【相位 2】dispatcher 派发
               可用信号：intent + worker 签名 + derived_complexity
               消费参数：max_concurrency / max_replans / max_step_relays / worker max_rounds
               预算键：key_level_0（细键）
```

**设计原因**：`complex_plan` 的样本（步数、并发、接力次数、成败、耗时）只有在相位 2 结束后才完整。若把 wiki 预算卡键建在相位 1 的粗信号上，样本会被永久打散，永远达不到生效阈值。故 **wiki 卡键必须用相位 2 的细键**。

### 2.4 四级层级键解析（D11 / D15 / D16 的结构基础）

```text
budget(task_type, complexity) =
    level_0: 20_wiki 卡片  (intent, worker_sig, complexity)   ← 最细，长期主力
 ?? level_1: 20_wiki 卡片  (intent, complexity)               ← 细键样本不足时退此层
 ?? level_2: budget_policy.json[(intent, complexity)]         ← 冷启动种子（离线快照）
 ?? level_3: static_table[complexity]                         ← low→8 / medium→24 / high→48
```

每一层独立判定门禁 `confidence >= 0.7 且 sample_size >= 20`，不合格即回退下一层。语义等同 n-gram backoff：新类型第一天就能跑（落到 level_2/3），老类型随样本积累自动升精度。

---

## 3. 决策矩阵总表（D1 ~ D16）

| 编号 | 议题 | 结论（提案） | 状态 |
| :--- | :--- | :--- | :--- |
| D1 | 收口核验的位置与执行者 | 双轨：轨道 A 默认 LLM 调工具；轨道 B 硬熔断兜底，核验器落 `infra/backends/`，复用同一 `WorkspacePathGuard`；**不新建 `components/planning/` 核验组件** | 已对齐 |
| D2 | LLM 文本 imprint 的效力 | 保留但标记 `unverified`，仅作线索，不作完成依据 | 已对齐 |
| D3 | 线程级持久化后端 | `AsyncSqliteSaver`（已装包、已同步依赖表），连接挂 FastAPI lifespan，禁止每请求新建连接 | 已落地 |
| D4 | 会话级 TTL 与内存治理 | risk_profile 驱动 TTL：24h / 14d / 90d / 7d；配套 `_doc_index_cache` LRU 上界、`SessionVaultPool` 缓存驱逐、启动 + 每日 GC | 已对齐 |
| D5 | 跨会话晋升触发者 | bus 为通道、反思 agent 为作者、RAG 三阶段为审核；记忆体只当档案库 | 已落地 |
| D6 | 配置归一化范围 | 只收预算类，新增 `execution_budget` 单一 section；`default_workers.json` 退化为纯能力描述 | 已对齐 |
| D7 | LLM 对预算的权限 | LLM 只产 `complexity` 提示；数值由"层级键解析 + policy.json + 静态表"定；LLM 永不直接决定数值 | 已对齐 |
| D8 | 20_wiki 的归属 | 归知识轴（RAG），不归记忆轴；保留反思 agent 扩展接口 | 已对齐 |
| D9 | thread_id 语义 | 复用 `thread_id=session_id` + 每轮裁剪到最近 4 轮（与意图窗口对齐），不采用"每请求新 thread" | 已对齐 |
| D10 | L3 用户级记忆的键 | `(tenant_id, user_id)` 复合主键 + 哈希目录 + 事件溯源 + 幂等去重；未传 `user_id` 则 L3 关闭 | 已对齐 |
| D11 | `budget_policy.json` 的定位 | 冷启动种子（离线快照），非第二权威源；权威源是 20_wiki 结构化预算卡；四级层级键解析 | 已落地 |
| D12 | `task_type` 的定义 | `str` 类型 + 配置注册表白名单；从 `RouteDecision.params["intent"]` + `plan.steps.assigned_node` 派生，不由 LLM 输出 | 已落地 |
| D13 | `complexity` 的定义 | 代码从 plan 结构派生为权威值；LLM 值降级为 hint；`effective = max(declared, derived)`；drift 记日志 | 已落地 |
| D14 | 预算两相位分离 | 相位 1（intent 粗键，管 planner）与相位 2（细键，管 dispatcher）分离；wiki 卡键用相位 2 | 已落地 |
| D15 | 键基数策略 | 只对 `complex_plan` 细分；`chitchat` / `general_qa` 用裸 intent；`__unknown__` 不落卡 | 已落地 |
| D16 | 生效门禁阈值 | `confidence >= 0.7` 且 `sample_size >= 20`，逐层判定、逐层回退 | 已落地 |

---

## 4. 逐项详述

### D1｜收口核验：双轨制，核验器下沉 infra

#### 4.1.1 决策

| 轨道 | 触发场景 | 核验执行者 | 是否复用 infra 路径语义 |
| :--- | :--- | :--- | :--- |
| 轨道 A（默认） | 倒数第二轮 nudge / 自然收口 | LLM 调 `ls` / `glob` / `read_file`，再调 `cybernetics__culminate_process` | 是（工具本身即走 guard） |
| 轨道 B（兜底） | 轮次耗尽，`tools=[]` | 代码侧 `verify_claims()` | 是（复用同一 guard 实例） |

#### 4.1.2 设计原因

- **否决"只保留现状（纯 LLM 调工具）"**：F1 证明硬熔断轮工具被物理剥离，该轮无法核验；若只保留现状，硬熔断路径产出的 `verified_files` 将永远不可信。
- **否决"新建 `components/planning/` 核验器 + `Path.exists()`"**：会绕过 `WorkspacePathGuard` 的四层福利，且把"路径安全"这一 infra 职责复制到业务层，形成第二套语义。
- **否决"hash 校验档"**：用户明确选择"保持现状"，hash 属多余复杂度；空文件骗过问题留给反思 agent 作为挖掘特征处理，不塞热路径。

#### 4.1.3 字段与契约

`infra/backends/verification.py` 新增函数契约：

| 字段 / 形参 | 类型 | 含义 | 约束 |
| :--- | :--- | :--- | :--- |
| `guard` | `WorkspacePathGuard` | 复用实例，来源与工具链一致 | 必须由 `BackendFactory` 统一构造 |
| `claims` | `Sequence[str]` | LLM 声明的已落盘路径 | 可为虚拟根风格（如 `/a.md`） |
| 返回 `verified` | `List[str]` | 通过 guard 且真实存在的路径 | 相对路径归一化后输出 |
| 返回 `missing` | `List[str]` | 通过 guard 但文件不存在 | 供 imprint 标注缺口 |
| 返回 `rejected_by_guard` | `List[str]` | guard 抛 `PermissionError` 的路径 | 单独归类，不与 missing 混算 |

调用约束：内部逐条调 `guard.resolve_and_validate(path, operation="read")`，捕获 `PermissionError` 归入 `rejected_by_guard`。

`BackendFactory` 新增 `create_guard(profile, *, workspace_root, allowed_roots, extra_rules) -> WorkspacePathGuard` 静态方法，`create()` 内部改为调用它——保证"构造 guard 的逻辑只有一份"。

#### 4.1.4 架构说明

`DeepAgentWorkerRunner` 在 `except ProcessCulminationRelaySignal` 分支中执行**一次** `verify_claims`，把结果写入 `imprint_legacy`（新增 `verified_files` / `missing_files` / `rejected_by_guard`），随后原样 `raise`，不改变既有接力控制流。

---

### D2｜LLM 文本 imprint 的效力

#### 4.2.1 决策

LLM 在收口时输出的自然语言交接清单保留，但统一标记为 `unverified`。

#### 4.2.2 设计原因

硬熔断轮 LLM 已无工具，其"已完成"声明缺乏任何物理证据。若把自然语言声明当作完成依据，等价于让模型自证，与"核验"目的相悖。保留文本的价值在于**线索**（告诉下一棒该查什么），而非**结论**。

#### 4.2.3 字段与契约

`imprint_legacy` 增加字段：

| 字段 | 类型 | 含义 | 约束 |
| :--- | :--- | :--- | :--- |
| `forced_handover_summary` | `str` | 原有自然语言交接文本 | 语义降级为 `unverified` |
| `verified_files` | `List[str]` | 轨道 B 核验通过的路径 | 唯一可作为完成依据的字段 |
| `missing_files` | `List[str]` | 声明但不存在 | 下一棒优先补齐 |
| `rejected_by_guard` | `List[str]` | 被权限拒绝的路径 | 必须显式暴露，不得静默丢弃 |

#### 4.2.4 架构说明

下游消费方（dispatcher 接力 / 下一棒子代理）**只允许**以 `verified_files` 判定"已落盘"，其余字段仅用于生成下一棒的待办提示。

---

### D3｜线程级持久化：AsyncSqliteSaver

#### 4.3.1 决策

以 `AsyncSqliteSaver` 替换 `MemorySaver()`。

#### 4.3.2 设计原因

- **否决 `MemorySaver()`（现状）**：进程重启即全丢，同一 session 第二次请求无法命中历史（已实测复现）。
- **否决同步 `SqliteSaver`**：应用全程异步（`astream` / `ainvoke`），同步 saver 在异步图内会报错。
- **否决自研 JSON saver**：装包已成功（F3），自研需实现 `put / get_tuple / list` 全套，收益为负。

#### 4.3.3 字段与契约

| 项 | 取值 | 约束 |
| :--- | :--- | :--- |
| 后端类 | `langgraph.checkpoint.sqlite.aio.AsyncSqliteSaver` | 必须 aio 版本 |
| 连接获取 | `AsyncSqliteSaver.from_conn_string(path)` | 是 async context manager |
| 生命周期 | 挂 FastAPI lifespan 的启动/关闭 | **禁止**每请求新建连接（SQLite 写锁会互踩） |
| 存储文件 | 独立 sqlite 文件（与知识库、日志目录分离） | 需纳入 D4 的 GC 视野 |

#### 4.3.4 架构说明

```text
FastAPI lifespan.startup
   └─► async with AsyncSqliteSaver.from_conn_string(db_path) as saver:
            app.checkpointer = saver
            app.graph / streaming_graph 使用同一 saver
FastAPI lifespan.shutdown
   └─► 上下文退出，连接自动关闭
```

---

### D4｜会话级 TTL 与内存治理

#### 4.4.1 决策

**三件事，TTL 只是第三件**：

| # | 措施 | 目标对象 |
| :--- | :--- | :--- |
| ① | `_doc_index_cache` 加 LRU 上界（建议 512 条） | 单会话内部内存失控 |
| ② | `SessionVaultPool` 缓存空闲驱逐，**只清内存不删磁盘** | 128 会话 × 全量索引常驻 |
| ③ | 启动 + 每日 GC，按 `risk_profile` 删磁盘 | 磁盘占用与 GC 时间 |

TTL 定档：

| `risk_profile` | 收敛值 | 理由 |
| :--- | :--- | :--- |
| `HIGHLY_COMPRESSED` | 24h | 接力印记，过期即噪声 |
| `PARAMETRIC_DYNAMIC` | 14d | 覆盖绝大多数"接着上次"场景，与挖掘窗口对齐 |
| `IMMUNE_OR_STATIC` | 90d | 已验证结论本应晋升到 RAG，留在会话里不该长存 |
| `dag_checkpoint_step`（即 `dag_checkpoint:step_N` 目录） | 7d | 计划版本早已失效，仅续跑用 |

#### 4.4.2 设计原因

用户担心"TTL 会拖垮系统"。**量化结论：不会，但真凶不是 TTL**。

| 维度 | 估算 | 结论 |
| :--- | :--- | :--- |
| 磁盘 | 单会话 20~103 张卡片，约 0.1~0.5MB；100 会话/天 × 30d ≈ 60k 文件 ≈ 300MB | 可接受 |
| GC 扫描 | 60k 文件读 mtime ≈ 1~2s，每日一次 | 可忽略 |
| 单次检索 | `_sync_search_vault` 只扫本会话目录，不跨会话 | O(本会话文件数)，与 TTL 无关 |

**真凶是常驻内存**：`SessionVaultPool` 缓存 128 个 storage（[`session_pool.py`](../components/internal_knowledge/memory/session_pool.py) `max_cached=128`），每个 storage 的 `_doc_index_cache` 无上界（[`local_markdown_storage.py`](../components/internal_knowledge/storage/local_markdown_storage.py) `_doc_index_cache`），且 `cleanup()` 全项目仅在测试中调用。

**额外硬规则**：删除前必须先抽指标。会话归档时产出 `{task_type, complexity, rounds_used, relays, replans, wall_time, success}` 写入统计库，再删原始卡片——否则 TTL 一删，反思 agent 就没数据可挖（与 D5 / D11 同源）。

#### 4.4.3 字段与契约

| 字段 | 位置 | 类型 | 含义 | 约束 |
| :--- | :--- | :--- | :--- | :--- |
| `ttl_seconds` | `execution_budget.ttl_by_risk_profile` | `int` | 各 risk_profile 与 `dag_checkpoint_step` 档位的保留秒数 | 按上表定档 |
| `gc_cron` | `execution_budget.gc` | `str` | 每日 GC 触发时间 | 默认 `03:00` |
| `gc_on_startup` | `execution_budget.gc` | `bool` | 启动是否扫一遍 | 默认 `true` |
| `index_cache_max` | `execution_budget.memory` | `int` | `_doc_index_cache` 条目上限 | 默认 `512` |
| `pool_max_cached` | `execution_budget.memory` | `int` | 池内 storage 数上限 | 默认 `128`（现状值显式化） |

`SessionVaultPool` 必须新增 `evict_cache_only(session_id)`：现有 `cleanup()` 会 `shutil.rmtree` 删磁盘，**不能**用于缓存驱逐。

#### 4.4.4 架构说明

```text
启动 ──► gc_scan(runtime_memory_root)  ──► 按 TTL 删目录
每日 cron ──► 同上
每次 get(session) 命中池上限 ──► evict_cache_only(最久未用)  # 只清内存
每次 get_or_build_index_entry 超限 ──► 淘汰最久未用索引条目
```

---

### D5｜跨会话晋升：bus 通道 / 反思 agent 作者 / RAG 三阶段审核

#### 4.5.1 决策

| 项 | 收敛后 |
| :--- | :--- |
| 触发信号 | `TaskVerifiedSuccessEvent`（保留） |
| 订阅者 | 新增 `reflection_agent`（独立消费者）；**不恢复**原 `isomorphic_memory.candidate_promoter` 的直接落库逻辑 |
| 产出 | 能力知识候选：最优方案模板 / 最优参数 / 最短路径 |
| 治理 | `debug → gold → release` 三阶段（`WIKI_THREE_STAGE_RULES` 已实现只读保护） |
| 记忆体角色 | 只提供切片，不参与晋升决策 |

#### 4.5.2 设计原因

现状 `bus_subscriber.py` 中 `TaskVerifiedSuccessEvent` 订阅整段被注释，其原始实现是"验真通过 → 直接把 `verified` 切片 `storage.save()` 进 20_wiki"。该实现有两处结构性问题：

1. **职责混淆**：记忆体既是生产者又是消费者，导致"沉淀"无审核门禁。
2. **定位冲突**：把执行切片直接写入 20_wiki，与 D8"20_wiki 专供知识库建设"的定位冲突。

一句话收敛：**bus 是通道，反思 agent 是作者，RAG 三阶段是审核，记忆体只当档案库。**

#### 4.5.3 字段与契约

`reflection_agent` 产出的预算卡契约（与 D11 共用）：

| 字段 | 类型 | 含义 | 约束 |
| :--- | :--- | :--- | :--- |
| `artifact_id` | `str` | 卡片主键，**即确定性检索键** | 格式 `budget_policy__<task_type>__<complexity>` |
| `task_type` | `str` | 见 D12 | 必须命中白名单 |
| `complexity` | `Literal["low","medium","high"]` | 见 D13 | 三值封闭 |
| `max_rounds` | `int` | 子代理轮次预算 | `>= 1` |
| `max_step_relays` | `int` | 单步接力上限 | `>= 0` |
| `max_replans` | `int` | 重规划上限 | `>= 0` |
| `max_concurrency` | `int` | 并发度 | `>= 1` |
| `confidence` | `float` | 挖掘置信度 | `[0,1]` |
| `sample_size` | `int` | 样本量 | `>= 0` |
| `policy_version` | `str` | 策略版本 | 单调递增 |

#### 4.5.4 架构说明

```text
TaskVerifiedSuccessEvent
   └─► reflection_agent（离线/后台）
          ├─ 读取会话级日志 sess_*.log + step 检查点 + 归档指标
          ├─ 挖掘：最优方案模板 / 最优参数 / 最短路径
          └─ 写 20_wiki/debug/information/budget_policy__<task_type>__<complexity>.md
                 └─ 三阶段晋升（人工或质量门） → gold / release
                        └─ 运行时按路径确定性解析（D11）
```

---

#### 4.5.5 实现落点（第 4 批）

| 模块 | 职责 | 关键约束 |
| :--- | :--- | :--- |
| [`components/reflection/budget_miner.py`](../components/reflection/budget_miner.py) | 纯函数挖掘：快照 → 候选卡数值 | **零 LLM 自由度**，全部确定性算术（触顶追加余量 / 未触顶收紧 / 历史样本加权） |
| [`components/reflection/agent.py`](../components/reflection/agent.py) | 读取现有卡 → 生成候选 → 落盘 | 写入前先过 `WorkspacePathGuard`，`gold`/`release` 越权直接拒绝且不产生副作用 |
| [`components/reflection/subscriber.py`](../components/reflection/subscriber.py) | `TaskVerifiedSuccessEvent` 订阅入口（priority 30） | 依赖按参数名自适应注入 `budget_reflection_agent`，装配层零硬编码 |
| [`schemas/planning_events.py`](../schemas/planning_events.py) | `BudgetUsageTrace` 快照契约 + 事件可选字段 | 与 `BudgetResolution` 同名字段，反射侧可直接消费 |

数值推导规则（确定性，可回放）：

| 维度 | 规则 | 目的 |
| :--- | :--- | :--- |
| `max_rounds` | 未触顶：`used + ceil(used*0.2)`；触顶：`max(used+ceil(used*0.2), current+1)` | 只会收紧不会欠预算 |
| `max_step_relays` | `relays_used + 1`，且不超过当前值 | 接力上限单调收敛 |
| `max_replans` | `replans_used + 1`，且不超过当前值 | 重规划上限单调收敛 |
| `confidence` | `0.55 + 0.02 × sample_size`（封顶 0.95） | 样本越多越可信，过门禁需 `>= 0.7` |
| `policy_version` | 每挖掘一次 `+0.5` | 单调递增，写入 trace 供回放 |

---

### D6｜配置归一化：只收预算类

#### 4.6.1 决策

新增 `execution_budget` 单一 section，收编全部硬编码预算参数；`default_workers.json` 退化为纯能力描述（保留 `system_prompt` / `backend_profile` / 能力相关字段）。

#### 4.6.2 设计原因

当前硬编码点（已核对）：

| 参数 | 现值 | 位置 |
| :--- | :--- | :--- |
| `max_concurrency` | 4 | [`05_planning_pipe.py`](../app/assembly/stages/05_planning_pipe.py) dispatcher 构造 |
| `max_replans` | 5 | 同上 |
| `max_step_relays` | 8 | [`dispatcher.py`](../components/planning/dispatcher.py) 默认值 |
| `max_probe_rounds` | 5 | [`05_planning_pipe.py`](../app/assembly/stages/05_planning_pipe.py) planner 构造 |
| `max_rounds` / `recursion_limit` / `in_task_keep_recent` | 24 / 120 / 16 | [`execution_budget.worker`](../config/execution_budget.py)（原 [`default_workers.json`](../infra/deepagent/default_workers.json) 中已移除） |
| `tool_msg_threshold` | 500 | [`context_window.py`](../infra/deepagent/middlewares/context_window.py) 构造默认值，[`middlewares/__init__.py`](../infra/deepagent/middlewares/__init__.py) `_build_context_window` 未透传 |

这些参数**只改配置无法生效**（此前 A/B 实测已证实），必须先做代码归一化。

**边界**：只收预算类。不把 `system_prompt`、`backend_profile`、`allowed_roots` 等能力描述搬进 `execution_budget`——它们属于能力定义，不是执行预算。

#### 4.6.3 字段与契约

`execution_budget` section 结构：

| 字段 | 类型 | 默认 | 含义 |
| :--- | :--- | :--- | :--- |
| `static_table` | `Dict[str,int]` | `{"low":8,"medium":24,"high":48}` | level_3 兜底轮次 |
| `defaults.max_concurrency` | `int` | 4 | level 全 miss 时并发度 |
| `defaults.max_replans` | `int` | 3 | 同上 |
| `defaults.max_step_relays` | `int` | 8 | 同上 |
| `defaults.max_probe_rounds` | `int` | 5 | planner 勘探轮次 |
| `worker.tool_msg_threshold` | `int` | 500 | 单条工具消息压缩阈值（字符数），由 `_build_context_window` 显式透传 |
| `worker.max_rounds` | `int` | 24 | 子代理 ReAct 轮次预算（原 `default_workers.json` 硬编码，已移除） |
| `worker.recursion_limit` | `int` | 120 | LangGraph 递归硬上限，须大于 `max_rounds` × 单轮 superstep 数，确保软熔断先于硬递归报错 |
| `worker.in_task_keep_recent` | `int` | 16 | 任务内工具消息保留条数 |
| `thread.reuse` | `bool` | true | 是否复用 `session_id` 作为 `thread_id`（D9） |
| `thread.keep_recent_turns` | `int` | 4 | 保留轮数，硬下限 4（与意图窗口对齐） |
| `thread.trim_on_each_turn` | `bool` | true | 每轮注入前是否裁剪历史 |
| `checkpoint.backend` | `"memory" \| "sqlite"` | sqlite | 线程级检查点后端（D3），注册表按此键自发现 |
| `checkpoint.sqlite_path` | `str` | `./data/checkpoints/agent_threads.sqlite` | 检查点文件路径，装配层归一化为绝对路径 |
| `policy_path` | `str` | `config/budget_policy.json` | level_2 种子文件 |
| `policy_gate.min_confidence` | `float` | 0.7 | 门禁（D16） |
| `policy_gate.min_sample_size` | `int` | 20 | 门禁（D16） |
| `ttl_by_risk_profile` | `Dict[str,int]` | 见 D4 | 会话级 TTL |
| `gc` | `{on_startup:bool, cron:str}` | `true / "03:00"` | 回收调度 |
| `memory.index_cache_max` | `int` | 512 | 索引 LRU 上界 |
| `memory.pool_max_cached` | `int` | 128 | 池上限 |
| `complexity_policy_path` | `str` | `config/complexity_policy.json` | D13 派生档位 |

#### 4.6.4 架构说明

`execution_budget` 作为 `AgentSystemConfig` 的独立子模型（`extra="forbid"`、`frozen=True`），与既有 `planning` / `internal_knowledge` 平级；加载期即校验数值域，非法配置启动失败而非运行时降级。

---

### D7｜LLM 对预算的权限：只产提示，不产数值

#### 4.7.1 决策

LLM 仅可输出 `complexity` 提示（可为 `None`），数值永远由"层级键解析 + policy.json + 静态表"决定。

#### 4.7.2 设计原因

若让 LLM 直接决定 `max_rounds`，则：不可审计（无来源）、不可回放（同输入不同输出）、不可回归（无法定位"哪次改动导致变慢"）。把自由度压缩到"三值标签"，使 LLM 的输出可被代码校验、可被日志回放、可被离线重算。

#### 4.7.3 字段与契约

`ExecutionPlan` 新增字段（可选）：

| 字段 | 类型 | 默认 | 含义 | 约束 |
| :--- | :--- | :--- | :--- | :--- |
| `declared_complexity` | `Optional[Literal["low","medium","high"]]` | `None` | LLM 给出的复杂度提示 | 仅提示，不直接决定预算 |

#### 4.7.4 架构说明

LLM 输出 → `declared_complexity` → 与代码 `derived_complexity` 取 `max`（D13）→ 得到 `effective_complexity` → 进入四级键解析 → 得到数值预算。LLM 的输出**永不直接进入** `max_rounds` 等数值字段。

---

### D8｜20_wiki 归知识轴（RAG），不归记忆轴

#### 4.8.1 决策

| 轴 | 组成 | 生命周期 |
| :--- | :--- | :--- |
| 记忆轴 | L1 线程级 / L2 会话级 / L3 用户级 | 随会话 / 用户生灭，受 TTL 管 |
| 知识轴 | 20_wiki 四层图谱（debug/gold/release） | 长期，受三阶段治理管 |

#### 4.8.2 设计原因

20_wiki 承载的是"这类任务怎么做"的能力知识，属于 agent 的能力沉淀（RAG），不是"这次/这个人"的事实。若划入跨会话记忆，会导致：

1. 生命周期混乱（记忆 TTL 与知识治理两套规则互相覆盖）；
2. 召回污染（`knowledge_rag` 会开始召回执行切片，稀释知识质量）。

**收益**：`knowledge_rag` 继续只扫 20_wiki，一行不改；会话记忆由独立切面加载，两者互不污染。

#### 4.8.3 字段与契约

记忆轴三层路径契约：

| 层 | 路径 | 键 |
| :--- | :--- | :--- |
| L1 | SqliteSaver 单文件 | `thread_id = session_id` |
| L2 | `runtime_memory/<safe_session_id>/` | `session_id`（经 `sanitize_id`） |
| L3 | `user_memory/<tenant_id>/<user_key>/` | `(tenant_id, user_id)` 哈希派生（D10） |

#### 4.8.4 架构说明

`IsomorphicMemoryRouter` 继续只操作 L2；L3 为新增独立存储（不复用 `SessionVaultPool`，避免会话隔离语义被用户级共享语义破坏）。

---

### D9｜thread_id 语义：复用 + 轮次边界裁剪

#### 4.9.1 决策

复用 `thread_id = session_id`，并在每次请求注入前裁剪到"最近 4 轮 + 当前输入"。

#### 4.9.2 设计原因

| 方案 | 判定 | 依据 |
| :--- | :--- | :--- |
| 每请求新 thread | 否决 | 使每次请求退化为"无历史"，意图识别永远失上下文；实测 B3 场景（重启后历史为空）被误判为 `general_qa` → `general_chat_agent`，答"没有可用的会话记忆" |
| 复用 thread 且不裁剪 | 否决 | `messages` 是 `add_messages` reducer，F2 证明裁剪中间件从未装配，落盘后 state 单调增长，单会话后期每轮输入越来越贵 |
| **复用 thread + 裁剪** | 采纳 | 保留多轮连续性；裁剪到 4 轮与意图窗口对齐，功能零损失；更早内容由 L2 承载 |

关键依据：意图识别上下文只取最近 `context_window_turns=4` 轮（[`agent_settings.json`](../config/agent_settings.json) `intent_recognition`），因此保留 4 轮以上对意图识别无增益。

#### 4.9.3 字段与契约

| 字段 | 位置 | 默认 | 含义 |
| :--- | :--- | :--- | :--- |
| `thread_reuse` | `execution_budget.thread` | `true` | 是否复用 session thread |
| `keep_recent_turns` | `execution_budget.thread` | 4 | 保留轮数（与意图窗口对齐） |
| `trim_on_each_turn` | `execution_budget.thread` | `true` | 每轮是否裁剪 |

#### 4.9.4 架构说明

```text
_prepare_turn(session_id, ...)
   ├─ 读取线程已有 messages
   ├─ 保留：最近 keep_recent_turns 轮 + 当前 HumanMessage
   ├─ 其余：RemoveMessage 显式移除（不使用清空重写，避免 reducer 冲突）
   └─ L2 hydrate 切面：把更早结论摘要作为独立字段注入，不塞回 messages
```

---

### D10｜L3 用户级记忆的键：复合身份键 + 事件溯源

#### 4.10.1 决策

```text
主键： (tenant_id, user_id)                     ← 显式请求字段，不进 user_profile
目录： user_memory/<tenant_id>/<user_key>/
user_key = sha256(f"{tenant_id}:{user_id}:{salt}")[:16]
索引： user_memory/_index.json                  ← {user_key: {tenant_id, user_id, first_seen}}
```

#### 4.10.2 设计原因

用户关注"数据的可持续集成"。可持续的实质是四件事，逐条对应设计选择：

| 可持续要求 | 设计选择 | 反方案为什么不可持续 |
| :--- | :--- | :--- |
| 可推导 | `user_id` 由调用方显式传入 | 从 `session_id` 推导 user = 猜测，猜错即永久污染 L3 |
| 不碰撞 | 必须带 `tenant_id` | 裸 `user_id` 在多租户下必然碰撞；事后加字段等于数据迁移 |
| 可幂等重放 | `event_id = 内容哈希` | uuid 不可推导、不可去重，回填/重放产生重复事实 |
| 可迁移 | 目录名哈希，明文只进索引 | 明文 `user_id` 常为邮箱/手机号（PII 落盘）+ Windows 非法字符崩路径 |

#### 4.10.3 字段与契约

`ChatTurnRequest` 新增字段：

| 字段 | 类型 | 默认 | 含义 | 约束 |
| :--- | :--- | :--- | :--- | :--- |
| `tenant_id` | `str` | `"default"` | 租户主键 | 非空；进入 L3 路径 |
| `user_id` | `Optional[str]` | `None` | 用户主键 | 缺省则 L3 关闭，降级为纯 L2 + warn |

L3 存储结构：

| 文件 | 格式 | 含义 |
| :--- | :--- | :--- |
| `events/YYYY-MM.jsonl` | append-only | 事件流；每条含 `event_id`、`schema_version`、`source_session`、`source_trace` |
| `profile.json` | JSON | 每日 GC 折叠出的"当前有效画像"快照 |

#### 4.10.4 架构说明

- 写入：先查 `event_id` 是否已存在，重复则跳过（幂等）。
- 回收：GC 时折叠为 `profile.json`，`events` 保留 N 天后归档。
- 版本：每文件带 `schema_version`，加载器支持就地迁移。
- 边界：L3 只存"关于用户的事实"；"这类任务怎么做"一律进 RAG（D8）。
- 关键约束：**不把 `user_id` 放进 `user_profile` 自由 dict**——自由 dict 无契约、无法建索引、无法做主键、无法校验。

#### 4.10.5 实现落点（第 5 批）

| 关注点 | 落点 | 实现要点 |
| :--- | :--- | :--- |
| 复合身份键 | `memory/user_store.py::UserMemoryStore.user_key` | `sha256(f"{tenant_id}:{user_id}:{salt}")[:16]`；两个身份段为空直接 `ValueError`，**不存在从 `session_id` 推导的回退分支** |
| 目录布局 | `UserMemoryStore.user_dir` | `user_memory/<tenant_id>/<user_key>/`；`tenant_id` 经 `_safe_segment` 转义，明文身份不进路径 |
| 幂等写入 | `append_fact` / `event_id_for` | `event_id = "evt_" + sha256(json({tenant,user,fact_key,fact}, sort_keys=True))[:20]`；重复提交返回 `(event_id, False)`，不追加第二行 |
| 事件流 | `events/YYYY-MM.jsonl` | 追加写；每条带 `schema_version / tenant_id / user_key / fact_key / source_session / source_trace / ts` |
| 折叠快照 | `fold()` → `profile.json` | 先归档超期事件，再按 `fact_key` 以最新事件覆盖（无 `fact_key` 时用 `event_id` 独立成条），产出 `fact_count / event_count / archived_events` |
| 保留期归档 | `_archive_expired` | 整月早于 `retention_days` 的 `events/*.jsonl` 追加进 `archive/` 后删原文件；归档事件不再参与折叠，`include_archived=True` 可审计回溯 |
| 租户索引 | `_index.json` | `{user_key: {tenant_id, user_id, first_seen, last_seen}}`；每次写入后 `_touch_index` 刷新，是 `fold_all` 的唯一枚举来源 |
| 批量折叠 | `fold_all()` / `run()` | 租户目录 → 索引用户 → 逐用户折叠；单用户异常计入 `users_skipped` 不中断整批，返回 `UserFoldReport` |
| 算子注册 | `memory/ops/user_fact_op.py` | `@MemoryOperationRegistry.register("store_user_fact")` 与 `("read_user_profile")`；门面仅加两个薄转发，装配层零改动 |
| 上下文载体 | `infra/observability/legacy_context.py` | 新增 `_tenant_id_var` / `_user_id_var` 与 `get_current_tenant_id()` / `get_current_user_id()`；`bind/reset` 扩为 6 元组并兼容旧 4 元组调用点 |
| 请求边界 | `schemas/api.py::ChatTurnRequest` | `tenant_id` 默认 `"default"`、`user_id` 默认 `None`；`None` 时 L3 自动降级关闭并在 `_prepare_turn` 打 warn |
| 全链路透传 | `api/server.py` → `app/application.py` | 两个端点把身份键传入 `ainvoke_turn` / `astream_turn` 并绑定上下文，`finally` 复位 |
| 工具暴露 | `infra/tools/memory_tools.py` | `memory__store_user_fact` 走 `ToolProviderCatalog` 自发现；未绑定 `user_id` 返回 `[L3_DISABLED]`，**绝不写默认用户** |
| 装配与调度 | `app/assembly/stages/02_knowledge_bus.py` + `api/server.py` lifespan | `get_user_memory_store()` 按 `(root, salt)` 进程内共享同一实例；`GcScheduler` 抽出 `MaintenanceTask` 协议，同一调度器同时承载会话 GC 与每日画像折叠 |
| 消费侧只读视图 | `memory/user_store.py::UserMemoryStore.profile_view` | 优先读 `profile.json`；快照缺失时即时折叠一次并落盘，返回 `{fact_key: fact}` 扁平结构，读侧不会读到空画像 |
| 消费侧注入 | `app/application.py::_prepare_turn` | 每轮准备阶段把 `profile_view()` 结果写入 `user_profile["l3_facts"]`，随既有 `intent_graph` / `execution_graph` 透传，下游节点零改动 |

---

### D11｜`budget_policy.json` 的定位：冷启动种子 + 确定性桥接

#### 4.11.1 决策

- `budget_policy.json` = **冷启动兜底（离线快照）**，不是第二权威源。
- 权威源 = 20_wiki 中的结构化预算卡，**以 `artifact_id` 为确定性键**。
- 解析走四级层级键（见 §2.4）。

#### 4.11.2 设计原因

用户设想"召回同类型任务即是当前配置"。该设想成立，但**当前物理上接不上**，需补桥接：

| 现状问题 | 证据 | 后果 |
| :--- | :--- | :--- |
| 召回按 token 重叠打分，非 task_type 精确匹配 | `_sync_search_vault` 的 `base_recall + summary_bonus × stage_weight × layer_boost` | 同类型任务换问法即可能被挤出 top_k，"只要召回了"不保证成立 |
| 召回产物是整卡原文拼接文本 | `knowledge_rag` 注入 prompt | 若让 LLM 从文本读数值并决定，正好违反 D7 |
| 卡片无 front-matter | `base_writer` 仅解析底部双链 | 机器无法稳定抽取结构化预算 |

桥接方式：把键写进 `artifact_id`（`write_batch` 落盘路径就是 `{stage}/{layer}/{artifact_id}.md`），解析器按**路径存在性 + 表格解析**取数，纯代码、不调 LLM、不进 prompt。

#### 4.11.3 字段与契约

`budget_policy.json` 结构：

```json
{
  "policy_version": "v1",
  "entries": [
    {"task_type": "complex_plan", "complexity": "high",
     "max_rounds": 48, "max_step_relays": 6, "max_replans": 3, "max_concurrency": 6}
  ]
}
```

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `policy_version` | `str` | 快照版本，写入 trace 供回放 |
| `entries[].task_type` | `str` | 同 D12 白名单值 |
| `entries[].complexity` | `Literal` | 同 D13 三值 |
| 数值字段 | `int` | 与 `execution_budget` 同名同义 |

#### 4.11.4 架构说明

```text
会话日志 + step 检查点
  → 反思 agent 离线挖掘
  → 写 budget_policy__<task_type>__<complexity>.md (debug)
  → 三阶段晋升 gold/release
  → 运行时路径解析生效（可审计、可回放）
  → 定期编译回 budget_policy.json（冷启动种子）
```

三级键同构（都是 `(task_type, complexity)`），因此离线编译/回填**代码路径一行不改**。

---

#### 4.11.5 回编译工具（第 4 批）

[`infra/budget/policy_compiler.py`](../infra/budget/policy_compiler.py) 提供 `compile_policy()` / `write_policy()` 与命令行入口：

- **只折叠过门禁的卡**：`confidence >= policy_gate.min_confidence` 且 `sample_size >= policy_gate.min_sample_size`；
- 按 `gold → release → debug` 的优先级取同一 `(task_type, complexity)` 的最新卡，低阶段卡不得覆盖高阶段卡；
- `__unknown__` 与未注册类型一律跳过，保证种子键与 D12 白名单同构；
- 输出结构与 [`config/budget_policy.json`](../config/budget_policy.json) 完全一致，运行时 `PolicySeedSource` 解析路径一行不改。

---

### D12｜`task_type`：`str` + 白名单，从封闭信号派生

#### 4.12.1 决策

- 类型为 `str`；值域由配置注册表（`config/task_type_catalog.json`）定义。
- 由代码从既有封闭信号派生，**不由 LLM 输出**。
- 归一化：`lower()` + `-`→`_` + 去空白；未注册值归 `__unknown__`，且 `__unknown__` 不落 wiki 卡。

#### 4.12.2 设计原因

| 方案 | 判定 | 原因 |
| :--- | :--- | :--- |
| Python `Enum` | 否决 | 加类型要改代码 + 发版；`ExecutionPlan` 是 frozen schema 兼 LLM 结构化输出工具，新枚举值会直接解析失败 |
| 自由 `str`（LLM 随便写） | 否决 | 键漂移：`log_analysis` / `log-analysis` / `analyze_logs` 三张卡互不相认，`sample_size` 永远到不了阈值 |
| `str` + 白名单 | 采纳 | 类型宽松（新增只改 json）、值域封闭（键不漂移）、运行时校验 |

**关键区分**：`str` 是类型，白名单是约束。要的是后者，前者只是载体。

**派生来源**（零新增 LLM 自由度，且历史数据可离线重算键）：

| 相位 | 可用信号 | task_type 形态 |
| :--- | :--- | :--- |
| 相位 1 | `RouteDecision.params["intent"]` | 裸 `intent`（`chitchat` / `general_qa` / `complex_plan`） |
| 相位 2 | `intent` + `plan.steps.assigned_node` 集合 | `<intent>/<worker_sig>` |

#### 4.12.3 字段与契约

`task_type_catalog.json`：

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `version` | `str` | 目录版本 |
| `types` | `Dict[str, {description, refine_by_worker_sig}]` | 白名单条目 |
| `unknown_key` | `str` | 未注册值归并键，默认 `__unknown__` |

`worker_sig` 定义（按已确认建议取"低基数"方案）：

| 组成 | 取值 |
| :--- | :--- |
| 是否含 `workspace_builder` | `write` / `readonly` |
| worker 数量档位 | `1` / `2-3` / `4+` |

即 `worker_sig ∈ {"write|1","write|2-3","write|4+","readonly|1",...}`。**否决** `sorted(set(assigned_node))` 全量签名——会让 `complex_plan` 桶数快速膨胀，样本永远不够。

#### 4.12.4 架构说明

```text
RouteDecision.params["intent"]（E2，已存在）
   └─► normalize() → 白名单校验 → 命中则用；未命中 → __unknown__
plan.steps[*].assigned_node
   └─► worker_sig 计算 → 与 intent 拼接 → 相位 2 细键
```

**必修隐患（E3）**：`router.py` 中 `params={"intent": intent_name, **intent.slots}` 的 `slots` 在后，LLM 若吐 `intent` 槽位会覆盖主键。修法为**双保险**：

1. 调整构造顺序：`{**intent.slots, "intent": intent_name}`（治本，零 schema 变更）；
2. 读取时校验值是否在白名单内，否则归 `__unknown__`（兜底）。

---

### D13｜`complexity`：代码派生为权威，LLM 仅提示

#### 4.13.1 决策

```text
derived_complexity = score_to_level(
    step_count_tier + depth_tier + write_tier + worker_tier
)
effective_complexity = max(declared_complexity, derived_complexity)
```

#### 4.13.2 设计原因

若 task_type 不能拍脑袋，complexity 也不能——否则双标。但 complexity 有客观证据（plan 结构），所以**用证据代替猜测**。

取 `max` 是**保守单调**：任一方说高就用高，**永不欠预算**。这正好治实测出的病（欠预算 → 硬熔断 → 接力 → 耗时 90%）。

`declared != derived` 时记 drift 日志——**drift 本身就是反思 agent 的优质特征**（"LLM 对这类任务系统性低估"），比人工标注便宜。

#### 4.13.3 字段与契约

`config/complexity_policy.json`（按已确认建议做配置化，避免再次硬编码）：

| 字段 | 类型 | 含义 | 建议默认 |
| :--- | :--- | :--- | :--- |
| `step_count.tiers` | `List[{max_steps, score}]` | 步数档 | `[1,0] / [3,1] / [5,2] / [∞,3]` |
| `dependency_depth.tiers` | 同上 | 依赖深度档 | `[1,0] / [2,1] / [∞,2]` |
| `write_step.score` | `int` | 含落盘步骤加分 | 1 |
| `worker_count.tiers` | 同上 | 执行器种类档 | `[1,0] / [3,1] / [∞,2]` |
| `level_thresholds` | `{high, medium}` | 分数→档位 | `high >= 4`，`medium >= 2`，否则 `low` |

`ExecutionPlan` 新增 `derived_complexity`（只读派生字段，不参与 LLM 输出契约）。

#### 4.13.4 架构说明

```text
plan.steps ──► 四维打分 ──► derived_complexity（权威）
declared_complexity（LLM 提示，可 None）
        └────────► max() ──► effective_complexity ──► 四级键解析
```

---

### D14｜预算两相位分离

#### 4.14.1 决策

| 相位 | 信号 | 消费方 | 预算键层级 |
| :--- | :--- | :--- | :--- |
| 相位 1 | `intent` | `CyberneticDagPlanner.max_probe_rounds`、planner 自身轮次 | level_1 ~ level_3 |
| 相位 2 | `intent` + `worker_sig` + `derived_complexity` | `DagTaskDispatcher` 的 `max_concurrency` / `max_replans` / `max_step_relays`、worker `max_rounds` | level_0 起 |

#### 4.14.2 设计原因

相位 1 时 plan 尚不存在，无 `assigned_node`，无法算 `worker_sig`；强行用粗键建卡会让样本被永久打散。**因此 wiki 卡键只能建在相位 2 的细键上**，相位 1 只能吃粗键或静态表。

#### 4.14.3 字段与契约

`BudgetResolution` 返回结构：

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `max_rounds` | `int` | 轮次预算 |
| `max_step_relays` | `int` | 接力上限 |
| `max_replans` | `int` | 重规划上限 |
| `max_concurrency` | `int` | 并发度 |
| `source` | `str` | `level_0 / level_1 / level_2 / level_3` |
| `card_id` | `Optional[str]` | 命中的 wiki 卡片 id |
| `policy_version` | `Optional[str]` | 策略版本 |
| `effective_complexity` | `Literal` | 生效复杂度 |
| `task_type` | `str` | 生效 task_type |

#### 4.14.4 架构说明

`source` / `card_id` / `policy_version` 必须写入 trace 日志（可回放，D11 护栏）。

---

### D15｜键基数策略

#### 4.15.1 决策

| intent | 键形态 | 预计桶数 |
| :--- | :--- | :--- |
| `chitchat` | 裸 `intent` | 1 |
| `general_qa` | 裸 `intent` | 1 |
| `complex_plan` | `complex_plan/<worker_sig>` | 随真实用法增长，通常 5~15 |

#### 4.15.2 设计原因

只对复杂任务细分：简单任务细分毫无收益，只会让每个桶的样本永远不够 20，导致**永远无法生效**。这是"精度"与"样本量"的必然权衡。

#### 4.15.3 字段与契约

`task_type_catalog.json` 中每个 type 带 `refine_by_worker_sig: bool`，仅 `complex_plan` 为 `true`。

#### 4.15.4 架构说明

派生函数先查 `refine_by_worker_sig`，为 `false` 则直接返回裸 `intent`，跳过 `worker_sig` 计算。

---

### D16｜生效门禁：阈值 + 逐层回退

#### 4.16.1 决策

每层独立判定 `confidence >= 0.7 且 sample_size >= 20`，不合格即回退下一层。

#### 4.16.2 设计原因

- **小样本拒用**：避免噪声直接改预算（一次偶然成功不能定义最优参数）。
- **逐层一致阈值**：不同层级语义一致，无需为细键/粗键设不同阈值，降低维护复杂度。
- **天然冷启动**：新类型第一天落到 level_2/3 即可运行，不会因无卡而阻塞。

#### 4.16.3 字段与契约

见 D6 `policy_gate.min_confidence` / `policy_gate.min_sample_size`。

#### 4.16.4 架构说明

```text
for level in (0, 1, 2, 3):
    if level == 0 or level == 1:
        if card.confidence < gate.min_confidence or card.sample_size < gate.min_sample_size:
            continue
        return card
    if level == 2:
        return policy_json.get(key) or continue
    if level == 3:
        return static_table[complexity]
```

另配一条漂移告警：RAG 卡片与 `budget_policy.json` 冲突时以 RAG 为准，同时记 drift 供反思 agent 重算。

---

## 5. Schema 与字段变更汇总

| 文件 | 变更类型 | 字段 |
| :--- | :--- | :--- |
| [`schemas/api.py`](../schemas/api.py) `ChatTurnRequest` | 新增 | `tenant_id: str = "default"`、`user_id: Optional[str] = None` |
| [`schemas/plan.py`](../schemas/plan.py) `ExecutionPlan` | 新增 | `declared_complexity: Optional[Literal]`、`derived_complexity: Literal`（派生只读） |
| [`schemas/context.py`](../schemas/context.py) `RouteContext` | 新增 | `tenant_id`、`user_id`（透传至 L3 与日志） |
| `infra/deepagent/spec.py` `DeepWorkerSpec` | 收敛 | `max_rounds` / `recursion_limit` / `in_task_keep_recent` 改为**从 `execution_budget` 注入**，字段保留为默认兜底 |
| `infra/checkpoint/`（新建包） | 新增 | `CheckpointBackendRegistry` / `DeferredCheckpointSaver` / `open_memory_backend` / `open_sqlite_backend` |
| `infra/param_binding.py`（新建） | 新增 | `bind_kwargs(target, candidates)` 按签名自适应绑定参数 |
| `infra/backends/verification.py`（新建） | 新增 | `verify_claims(guard, claims) -> VerificationResult` |
| `infra/backends/factory.py` `BackendFactory` | 新增方法 | `create_guard(...)` |
| `components/internal_knowledge/memory/session_pool.py` | 新增方法 | `evict_cache_only(session_id)` |
| `config/system_config.py` | 新增子模型 | `ExecutionBudgetConfig` |
| `config/agent_settings.json` | 新增 section | `execution_budget` |
| `config/task_type_catalog.json`（新建） | 新增 | `types`、`refine_by_worker_sig`、`unknown_key` |
| `config/budget_policy.json`（新建） | 新增 | `policy_version`、`entries` |
| `config/complexity_policy.json`（新建） | 新增 | 四维档位与阈值 |

---

## 6. 配置项定义（`execution_budget`）

```json
{
  "execution_budget": {
    "static_table": {"low": 8, "medium": 24, "high": 48},
    "defaults": {
      "max_concurrency": 4,
      "max_replans": 3,
      "max_step_relays": 8,
      "max_probe_rounds": 5
    },
    "worker": {
      "max_rounds": 24,
      "recursion_limit": 120,
      "in_task_keep_recent": 16,
      "tool_msg_threshold": 500
    },
    "policy_path": "config/budget_policy.json",
    "complexity_policy_path": "config/complexity_policy.json",
    "policy_gate": {"min_confidence": 0.7, "min_sample_size": 20},
    "ttl_by_risk_profile": {
      "HIGHLY_COMPRESSED": 86400,
      "PARAMETRIC_DYNAMIC": 1209600,
      "IMMUNE_OR_STATIC": 7776000,
      "dag_checkpoint_step": 604800
    },
    "gc": {"on_startup": true, "cron": "03:00"},
    "memory": {"index_cache_max": 512, "pool_max_cached": 128},
    "thread": {"reuse": true, "keep_recent_turns": 4, "trim_on_each_turn": true},
    "checkpoint": {"backend": "sqlite", "sqlite_path": "./data/checkpoints/agent_threads.sqlite"}
  }
}
```

---

## 7. 落地清单与回归验证

| # | 文件 | 改动 | 对应决策 | 回归验证 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `infra/backends/permissions.py` | 不改逻辑，仅确认 `resolve_and_validate` 可直接复用 | D1 | 现有权限单测全绿 |
| 2 | `infra/backends/factory.py` | 抽 `create_guard()`，`create()` 内部改调它 | D1 | 三 profile 构造等价性对比 |
| 3 | `infra/backends/verification.py`（新建） | `verify_claims`，逐条走 guard | D1/D2 | 单测：虚拟根、越权、敏感文件、不存在四类 |
| 4 | `infra/deepagent/runner.py` | 捕获接力信号时调用 `verify_claims` 写 imprint | D1/D2 | 构造硬熔断，断言 imprint 三字段 |
| 5 | `app/application.py` | `checkpointer` 由 lifespan 注入 | D3 | 重启后同 session 二次请求命中历史 |
| 6 | `app/application.py` | `_prepare_turn` 增加轮次裁剪 | D9 | 连续 10 轮后 messages 长度稳定 |
| 7 | `components/internal_knowledge/storage/local_markdown_storage.py` | `_doc_index_cache` 加 LRU 上界 | D4 | 灌入 > 上限文件，断言条目数封顶 |
| 8 | `components/internal_knowledge/memory/session_pool.py` | 新增 `evict_cache_only` | D4 | 断言驱逐后磁盘文件仍在 |
| 9 | 新增 GC 模块 | 启动 + 每日按 TTL 删目录 | D4 | 伪造旧 mtime，断言被删且指标先落库 |
| 10 | `config/system_config.py` + `agent_settings.json` | 新增 `ExecutionBudgetConfig` | D6 | 非法值启动失败；合法值生效 |
| 11 | `app/assembly/stages/05_planning_pipe.py` | 从配置读预算构造 planner/dispatcher | D6/D14 | 改配置后并发/重规划值随之变化 |
| 12 | `infra/deepagent/spec.py` | 预算字段由 `execution_budget` 注入 | D6 | 改配置后 worker 轮次随之变化 |
| 13 | `infra/deepagent/middlewares/__init__.py` | `_build_context_window` 显式透传 `tool_msg_threshold` | D6 | 改配置后压缩阈值随之变化（构造后断言实例属性） |
| 14 | `components/routing/router.py` | `params` 顺序修正 + 白名单校验 | D12/E3 | 构造 `slots={"intent": "x"}`，断言主键不被覆盖 |
| 15 | 新增预算解析器 | 四级键 + 门禁 + `source` 落日志 | D11/D13/D14/D16 | 四层分别构造 miss，断言逐层回退与 source |
| 16 | 新增 `complexity` 派生 | 四维打分 + `max(declared, derived)` | D13 | 构造高低组合，断言取高 + drift 日志 |
| 17 | 新增 L3 存储 | 事件流 + 幂等 + 快照折叠 | D10 | 重复 `event_id` 不重复写入 |
| 18 | `components/reflection/`（新建包） | 独立反思组件：`budget_miner` / `agent` / `subscriber`，记忆体侧订阅保持不恢复 | D5 | 事件触发后仅落 debug，不直接进 gold/release |
| 19 | `config/execution_budget.py`（新建） | `ExecutionBudgetConfig` 子模型 + `spec_overrides` / `planner_params` / `dispatcher_params` | D6 | 数值域非法即启动失败；新增旋钮不改装配代码 |
| 20 | `app/assembly/param_binding.py`（新建） | `bind_kwargs` 按签名自适应绑定参数 | D6 | 多余候选不抛 TypeError；`**kwargs` 目标全量透传 |
| 21 | `infra/checkpoint/`（新建包） | 后端注册表 + 延迟绑定代理 + memory/sqlite 打开器 | D3 | 未绑定即抛错；sqlite 重开连接后历史仍在 |
| 22 | `api/server.py` | lifespan 内 `open_for(checkpoint)` 打开后端并 `bind_checkpointer` | D3 | 启动日志出现 `Checkpoint=sqlite`，shutdown 后连接关闭 |
| 23 | `app/application.py` | 默认检查点改为 `DeferredCheckpointSaver`；新增 `bind_checkpointer` | D3 | 注入外部 saver 时不覆盖，仅告警 |
| 24 | `app/application.py` | `_atrim_history` + `_aprepare_turn`，`RemoveMessage` 逐条移除 | D9 | 12 条历史 → keep=8 时剩 8 条 + 本轮 2 条 |
| 25 | `schemas/planning_events.py` | 新增 `BudgetUsageTrace`；`TaskVerifiedSuccessEvent.budget_usage` 可选字段 | D5 | 快照字段与 `BudgetResolution` 同名同义，可直接消费 |
| 26 | `components/planning/dispatcher.py` | 新增 `_budget_trace` 埋点 + `_apply_worker_budget` 相位 2 注入 | D5/D14 | 验真事件携带快照；`source/card_id/policy_version` 全程可回放 |
| 27 | `components/reflection/budget_miner.py`（新建） | 纯函数挖掘：触顶追加余量 / 未触顶收紧 / 历史加权 | D5 | 零 LLM 参与，同一快照两次挖掘结果完全一致 |
| 28 | `components/reflection/agent.py`（新建） | 读取现有卡 → 生成候选 → 落盘 debug | D5 | `gold`/`release` 写入被 guard 拒绝且不建目录 |
| 29 | `components/reflection/subscriber.py`（新建） | `TaskVerifiedSuccessEvent` 订阅（priority 30） | D5 | 注册自发现，装配层零硬编码 |
| 30 | `infra/budget/policy_compiler.py`（新建） | 门禁回编译 → `budget_policy.json` | D11 | 未过门禁卡不入选；`__unknown__` 不落种子 |
| 31 | `protocols/budget.py`（新建） | `BudgetAwareWorkerProtocol.apply_budget` | D14 | 非预算执行器静默跳过，不抛异常 |
| 32 | `infra/deepagent/middlewares/context_window.py` | 新增 `ROUND_BUDGET_VAR` 运行期预算覆盖 | D14 | 覆盖生效后中间件静态属性不变（无需重建图） |
| 33 | `infra/deepagent/runner.py` + `components/agents/generic_workers.py` | `apply_budget` 实现与池适配器透传 | D14 | 注入值随执行结束复位，不污染后续任务 |
| 34 | `components/internal_knowledge/memory/user_store.py`（新建） | `UserMemoryStore`：复合身份键 / 事件流幂等 / 折叠快照 / 保留期归档 / 租户索引 | D10 | 重复事实不重复落盘；超期事件入 `archive/` 后不参与折叠 |
| 35 | `components/internal_knowledge/memory/ops/user_fact_op.py`（新建） | `store_user_fact` / `read_user_profile` 两个注册算子 | D10 | 算子自发现注册；`user_store=None` 返回 `[L3_DISABLED]` 不抛错 |
| 36 | `components/internal_knowledge/memory/router.py` + `__init__.py` | `MemoryOpContext.user_store` 字段 + 门面两个薄转发 + 工厂导出 | D10 | 既有算子签名不变；`IsomorphicMemoryRouter` 仍满足 `RuntimeMemoryProtocol` |
| 37 | `infra/observability/legacy_context.py` | 新增 `tenant_id` / `user_id` ContextVar 与 getter，`bind` / `reset` 扩为 6 元组 | D10 | 旧 4 元组调用点无需改动即可复位 |
| 38 | `schemas/api.py` + `api/server.py` + `app/application.py` | `ChatTurnRequest` 增加 `tenant_id` / `user_id` 并全链路透传绑定 | D10 | 未传 `user_id` 时 L3 自动关闭并 warn |
| 39 | `infra/tools/memory_tools.py` + `app/container.py` + `infra/maintenance/scheduler.py` | `memory__store_user_fact` 工具、`build_user_memory_store` 工厂、`MaintenanceTask` 协议化调度 | D10 | 工具自发现注册；同一 `GcScheduler` 承载 GC 与折叠 |

**实施顺序建议**（按依赖关系，避免返工）：

```text
第 1 批（无依赖，先做）：D6 配置归一化 → D3 lifespan 注入 → D9 轮次裁剪
第 2 批（依赖第 1 批）：D1/D2 核验双轨 → D4 内存治理与 GC
第 3 批（依赖 D6）：D12/D13 派生 → D14/D15/D16 四级键解析
第 4 批（依赖第 3 批）：D11 policy 文件 → D5 反思 agent 接入（已完成）
第 5 批（独立）：D10 L3 用户级存储（已完成）
```

**为什么先做 D6**：D14 的预算注入、D13 的阈值、D4 的 TTL 全部要落进 `execution_budget`。若先改业务代码再补配置，会出现"改两次"。

**第 1 批进度**：D6 / D3 / D9 已完成并通过冒烟（清单 #5 / #6 / #10 ~ #13 / #19 ~ #24）。

| 验证项 | 方式 | 结果 |
| :--- | :--- | :--- |
| D6 配置生效 | 复制配置改 `worker.max_rounds=48` / `tool_msg_threshold=1200` / `defaults.max_concurrency=6` | `DeepWorkerSpec`、`DeepAgentContextWindowMiddleware`、dispatcher 候选参数同步变化 |
| D3 持久化 | 同一 thread 写入 6 轮 → 关闭连接 → 重开连接读回 | 10 条历史完整存活（模拟进程重启） |
| D3 lifespan | `TestClient(srv.app)` 走真实 lifespan | `/health` 200；`DeferredCheckpointSaver` 已绑定 `AsyncSqliteSaver` |
| D9 裁剪 | 12 条历史按 keep=8 裁剪后继续一轮 | 稳定为 8 + 本轮 2 = 10 条，消息 id 无重复 |

**已知边界**：同步 `invoke_turn` 走 `_prepare_turn` 不做裁剪（保持同步签名，避免隐式事件循环）；线上入口均为异步，异步路径已覆盖。

**第 2 批进度**：D1 / D2 / D4 已完成并通过冒烟（清单 #7 ~ #9 / #14 ~ #18 / #25 ~ #28）。

| 验证项 | 方式 | 结果 |
| :--- | :--- | :--- |
| D1 轨道 B 核验 | 交接文本含真实路径 / 缺失路径 / 越界路径各一条 | 分别落入 `verified_files` / `missing_files` / `rejected_by_guard`，越界项不进入可信集合 |
| D1 单一守卫 | 工具链与核验器共用 `BackendFactory.create_guard()` | roots / rules 语义同源，未出现第二套构造逻辑 |
| D1 控制流无侵入 | 捕获 `ProcessCulminationRelaySignal` 后仅增强 imprint 再原样重抛 | 原有接力熔断行为不变，核验结果作为附加线索注入 |
| D4 索引上界 | 单会话写入 40 张卡片，`index_cache_max=32` | `index_cache_size` 稳定 32，重复命中不增长 |
| D4 缓存驱逐 | `evict_cache_only` 后检查磁盘与池容量 | 内存实例移除、磁盘文件保留；池上限 128 生效 |
| D4 分档 GC | 造 HIGHLY_COMPRESSED 过期会话 + 新鲜会话 + 8 天前 dag 卡片 | 过期会话整目录删除，新鲜会话保留，dag 卡片单独清除 |
| D4 先归档后删除 | 归档写入失败时模拟 | 跳过删除，指标不丢失 |
| D4 定时调度 | `GcScheduler.next_run_at()` | 正确落到次日 `03:00`；lifespan 启动时先扫一遍再挂常驻任务 |
| D4 会话档位声明 | 计划创建时 `declare_session_profile` | `_session_meta.json` 写入 `risk_profile`，GC 按其分档 |

**已知边界**：`test_event_driven_planning_smoke.py` 因引用已不存在的 `CapabilityWorkerRegistry` 在收集阶段失败，属既有断裂，与本批改动无关。


**第 3 批进度**：D12 / D13 / D14 / D15 / D16 已完成并通过冒烟（清单 #14 ~ #18，另新增注册自发现来源与配置三件套）。

| 验证项 | 方式 | 结果 |
| :--- | :--- | :--- |
| D12 归一化与白名单 | `derive_coarse_task_type("Complex-Plan")` / `("weird_intent")` | 分别得 `complex_plan` / `__unknown__`，键不漂移 |
| D12 低基数签名 | 4 步单 worker vs 4 类 worker 的 `complex_plan` | 分别得 `complex_plan/write\|1` / `complex_plan/write\|4+`，桶数可控 |
| D12/E3 主键防覆盖 | `_merge_params` 注入 `slots={"intent":"hacked","target_domain":"chat"}` | `intent` / `target_domain` / `skip_knowledge` 保持系统权威值，其余槽位原样透传 |
| D13 四维打分 | 4 步 + 深依赖 + 含落盘 + 4 类执行器 | `derived_complexity=high` |
| D13 保守单调 | `effective_complexity("low", "high")` | 返回 `high`，`has_drift=True` |
| D14 相位分离 | 相位 1 `chitchat` vs 相位 2 `complex_plan` | 相位 1 落 level_3 静态兜底；相位 2 命中 level_2 种子（48 轮 / 并发 6 / 接力 6） |
| D15 键基数策略 | 同一 plan 走 `general_qa` | 返回裸 `general_qa`，不追加 `worker_sig` |
| D15 未知类型不落卡 | 相位 2 `intent="weird"` | `task_type=__unknown__`，落 level_3 兜底 |
| D16 门禁逐层回退 | 细键/粗键样本不足 | 自动回退下一层，`source` 如实记录层级 |
| 注册自发现 | `build_budget_resolver` 后检查来源列表 | `WikiBudgetCardSource(level 0/1, gated)` + `PolicySeedSource(level 2, ungated)`，装配层零硬编码 |
| 装配接线 | 完整 `run_all` 后检查 dispatcher | `budget_resolver` 已注入；`planner._max_probe_rounds=4`（相位 1 收紧生效） |
| 卡片主键安全 | `budget_card_artifact_id("complex_plan/write\|4+","high")` | 得 `budget_policy__complex_plan_write-4+__high`，路径非法字符已转义 |

**已知边界（第 4 批已收口）**：相位 2 的 `max_rounds` 现经 `BudgetAwareWorkerProtocol.apply_budget()` 注入 worker 运行期——由 `ROUND_BUDGET_VAR` 在 `awrap_model_call` 内覆盖轮次阈值，**无需重建中间件与图实例**；未实现该协议的执行器保持 D6 静态档位（24/48）兜底，仍满足保守单调原则。
---

**第 4 批进度**：D5 / D11 / D14 worker 预算能力协议已完成并通过冒烟（清单 #18 / #25 ~ #33，新增 `tests/test_budget_reflection_smoke.py`）。

| 验证项 | 方式 | 结果 |
| :--- | :--- | :--- |
| D5 确定性挖掘 | 实际 12 轮 / 上限 24 轮，接力 2 / 上限 6 | `max_rounds=15`、`max_step_relays=3`、`confidence=0.57`，同一快照多次挖掘结果完全一致 |
| D5 触顶追加余量 | `rounds_used == max_rounds == 24` | 产出 29 轮，只会超配不会欠配 |
| D5 历史样本加权 | 现有卡 30 轮 / 4 样本 + 新观测 15 轮 | 收敛为 `(30×4+15)/5 = 27`，`policy_version=v1.5` |
| D5 debug 落盘可回读 | `reflect()` 后按 `WikiBudgetCardSource` 解析 | 落 `debug/information/budget_policy__<task_type>__<complexity>.md`，解析出 `max_rounds=15` |
| D5 三阶段治理 | `write_stage="gold"` 越权写入 | 返回 `None`、日志记录拒绝原因，**不创建任何目录** |
| D5 订阅闭环 | 发布 `TaskVerifiedSuccessEvent(budget_usage=...)` | 无需装配层显式调用即落盘，`handled == 1` |
| D11 门禁回编译 | debug 样本 5 / gold 样本 25 | 仅 gold 卡进入种子（`source_stage=gold`），debug 卡被门禁拦下 |
| D14 运行期覆盖 | `ROUND_BUDGET_VAR=1` + 静态 24 轮 | 立即触发硬熔断；中间件 `_max_rounds` 仍为 24（无需重建图） |
| D14 协议透传 | 池适配器 → Runner → ContextVar | 注入 9 后 `_budget_max_rounds=9`；注入 0 被钳为 1 |

**已知边界**：反思 agent 依赖知识库可用（`internal_knowledge.enabled` 且 `vault_root` 非空），关闭知识库时装配层注入 `None`，订阅者静默跳过；`test_event_driven_planning_smoke.py` 仍为既有断裂（`CapabilityWorkerRegistry` 已不存在），与本批无关。

---

**第 5 批进度**：D10 L3 用户级存储与消费侧注入已完成并通过冒烟（清单 #17 / #34 ~ #39，新增 `tests/test_l3_user_memory_smoke.py` 共 13 项断言）。

| 验证项 | 方式 | 结果 |
| :--- | :--- | :--- |
| D10 复合身份键 | `user_key("tenant_a","alice@example.com")` 对比换租户 / 换用户 | 16 位十六进制稳定不变，三种组合互不相同 |
| D10 目录无 PII | 检查 `user_dir` 路径字符串 | 目录名仅哈希，`alice` / `example.com` 均不出现在路径中 |
| D10 空身份拒绝 | `tenant_id=""` / `user_id="   "` | 抛 `ValueError`，不会退化为默认用户 |
| D10 事件幂等 | 同一 `fact` + `fact_key` 提交两次 | 第二次返回 `written=False`，事件流仍为 1 行 |
| D10 折叠取最新 | 同 `fact_key` 先写"偏好英文"再写"偏好中文" | `profile.facts.lang` 为"偏好中文"，另一键独立成条 |
| D10 保留期归档 | `now_fn` 拨回 400 天写旧事件，再拨回当天折叠（保留 30 天） | `archived_events=1`，旧月文件进 `archive/`，`facts` 仅剩新事实 |
| D10 坏行容错 | 事件文件追加半截非法 JSON | 跳过坏行、其余事件正常折叠，不抛异常 |
| D10 批量折叠 | 3 用户 + 手工注入缺 `user_id` 的索引条目 | `scanned=3 / folded=3 / skipped=1` |
| D10 算子门面 | `store_user_fact` 两次 + `read_user_profile` | 分别返回 `[L3_STORED]` / `[L3_IDEMPOTENT]` / `[L3_PROFILE]` |
| D10 降级 | `MemoryOpContext` 未注入 `user_store` | 两个算子均返回 `[L3_DISABLED]`，不抛异常 |
| D10 工具门禁 | 未绑定上下文与绑定 `tenant_x/user_x` 各调用一次 | 前者 `[L3_DISABLED]` 且零落盘；后者落盘 1 条并可折叠出 `theme` |
| D10 调度复用 | `GcScheduler(store, "03:00", name=...)` 的 `next_run_at` | 04:00 → 次日 03:00；01:00 → 当日 03:00 |
| D10 单例共享 | 同 `(root, salt)` 两次 `get_user_memory_store` | 返回同一对象；换盐得到不同实例 |
| D10 快照视图 | `profile_view` 分别在快照存在 / 快照被删 / 空用户三种状态调用 | 分别返回快照内容 / 即时折叠结果并落盘 / 空 dict，均不抛异常 |
| D10 消费侧注入 | 写入事实后调用 `_prepare_turn` | `user_profile["l3_facts"]` 为 `{fact_key: fact}` 扁平结构；未带 `user_id` 时该键不出现 |
| D10 全装配启动 | `TestClient(app)` 走真实 lifespan | `/health` 200，日志出现 `l3-profile-fold` 定时任务已启动（每日 03:00），shutdown 正常停止 |
| D10 装配单例一致 | `services["user_store"]` / `router.ctx.user_store` / lifespan 工厂返回实例 | 三者为同一对象，写锁与索引天然一致 |

**已知边界（第 5 批）**：L3 写入依赖请求显式携带 `user_id`，网关未透传时仅 warn 并降级为 L2 行为；`profile.json` 由启动折叠与每日 `03:00` 折叠刷新，两次折叠之间读到的快照最多滞后一天，实时读由 `profile_view` / `read_user_profile` 的即时折叠兜底；同一轮请求内写入的事实不会回流到本轮 `user_profile`，下一轮请求才可见（与 L2 会话内记忆职责分离）；`test_event_driven_planning_smoke.py` 仍为既有断裂，与本批无关。

---

## 8. 未闭合项与风险

### 8.1 待实现时确认（不影响决策定档）

| # | 待确认项 | 影响面 | 建议默认 |
| :--- | :--- | :--- | :--- |
| 1 | GC 调度载体：lifespan 内起 `asyncio` 常驻任务，还是外部 cron | D4 | lifespan 内常驻任务（零外部依赖） |
| 2 | L3 `events` 归档保留天数与折叠频率 | D10 | **已闭合（第 5 批）**：`l3.retention_days=180`、`l3.fold_cron="03:00"`、`l3.fold_on_startup=true` |
| 3 | 预算卡解析器是否复用 `LocalMarkdownStorage` 的索引 | D11 | 独立轻量解析器（避免污染检索缓存） |
| 4 | `RemoveMessage` 裁剪与 `add_messages` reducer 的交互验证 | D9 | 先在测试图验证再上主图 |
| 5 | SqliteSaver 单文件是否按租户分库 | D3/D10 | 单库 + `tenant_id` 进 `thread_id` 前缀（预留） |

### 8.2 风险登记

| 风险 | 触发条件 | 缓解 |
| :--- | :--- | :--- |
| 裁剪后意图识别退化 | `keep_recent_turns` 设得过小（如 2） | 硬下限 4，与 `intent_recognition.context_window_turns` 联动校验 |
| RAG 预算卡与 policy.json 长期漂移 | 反思 agent 写卡但未回编译 | drift 告警 + 每周自动回编译 |
| `worker_sig` 桶数仍超预期 | `complex_plan` 用法发散 | 观察 30d，桶数 > 20 则降档为"仅 `write`/`readonly`" |
| L3 目录明文泄露 PII | 目录用明文 `user_id` | 强制哈希目录，明文只进受 guard 保护的 `_index.json` |
| GC 误删活跃会话 | mtime 未随写入刷新 | GC 以"最后写入时间"为准，且跳过当日活跃 session |

---

## 9. 验收标准（DoD）

| 编号 | 验收项 | 判据 |
| :--- | :--- | :--- |
| A1 | 收口核验无双套路径语义 | 轨道 B 的 `verify_claims` 与轨道 A 工具使用**同一** `WorkspacePathGuard` 实例类型；`grep` 无 `Path.exists()` 形式的独立核验 |
| A2 | 硬熔断 imprint 可信 | 构造"声明存在但实际不存在"的路径，imprint 必须出现在 `missing_files`，不得进 `verified_files` |
| A3 | 线程级持久化生效 | 进程重启后同 `session_id` 二次请求命中历史，意图识别上下文非空 |
| A4 | state 不单调增长 | 连续 10 轮请求后线程 `messages` 长度稳定在 `keep_recent_turns` 附近 |
| A5 | 内存有上界 | 灌入 200 个会话 × 50 卡片，`_doc_index_cache` 条目数 ≤ `index_cache_max`，池内 storage ≤ `pool_max_cached` |
| A6 | 缓存驱逐不删盘 | 触发 `evict_cache_only` 后磁盘卡片仍在 |
| A7 | TTL 生效且指标先落库 | 伪造旧 mtime 后 GC 删目录，且归档指标已写入统计库 |
| A8 | 配置可生效 | 只改 `agent_settings.json` 的 `execution_budget`，重启后并发/轮次/重规划随之变化，无需改代码 |
| A9 | 预算可审计可回放 | 每次预算解析在 trace 中记录 `source / card_id / policy_version / effective_complexity / task_type` |
| A10 | LLM 不直接决定数值 | 代码审查：`max_rounds` 等数值字段的所有赋值路径均不含 LLM 输出；LLM 输出仅进入 `declared_complexity` |
| A11 | 键不漂移 | `task_type` 未命中白名单时归 `__unknown__` 且不落 wiki 卡；`params["intent"]` 不被 `slots` 覆盖 |
| A12 | 20_wiki 定位未被污染 | `knowledge_rag` 检索域仍仅 20_wiki；记忆加载走独立切面；`grep` 无新增对 `runtime_memory` 的 RAG 扫描 |
| A13 | 跨会话晋升经审核 | 反思 agent 产出仅落 `debug`；`gold`/`release` 写入仍被 `WIKI_THREE_STAGE_RULES` 拦截 |
| A14 | L3 幂等与可消费 | 同一 `event_id` 重复提交不产生重复事实；未传 `user_id` 时 L3 关闭且仅 warn；写入后同一 `(tenant_id, user_id)` 的下一轮请求在 `user_profile["l3_facts"]` 中可见 |

---

## 10. 变更记录

| 版本 | 日期 | 变更 |
| :--- | :--- | :--- |
| v1.0.0 | 2026-12-14 | 首版：D1~D16 对齐收敛；D3 依赖包已安装并同步 `requirements.txt`；其余全部待编码 |
| v1.1.0 | 2026-12-15 | 第 1~3 批落地：D6/D3/D9 配置与持久化、D1/D2/D4 核验与内存治理、D12~D16 派生与四级键解析；补充第 3 批冒烟与已知边界 |
| v1.2.0 | 2026-12-15 | 第 4 批落地：D5 反思 agent（预算快照 / 纯函数挖掘 / debug 落盘 / 订阅自发现）、D11 种子回编译工具、D14 worker 预算能力协议；新增 `tests/test_budget_reflection_smoke.py` 共 14 项断言 |
| v1.3.0 | 2026-12-15 | 第 5 批落地：D10 L3 用户级记忆（复合身份键哈希目录、事件流幂等追加、每日折叠快照、保留期归档、租户索引、算子自发现、上下文身份载体、全链路透传、调度器协议复用）；新增 `tests/test_l3_user_memory_smoke.py` 共 12 项断言，全量 32 项通过 |
| v1.3.1 | 2026-12-15 | 收口：新增 L3 消费侧只读视图 `profile_view` 与 `_prepare_turn` 自动注入（`user_profile["l3_facts"]`）；L3 冒烟补至 13 项断言，全量 33 项通过；追加 §11 全量文件变更记录与 §12 配置使用指南 |
---

## 11. 文件变更记录（第 1~5 批全量）

> 统计口径：`Langgraph/` 相对 `HEAD` 的工作区状态——**修改 36 个文件、新建 36 个文件**（不含运行期产物 `data/`）。「批」列表示首次引入该改动的批次，与 §7 落地清单的 `#` 编号一一对应。

### 11.1 新建文件（36）

| # | 文件 | 批 | 作用 | 关键内容 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `config/execution_budget.py` | 1 | 预算与治理配置载体（D6 唯一数值来源） | 子模型 `BudgetDefaults` / `WorkerBudgetDefaults` / `PolicyGateConfig` / `ThreadReuseConfig` / `MemoryGovernanceConfig` / `GcConfig` / `CheckpointConfig` / `L3MemoryConfig`；`extra="forbid"` + 数值域校验；派生 `spec_overrides()` / `checkpoint_opener_params()` / `l3_store_params()` |
| 2 | `infra/param_binding.py` | 1 | 签名自适应参数绑定 | `bind_kwargs(target, candidates)` 按目标可调用对象签名裁剪候选参数；`**kwargs` 目标全量透传，多余候选不抛 `TypeError` |
| 3 | `app/assembly/param_binding.py` | 1 | 装配层统一入口 | 转导出 `bind_kwargs`，装配阶段只依赖本模块 |
| 4 | `infra/checkpoint/`（`__init__.py` / `registry.py` / `backends.py` / `deferred.py`） | 1 | 检查点后端注册表 + 延迟绑定代理（D3） | `CheckpointBackendRegistry.register/open_for` 按 `backend` 名自发现（`memory` / `sqlite`）；`DeferredCheckpointSaver` 未绑定即抛 `RuntimeError`，避免静默降级 |
| 5 | `config/agent_settings_bench_a.json` / `agent_settings_bench_b.json` | 1 | 配置对照夹具 | 两份配置仅差预算数值，用于验证「只改配置即生效」（A8） |
| 6 | `infra/backends/verification.py` | 2 | 轨道 B 落盘核验器（D1/D2） | `VerificationResult(verified / missing / rejected_by_guard)` + `verify_claims(guard, claims)`，纯代码、不调 LLM |
| 7 | `infra/maintenance/session_gc.py` | 2 | 会话 TTL 与检查点回收（D4） | `SessionGc.run() -> GcReport`（`sessions_scanned/deleted/skipped`、`checkpoints_deleted`、`bytes_freed`）；按 `risk_profile` 分档取 TTL；`JsonlArchiveRecorder` 先落归档指标再删目录 |
| 8 | `infra/maintenance/scheduler.py` | 2/5 | 每日定时任务载体 | `GcScheduler.next_run_at()` 解析 `HH:MM` 到下一次触发；第 5 批抽出 `MaintenanceTask` 协议（`run()` + `task_name`），同一调度器同时承载会话 GC 与 L3 折叠 |
| 9 | `infra/maintenance/__init__.py` | 2 | 包导出 | 对外只暴露 `SessionGc` / `GcReport` / `GcScheduler` / `JsonlArchiveRecorder` / `build_session_gc` |
| 10 | `components/internal_knowledge/memory/ops/session_meta_op.py` | 2 | 会话风险档位声明算子（D4） | `@MemoryOperationRegistry.register("declare_session_profile")`，写 `_session_meta.json` 的 `risk_profile`，供 GC 分档 |
| 11 | `config/budget_key_config.py` | 3 | 键配置加载与校验（D12/D13） | `TaskTypeCatalog`（白名单 + `unknown_key`）、`ComplexityPolicy`（四维打分 + 阈值）、`derive_coarse_task_type` 归一化 |
| 12 | `config/task_type_catalog.json` | 3 | 任务类型白名单数据 | `version` / `unknown_key="__unknown__"` / `types{chitchat, general_qa, complex_plan}`，每类带 `description` 与 `refine_by_worker_sig` |
| 13 | `config/complexity_policy.json` | 3 | 复杂度派生策略数据 | `step_count` / `dependency_depth` / `worker_count` 分档打分、`write_step` 加分、`level_thresholds{high:4, medium:2}` |
| 14 | `infra/budget/`（`__init__.py` / `keys.py` / `resolution.py` / `builder.py`） | 3 | 四级层级键解析（D11/D14/D15/D16） | `BudgetKey`（fine/coarse + `is_fine`）、`BudgetCard` / `BudgetPayload` / `BudgetResolution(source/card_id/policy_version)`、`BudgetCardSourceRegistry` 自发现、`build_budget_resolver` |
| 15 | `infra/budget/sources/`（`__init__.py` / `wiki_card.py` / `policy_seed.py`） | 3 | 卡片来源实现 | `WikiBudgetCardSource`（level 0/1，受门禁约束，按 `artifact_id` 路径存在性取卡）；`PolicySeedSource`（level 2，免门禁，读 `budget_policy.json`） |
| 16 | `protocols/budget.py` | 4 | 预算能力协议（D14） | `BudgetAwareWorkerProtocol.apply_budget(*, max_rounds)`，`@runtime_checkable`，未实现者静默跳过 |
| 17 | `components/reflection/`（`__init__.py` / `budget_miner.py` / `agent.py` / `subscriber.py`） | 4 | 反思组件（D5） | `budget_miner.py` 纯函数挖掘（零 LLM、结果确定）；`agent.py` 读现有卡 → 生成候选 → 仅落 `debug`；`subscriber.py` 订阅 `TaskVerifiedSuccessEvent`（priority 30）自发现注册 |
| 18 | `infra/budget/policy_compiler.py` | 4 | 种子回编译 CLI（D11） | `compile_policy` / `write_policy` / `main`，参数 `--vault-root` / `--catalog` / `--output` / `--policy-version` / `--min-confidence` / `--min-sample-size` / `--stages` / `--layer`；`__unknown__` 不落种子 |
| 19 | `config/budget_policy.json` | 4 | 冷启动种子数据（D11） | `policy_version="v1"` + 3 条 `entries`（task_type + complexity + 四个数值字段） |
| 20 | `components/internal_knowledge/memory/user_store.py` | 5 | L3 存储核心（D10） | `UserMemoryStore`：身份哈希目录、事件流幂等追加、折叠快照、保留期归档、租户索引、`profile_view()` 只读视图；`get_user_memory_store` 按 `(root, salt)` 进程内单例；`UserFoldReport` |
| 21 | `components/internal_knowledge/memory/ops/user_fact_op.py` | 5 | L3 读写算子（D10） | `@MemoryOperationRegistry.register("store_user_fact")` / `("read_user_profile")`；`user_store=None` 返回 `[L3_DISABLED]` 不抛错 |
| 22 | `tests/test_budget_reflection_smoke.py` | 4 | 第 4 批回归 | 14 项断言：确定性挖掘、触顶追加余量、历史加权、debug 落盘可回读、三阶段越权拦截、订阅闭环、门禁回编译、运行期覆盖与复位 |
| 23 | `tests/test_l3_user_memory_smoke.py` | 5 | 第 5 批回归 | 13 项断言：身份键稳定性、路径无 PII、空身份拒绝、事件幂等、折叠取最新、保留期归档、坏行容错、批量折叠、算子门面、降级、工具门禁、调度时刻、单例共享、快照视图 |
| 24 | `spec/Execution_Budget_And_Persistence_Alignment_Spec.md` | - | 本规范 | 决策矩阵 + 逐项详述 + 落地清单 + 变更记录 + 本 §11/§12 手册 |

### 11.2 修改文件（36）

| # | 文件 | 批 | 变更 | 关键点 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `api/server.py` | 1/2/5 | lifespan 内打开检查点后端并 `bind_checkpointer`；启动会话 GC 调度与 L3 折叠调度；两个端点透传 `tenant_id` / `user_id` 并绑定上下文 | `CheckpointBackendRegistry.open_for(...)`、两个 `GcScheduler`、`finally` 复位上下文 |
| 2 | `app/application.py` | 1/5 | 默认检查点改 `DeferredCheckpointSaver` 并新增 `bind_checkpointer`；`_atrim_history` 轮次裁剪；`_prepare_turn` 身份绑定 + L3 快照注入 | `RemoveMessage` 逐条移除；`user_profile["l3_facts"]`；同步 `invoke_turn` 不裁剪 |
| 3 | `app/container.py` | 1/5 | 池装配注入 `base_overrides`；新增 `build_user_memory_store(sys_cfg)` | 与装配阶段共用 `(root, salt)` 单例，运维脚本可直接构造 |
| 4 | `app/__init__.py` | 5 | 导出 `build_user_memory_store` | 外部脚本无需深入 `app.container` |
| 5 | `app/assembly/stages/05_planning_pipe.py` | 1/3 | planner / dispatcher 参数改由 `bind_kwargs` + 配置注入 | 新增旋钮不改装配代码 |
| 6 | `app/assembly/stages/04_agents_pool.py` | 1 | 池构造追加 `base_overrides=worker.spec_overrides()` | 预算字段进入 `DeepWorkerSpec` |
| 7 | `app/assembly/stages/02_knowledge_bus.py` | 4/5 | 装配反思 agent；L3 store 注入 `ctx.services["user_store"]` 与 `MemoryOpContext` | 知识库关闭时反思组件注入 `None`，订阅者静默跳过 |
| 8 | `config/system_config.py` | 1 | 挂载 `execution_budget: ExecutionBudgetConfig` | 启动即校验，非法值直接失败 |
| 9 | `config/__init__.py` | 1 | 导出预算配置类 | 与既有配置导出风格一致 |
| 10 | `config/agent_settings.json` | 1/2/5 | 新增 `execution_budget` 全段（`static_table` / `defaults` / `worker` / 门禁 / 数据文件路径 / `ttl_by_risk_profile` / `gc` / `memory` / `thread` / `checkpoint` / `l3`） | 唯一运行期配置入口，见 §12 |
| 11 | `infra/backends/factory.py` | 2 | 抽出 `create_guard()`，`create()` 内部改调它 | 工具链与核验器共用同一守卫构造（A1） |
| 12 | `infra/deepagent/runner.py` | 2/4 | 捕获接力信号时增强 imprint（核验三字段）；实现 `apply_budget` | 原样重抛，不改变既有熔断行为 |
| 13 | `infra/deepagent/spec.py` | 1 | 新增 `tool_msg_threshold` 字段 | 压缩阈值由配置驱动 |
| 14 | `infra/deepagent/pool.py` | 1 | 支持 `base_overrides`（逐字段覆盖，用户 `overrides` 优先） | 预算默认值统一入口 |
| 15 | `infra/deepagent/default_workers.json` | 1 | 删除硬编码 `max_rounds` / `recursion_limit` / `in_task_keep_recent` | 预算唯一来源改为 `execution_budget` |
| 16 | `infra/deepagent/middlewares/context_window.py` | 1/4 | 新增 `ROUND_BUDGET_VAR` 运行期轮次覆盖；读取 `tool_msg_threshold` | 覆盖生效时中间件静态属性不变，无需重建图 |
| 17 | `infra/deepagent/middlewares/__init__.py` | 1 | `_build_context_window` 显式透传 `tool_msg_threshold` | 避免默认值吞掉配置 |
| 18 | `components/agents/generic_workers.py` | 4 | 池适配器 `apply_budget` 透传至 Runner | 相位 2 注入链路闭环 |
| 19 | `components/planning/dispatcher.py` | 4 | 新增 `_budget_trace` 埋点与相位 2 `_apply_worker_budget` | trace 进 `TaskVerifiedSuccessEvent.budget_usage`，可回放 |
| 20 | `components/planning/strategies/dag_planner.py` | 3/4 | 实现 `apply_budget`（只收紧不放开） | 相位 1 粗键预算生效 |
| 21 | `components/planning/telemetry.py` | 2 | 计划创建时 `declare_session_profile` 声明 `risk_profile` | 声明独立于落盘结果，落盘失败不连累 GC 分档 |
| 22 | `components/routing/router.py` | 3 | `_merge_params` 顺序修正 + 白名单校验 | `intent` / `target_domain` / `skip_knowledge` 不被 `slots` 覆盖（A11） |
| 23 | `components/internal_knowledge/storage/local_markdown_storage.py` | 2 | `_doc_index_cache` 加 LRU 上界 | 由 `memory.index_cache_max` 控制 |
| 24 | `components/internal_knowledge/memory/session_pool.py` | 2 | 新增 `evict_cache_only` 与池容量上界 | 驱逐只出内存、不删磁盘（A6） |
| 25 | `components/internal_knowledge/memory/router.py` | 5 | `MemoryOpContext.user_store` 字段 + `store_user_fact` / `read_user_profile` 两个薄转发 | 既有算子签名与门面行为不变 |
| 26 | `components/internal_knowledge/memory/__init__.py` | 5 | 导出 `UserMemoryStore` / `get_user_memory_store` / `UserFoldReport` | 装配层与外部脚本统一入口 |
| 27 | `infra/observability/legacy_context.py` | 5 | 新增 `tenant_id` / `user_id` ContextVar 与 getter；`bind/reset` 扩为 6 元组 | 旧 4 元组调用点无需改动即可复位 |
| 28 | `infra/tools/memory_tools.py` | 5 | 新增 `memory__store_user_fact` 工具（自发现注册） | 未绑定 `user_id` 返回 `[L3_DISABLED]`，绝不写默认用户 |
| 29 | `schemas/api.py` | 5 | `ChatTurnRequest` 新增 `tenant_id`（默认 `"default"`）/ `user_id`（可选） | `user_id=None` 时 L3 自动降级并 warn |
| 30 | `schemas/plan.py` | 3 | 新增 `declared_complexity` / `derived_complexity` | `derived_complexity` 标记 `derived=True` 为只读字段 |
| 31 | `schemas/base.py` | 3 | `SelfIntrospectable` 跳过 `derived=True` 字段 | 派生字段不污染 LLM 输出契约（A10） |
| 32 | `schemas/planning_events.py` | 4 | 新增 `BudgetUsageTrace`；`TaskVerifiedSuccessEvent.budget_usage` 可选字段 | 字段与 `BudgetResolution` 同名同义 |
| 33 | `protocols/persistence.py` | 5 | `RuntimeMemoryProtocol` 增加 `store_user_fact` | 门面契约与实现同步 |
| 34 | `protocols/planning.py` | 3/4 | 新增 `BudgetAwarePlannerProtocol` | 可选能力协议，未实现即跳过 |
| 35 | `protocols/__init__.py` | 3/4 | 导出新协议 | 与既有协议导出风格一致 |
| 36 | `requirements.txt` | 1 | 新增 `langgraph-checkpoint-sqlite` / `aiosqlite` | D3 SQLite 检查点依赖 |

### 11.3 配置 / 数据 / 运行期产物

| 路径 | 类型 | 说明 |
| :--- | :--- | :--- |
| `config/agent_settings.json` | 配置（修改） | 唯一运行期入口；`execution_budget` 段见 §12.1 |
| `config/budget_policy.json` | 数据（新建） | 冷启动预算种子，由 §12.7 的 CLI 回编译 |
| `config/task_type_catalog.json` | 数据（新建） | 任务类型白名单，新增类型改此文件 |
| `config/complexity_policy.json` | 数据（新建） | 复杂度四维打分与阈值 |
| `data/checkpoints/agent_threads.sqlite` | 运行期产物 | 线程检查点库（`checkpoint.backend=sqlite` 时自动创建，勿提交） |
| `data/gc_archive/sessions.jsonl` | 运行期产物 | 会话归档指标（先落库后删目录） |
| `data/user_memory/` | 运行期产物 | L3 事件流 / 画像 / 归档（含明文身份索引，勿提交） |
| `<runtime_memory_root>/<session>/_session_meta.json` | 运行期产物 | 会话风险档位声明，GC 分档依据 |

### 11.4 回归资产

| 文件 | 覆盖决策 | 断言数 | 状态 |
| :--- | :--- | :--- | :--- |
| `tests/test_budget_reflection_smoke.py` | D5 / D11 / D14 | 14 | 全绿 |
| `tests/test_l3_user_memory_smoke.py` | D10 | 13 | 全绿 |
| 全量 `pytest tests --ignore=tests/test_event_driven_planning_smoke.py` | D1~D16 | 33 | 33 passed |

**既有断裂**：`tests/test_event_driven_planning_smoke.py` 引用已不存在的 `CapabilityWorkerRegistry`，收集阶段失败，与本规范改动无关。

---

## 12. 配置与使用指南

### 12.1 配置入口与生效方式

- **唯一入口**：`config/agent_settings.json` 的 `execution_budget` 段；另有三个被引用的数据文件（`budget_policy.json` / `task_type_catalog.json` / `complexity_policy.json`）。
- **加载链**：`AgentSystemConfig.load_from_json()` → `ExecutionBudgetConfig`（`extra="forbid"` + 数值域校验）→ 装配阶段经 `bind_kwargs` 注入 planner / dispatcher / worker pool / GC / 检查点 / L3。
- **生效方式**：配置对象 frozen，改完必须重启进程；越界值或未知字段会在启动阶段直接失败，不会带病运行。
- **多配置切换**：环境变量 `AGENT_CONFIG_PATH` 指向另一份配置文件即可（灰度 / 对照，见 `agent_settings_bench_a.json` / `bench_b.json`）。

现网默认值（完整段，逐字对应 `config/agent_settings.json`）：

```json
{
  "static_table": { "low": 8, "medium": 24, "high": 48 },
  "defaults": { "max_concurrency": 4, "max_replans": 3, "max_step_relays": 8, "max_probe_rounds": 5 },
  "worker": { "max_rounds": 24, "recursion_limit": 120, "in_task_keep_recent": 16, "tool_msg_threshold": 500 },
  "policy_path": "./config/budget_policy.json",
  "complexity_policy_path": "./config/complexity_policy.json",
  "task_type_catalog_path": "./config/task_type_catalog.json",
  "policy_gate": { "min_confidence": 0.7, "min_sample_size": 20 },
  "ttl_by_risk_profile": {
    "HIGHLY_COMPRESSED": 86400,
    "PARAMETRIC_DYNAMIC": 1209600,
    "IMMUNE_OR_STATIC": 7776000,
    "dag_checkpoint_step": 604800
  },
  "gc": { "on_startup": true, "cron": "03:00", "default_risk_profile": "PARAMETRIC_DYNAMIC", "archive_path": "./data/gc_archive/sessions.jsonl" },
  "memory": { "index_cache_max": 512, "pool_max_cached": 128 },
  "thread": { "reuse": true, "keep_recent_turns": 4, "trim_on_each_turn": true },
  "checkpoint": { "backend": "sqlite", "sqlite_path": "./data/checkpoints/agent_threads.sqlite" },
  "l3": { "enabled": true, "root": "./data/user_memory", "salt": "isomorphic-l3", "retention_days": 180, "fold_cron": "03:00", "fold_on_startup": true }
}
```

#### 12.1.1 功能开关矩阵

| 功能 | 开关 | 关闭后的行为 |
| :--- | :--- | :--- |
| D6 执行预算 | 无开关（始终生效） | — |
| D3 线程检查点 | `checkpoint.backend = "memory"` | 进程重启后线程历史丢失（仅调试用） |
| D9 轮次裁剪 | `thread.trim_on_each_turn = false` | 历史无限增长，不推荐 |
| D4 会话 GC | 依赖 `internal_knowledge.enabled` | 不启动 GC 调度，磁盘会话目录不回收 |
| D5 反思 agent | 依赖 `internal_knowledge.enabled` 且 `vault_root` 非空 | 订阅者注入 `None`，事件不触发反思 |
| D10 L3 | `l3.enabled` + 请求带 `user_id` + `internal_knowledge.enabled` | 工具返回 `[L3_DISABLED]`，`user_profile["l3_facts"]` 不出现 |

### 12.2 D6 执行预算：数值旋钮怎么配、怎么验证

| 旋钮 | 默认 | 建议范围 | 作用 | 改动后的可观测差异 |
| :--- | :--- | :--- | :--- | :--- |
| `static_table.low/medium/high` | 8 / 24 / 48 | 1~200 | level_3 静态兜底轮次 | 复杂任务单执行器轮次上限随之变化 |
| `defaults.max_concurrency` | 4 | 1~16 | 计划并发度 | dispatcher 同时推进的步骤数 |
| `defaults.max_replans` | 3 | 0~10 | 重规划上限 | 异常后的重规划次数 |
| `defaults.max_step_relays` | 8 | 1~20 | 单步接力上限 | 单步内交接次数 |
| `defaults.max_probe_rounds` | 5 | 1~10 | 相位 1 探测轮次 | planner 预探深度 |
| `worker.max_rounds` | 24 | 1~120 | 执行器轮次上限（相位 1 静态档） | `DeepWorkerSpec.max_rounds` |
| `worker.recursion_limit` | 120 | 1~500 | LangGraph 递归硬上限 | 硬熔断阈值 |
| `worker.in_task_keep_recent` | 16 | 4~64 | 任务内保留消息条数 | 任务内压缩后的保留量 |
| `worker.tool_msg_threshold` | 500 | 50~2000 | 工具消息字符阈值 | 任务内压缩触发早晚 |
| `policy_gate.min_confidence` | 0.7 | 0~1 | 卡片生效置信门槛 | 未达标卡片被跳过并回退下一层 |
| `policy_gate.min_sample_size` | 20 | 1~200 | 卡片最小样本数 | 样本不足回退下一层 |

**解析顺序**（数值只从这四级取，LLM 不参与）：

```text
level_0 细键 (task_type + worker_sig + complexity)  <- 20_wiki 预算卡，受门禁
level_1 粗键 (task_type + complexity)               <- 20_wiki 预算卡，受门禁
level_2 policy 种子 (task_type + complexity)        <- budget_policy.json，免门禁
level_3 静态表 (effective_complexity)               <- static_table，永远兜底
```

**典型用法**：

1. 「只想按复杂度分档」：把 `task_type_catalog.json` 里各类的 `refine_by_worker_sig` 设为 `false`，并把 `budget_policy.json` 的 `entries` 置为空数组（或直接删除该文件，保持 level_3 兜底）。
2. 「复杂任务更省」：把 `static_table.high` 从 48 降到 24，重启即可，无需改代码。
3. 「执行器单轮更保守」：调 `worker.max_rounds`；若同时存在 level_0/1/2 卡片，卡片值优先于 `static_table`，但相位 2 注入只收紧不放开。

**验证方式**：

- 预算 trace 中出现 `source=level_0|level_1|level_2|level_3`、`card_id`、`policy_version`（A9）。
- 用 `agent_settings_bench_a.json` / `bench_b.json` 两次启动，对比同一请求的 worker 轮次与并发即可确认「改配置即生效」（A8）。

### 12.3 D3 线程检查点：跨重启保留线程历史

配置：

```json
"checkpoint": { "backend": "sqlite", "sqlite_path": "./data/checkpoints/agent_threads.sqlite" }
```

使用方式（无需任何业务代码改动）：

- `backend="sqlite"`：lifespan 内 `CheckpointBackendRegistry.open_for(checkpoint)` 打开 `AsyncSqliteSaver` 并 `bind_checkpointer`，目录自动创建；进程重启后同 `session_id` 的下一轮请求自动命中历史。
- `backend="memory"`：仅内存保存，进程退出即丢失，适合本地调试与单测。
- 验证：启动日志出现检查点后端与绑定信息；重启后同 session 的第二轮请求意图识别上下文非空（A3）。
- 注意：`DeferredCheckpointSaver` 在未绑定前调用会抛 `RuntimeError`，这是刻意设计，避免「静默无持久化」；多进程部署请勿共用同一 SQLite 文件并发写。

### 12.4 D9 轮次裁剪：控制 state 单调增长

配置：

```json
"thread": { "reuse": true, "keep_recent_turns": 4, "trim_on_each_turn": true }
```

| 旋钮 | 作用 | 说明 |
| :--- | :--- | :--- |
| `reuse` | 同 `session_id` 复用同一 thread | 关闭则每轮新线程（等价无记忆） |
| `keep_recent_turns` | 保留最近 N 轮原文 | 硬下限 4，与 `intent_recognition.context_window_turns` 联动校验 |
| `trim_on_each_turn` | 每轮准备阶段裁剪 | 关闭则历史无限增长 |

使用方式：无需调用，异步入口（`ainvoke_turn` / `astream_turn`）在 `_prepare_turn` 自动执行；裁剪用 `RemoveMessage` 逐条移除，不使用「清空重写」，避免 `add_messages` reducer 冲突。更早结论以独立字段（L2 摘要）注入，不塞回 `messages`。

验证：连续 10 轮后 `messages` 长度稳定在 `keep_recent_turns × 2 + 本轮` 附近（A4）；日志可见裁剪前后条数。

**已知边界**：同步 `invoke_turn` 不做裁剪（保持同步签名，避免隐式事件循环）；线上入口均为异步。

### 12.5 D4 内存治理与磁盘 GC

配置：

```json
"memory": { "index_cache_max": 512, "pool_max_cached": 128 },
"gc": { "on_startup": true, "cron": "03:00", "default_risk_profile": "PARAMETRIC_DYNAMIC", "archive_path": "./data/gc_archive/sessions.jsonl" },
"ttl_by_risk_profile": { "HIGHLY_COMPRESSED": 86400, "PARAMETRIC_DYNAMIC": 1209600, "IMMUNE_OR_STATIC": 7776000, "dag_checkpoint_step": 604800 }
```

| 旋钮 | 作用 |
| :--- | :--- |
| `memory.index_cache_max` | 单会话文档索引缓存条目上界（LRU），超出即淘汰最久未用 |
| `memory.pool_max_cached` | 池内 storage 实例上限，超出走 `evict_cache_only`（只出内存、不删磁盘） |
| `gc.on_startup` | 启动时先扫一遍再挂常驻定时任务 |
| `gc.cron` | 每日触发时刻（`HH:MM`，24 小时制，本地时区） |
| `gc.default_risk_profile` | 会话未声明档位时使用的默认 TTL 档 |
| `gc.archive_path` | 归档指标 JSONL 路径（先落库再删目录） |

TTL 档位语义（秒）：

| 档位 | 默认值 | 语义 |
| :--- | :--- | :--- |
| `HIGHLY_COMPRESSED` | 86400（1 天） | 高压缩时效，过期即回收 |
| `PARAMETRIC_DYNAMIC` | 1209600（14 天） | 参数化动态，默认档 |
| `IMMUNE_OR_STATIC` | 7776000（90 天） | 静态免疫，长期保留 |
| `dag_checkpoint_step` | 604800（7 天） | 计划步骤检查点，独立于会话整体 TTL |

**档位怎么声明**：计划创建时由 `telemetry.py` 自动调用 `declare_session_profile` 写入 `_session_meta.json`（`risk_profile` 来自计划时效风险）。也可手动声明：

```python
await runtime_memory.dispatch_op(
    "declare_session_profile",
    session_id="sess_001",
    risk_profile="IMMUNE_OR_STATIC",
)
```

**手动跑一轮 GC**（排查用）：

```python
from config import AgentSystemConfig
from infra.maintenance import JsonlArchiveRecorder, build_session_gc

cfg = AgentSystemConfig.load_from_json("config/agent_settings.json")
gc = build_session_gc(
    cfg.execution_budget,
    runtime_root=cfg.internal_knowledge.runtime_memory_root,
    recorder=JsonlArchiveRecorder(cfg.execution_budget.gc.archive_path),
)
report = gc.run()
print(report.sessions_scanned, report.sessions_deleted, report.bytes_freed)
```

**验证**：伪造旧 mtime 后 GC 删目录，且归档指标先落库；`evict_cache_only` 后磁盘卡片仍在（A6 / A7）。

### 12.6 D12 任务类型 / D13 复杂度：数据文件怎么改

#### 12.6.1 `config/task_type_catalog.json`

```json
{
  "version": "1.0",
  "unknown_key": "__unknown__",
  "types": {
    "chitchat":     { "description": "纯社交寒暄、礼貌问候与身份询问", "refine_by_worker_sig": false },
    "general_qa":   { "description": "技术问答、概念解释、单文档查询或单步文本处理", "refine_by_worker_sig": false },
    "complex_plan": { "description": "需拆解多步、跨维度对比或存在先后依赖的复杂任务", "refine_by_worker_sig": true }
  }
}
```

| 字段 | 作用 |
| :--- | :--- |
| `unknown_key` | 未命中白名单时的归一键（默认 `__unknown__`），保证键不漂移（A11） |
| `refine_by_worker_sig` | 是否在键中追加低基数 `worker_sig` 桶（`write` / `1`、`write` / `4+`），用于区分同一任务类型的执行形态 |
| `description` | 仅作文档与人工核对，不参与运行时逻辑 |

**新增一种任务类型（4 步）**：

1. 在 `types` 下加键（键名必须与路由层输出的 `task_type` 归一化结果一致，如 `complex_plan`）。
2. 若希望它有自己的预算档：在 `budget_policy.json` 的 `entries` 加一条 `task_type + complexity + 四数值`；否则继续走 level_3 静态表兜底。
3. 重启进程（配置 frozen）。
4. 验证：trace 的 `task_type` 为新键；构造一个非法 `intent`，应归 `__unknown__` 且**不落 wiki 卡**。

#### 12.6.2 `config/complexity_policy.json`

```json
{
  "step_count":       { "tiers": [ { "upto": 1, "score": 0 }, { "upto": 3, "score": 1 }, { "upto": null, "score": 2 } ] },
  "dependency_depth": { "tiers": [ ... ] },
  "worker_count":     { "tiers": [ ... ] },
  "write_step":       { "score": 1 },
  "level_thresholds": { "high": 4, "medium": 2 }
}
```

| 维度 | 含义 |
| :--- | :--- |
| `step_count` | 计划步骤数分档打分 |
| `dependency_depth` | 步骤依赖深度分档打分 |
| `worker_count` | 执行器种类数分档打分 |
| `write_step` | 计划含落盘/写文件步骤时的固定加分 |
| `tiers[].upto` | 该档上限；`null` 表示无上限兜底档 |
| `level_thresholds` | 总分 >= `high` 判 high；>= `medium` 判 medium；否则 low |

**权威值与 LLM 的边界（A10）**：

- `declared_complexity`：LLM 自评，仅作提示，缺省可为 `None`。
- `derived_complexity`：代码四维打分派生，标记 `derived=True`，不参与 LLM 输出契约（`SelfIntrospectable` 会跳过）。
- `effective_complexity = max(declared, derived)`：只升不降，两者不一致时记 drift 日志。

**调法**：想更早判 high → 降低 `level_thresholds.high`；想压降 high 占比 → 提高阈值或调低 `write_step.score`。

### 12.7 D11 预算种子回编译：CLI 怎么跑

前置条件：

- 知识库已启用且 `vault_root` 下有 `20_wiki/<stage>/<layer>/budget_policy__<task_type>__<complexity>.md`（`artifact_id` 由 `budget_card_artifact_id()` 派生，非法字符已转义）。
- 卡片 front-matter 使用 `key: value` 行，键为 `max_rounds` / `max_step_relays` / `max_replans` / `max_concurrency`。

命令：

```powershell
python -m infra.budget.policy_compiler --vault-root "..\workspace\knowledge_vault\20_wiki" --catalog "config\task_type_catalog.json" --output "config\budget_policy.json" --policy-version v2 --min-confidence 0.7 --min-sample-size 20
```

| 参数 | 默认 | 含义 |
| :--- | :--- | :--- |
| `--vault-root` | 必填 | 20_wiki 根目录 |
| `--catalog` | 必填 | 读取 `types` 白名单，避免为非白名单类型生成种子 |
| `--output` | 必填 | 输出 `budget_policy.json` |
| `--policy-version` | `v1` | 写入种子版本号，会随解析结果进 trace |
| `--min-confidence` / `--min-sample-size` | 0.7 / 20 | 门禁；未达标卡片不入选 |
| `--stages` | `gold,release,debug` | 允许采样的阶段；生产建议只保留 `gold,release` |
| `--layer` | `information` | 卡片所在层 |

行为要点：`__unknown__` 不落种子；输出中每条含 `source_stage`，便于审计。运行后重启进程使新 `policy_version` 生效。

验证：trace 中 `policy_version=v2`，且命中 `source=level_2`。

### 12.8 D14 相位 2 运行期预算注入

| 相位 | 时机 | 注入方式 | 生效范围 |
| :--- | :--- | :--- | :--- |
| 相位 1 | 规划（`dag_planner`） | `apply_budget(max_rounds=...)`（粗键） | 探测轮次等规划参数，只收紧不放开 |
| 相位 2 | 执行（`dispatcher`） | `BudgetAwareWorkerProtocol.apply_budget(max_rounds=...)` → `ROUND_BUDGET_VAR` | 单个执行器的模型调用轮次，执行结束自动复位 |

使用方式：

- 内置执行器（`DeepAgentWorkerRunner` / 池适配器）已实现该能力，无需配置。
- 自定义执行器只要实现 `apply_budget(self, *, max_rounds: Optional[int] = None) -> None` 即被 `@runtime_checkable` 协议识别；未实现者静默跳过，回退 `worker.max_rounds` 静态档（保守单调，不欠预算）。
- 注入值钳制：`<=0` 按 `1` 处理；覆盖发生在 `awrap_model_call` 内，中间件静态属性不变，无需重建图。

验证：注入 9 后中间件运行期 `_budget_max_rounds=9`，静态 `_max_rounds` 仍为配置值；执行结束（含异常）后复位，不污染后续任务。

### 12.9 D5 反思 agent：跨会话晋升闭环

启用条件：`internal_knowledge.enabled=true` 且 `vault_root` 非空；否则装配层注入 `None`，订阅者静默跳过。

工作方式：

1. `TaskVerifiedSuccessEvent`（含 `budget_usage` 快照）发布后，`ReflectionSubscriber`（priority 30，自发现注册）触发。
2. `budget_miner` 纯函数挖掘：触顶 → 追加余量；未触顶 → 收紧；有历史卡 → 样本加权收敛。零 LLM、同一快照多次结果完全一致。
3. `agent` 生成候选卡，落盘到 `debug/information/budget_policy__<task_type>__<complexity>.md`。

晋升路径（三阶段治理）：

```text
反思产出(debug) --人工审核--> gold --审核--> release
```

- 反思 agent **只能写 `debug`**；写 `gold` / `release` 会被 `WIKI_THREE_STAGE_RULES` 拒绝且不创建目录（A13）。
- 晋升后跑 §12.7 的 CLI 回编译，再重启使种子生效。

验证：发布事件后订阅 `handled == 1`；落盘卡可被 `WikiBudgetCardSource.parse_budget_card` 解析出 `max_rounds`。

### 12.10 D1/D2 落盘核验：唯一可信的「已完成」依据

- 轨道 A（工具链）：写文件仍走 `WorkspacePathGuard` 校验。
- 轨道 B（交接宣称）：`DeepAgentWorkerRunner` 捕获 `ProcessCulminationRelaySignal` 时调用 `verify_claims(guard, claims)`，把结果写入 imprint 三字段后**原样重抛**，不改变既有熔断行为。

```python
from infra.backends.verification import verify_claims

result = verify_claims(guard, ["/src/app.py", "/src/not_exist.py", "C:/Windows/system32"])
result.verified            # 真实存在且通过守卫的路径
result.missing             # 通过守卫但不存在
result.rejected_by_guard   # 被守卫拒绝（越权/敏感）
```

使用要点：只有 `verified` 可作为「已落盘」依据；`missing` 表示宣称与事实不符（A2）；守卫实例必须来自 `BackendFactory.create_guard()`，与工具链同源（A1）。


### 12.11 D10 L3 用户级记忆：配置、写入、读取、运维

#### 12.11.1 配置

```json
"l3": {
  "enabled": true,
  "root": "./data/user_memory",
  "salt": "isomorphic-l3",
  "retention_days": 180,
  "fold_cron": "03:00",
  "fold_on_startup": true
}
```

| 旋钮 | 作用 | 说明 |
| :--- | :--- | :--- |
| `enabled` | L3 总开关 | 关闭后装配层不注入 `user_store`，工具与算子返回 `[L3_DISABLED]` |
| `root` | 存储根目录 | 相对进程工作目录；首次写入自动创建 |
| `salt` | 目录名哈希盐 | 换盐等于换命名空间（历史事实对新盐不可见），非必要不轮换 |
| `retention_days` | 事件保留天数 | 超期事件按月移入 `archive/`，不再参与折叠 |
| `fold_cron` | 每日折叠时刻 | `HH:MM`，由 `GcScheduler` 常驻任务承载 |
| `fold_on_startup` | 启动先折叠一次 | 冷启动后首个请求即可读到最新画像 |

前置依赖：`internal_knowledge.enabled=true`（关闭则整套记忆门面不装配）。

#### 12.11.2 请求契约（必须显式携带身份键）

```bash
curl -X POST http://localhost:8000/v1/agent/chat \
  -H "Content-Type: application/json" \
  -d "{\"session_id\": \"sess_001\", \"user_message\": \"以后都用中文回答我\", \"tenant_id\": \"acme\", \"user_id\": \"u_1001\"}"
```

流式端点 `/v1/agent/chat/stream` 同样支持这两个字段。

| 字段 | 默认 | 缺省后果 |
| :--- | :--- | :--- |
| `tenant_id` | `"default"` | 单租户部署可长期缺省 |
| `user_id` | `None` | L3 读写自动关闭，日志 warn，行为退回纯 L2 |

身份键**绝不从 `session_id` 推导**——猜错会永久污染该用户的 L3。

#### 12.11.3 写入（三条路径，同一存储）

1. **模型工具**（推荐，自然触发）：`memory__store_user_fact(fact="偏好中文回答", fact_key="lang")`。工具自发现注册；未绑定 `user_id` 时直接返回 `[L3_DISABLED]`，不会写默认用户。
2. **门面算子**：`store_user_fact(tenant_id, user_id, fact, fact_key)`，与工具同一实现。
3. **脚本 / 批处理**：

```python
from app import build_user_memory_store
from config import AgentSystemConfig

cfg = AgentSystemConfig.load_from_json("config/agent_settings.json")
store = build_user_memory_store(cfg)
event_id, written = store.append_fact(
    tenant_id="acme", user_id="u_1001", fact="偏好中文回答", fact_key="lang",
)
```

幂等语义：`event_id` 由事实内容确定性派生；同一 `(tenant_id, user_id, fact_key, fact)` 重复提交返回相同 `event_id` 且 `written=False`，不追加第二行。

#### 12.11.4 读取（三条路径）

1. **自动注入（默认消费方式）**：轮次准备阶段读取折叠快照并写入 `user_profile["l3_facts"]`：

```python
state["user_profile"]["l3_facts"]   # {"lang": "偏好中文回答"}
```

该键随既有 `intent_graph` / `execution_graph` 透传，下游节点零改动即可消费。

2. **门面算子**：`read_user_profile(tenant_id, user_id)` 返回文本回执（`[L3_PROFILE]` / `[L3_EMPTY]` / `[L3_DISABLED]`）。

3. **脚本直读**：

```python
store.profile_view("acme", "u_1001")   # {"lang": "偏好中文回答"}
```

`profile_view` 优先读 `profile.json`；快照缺失时即时折叠一次并落盘，因此读侧不会读到空画像。

#### 12.11.5 目录布局

```text
data/user_memory/
└─ acme/                              # tenant_id（经 _safe_segment 转义）
   ├─ _index.json                     # 租户内用户索引：{users: {user_key: {tenant_id, user_id, first_seen, last_seen}}}
   └─ a0c4158a0245da71/               # user_key = sha256(tenant:user:salt)[:16]
      ├─ events/2026-12.jsonl         # 事件流（append-only，按月分文件）
      ├─ profile.json                 # 折叠快照（当前有效画像）
      └─ archive/2025-06.jsonl        # 超保留期归档（不再参与折叠）
```

- 明文身份只存在 `_index.json` 中，路径不含 PII（邮箱 / 手机号不会成为目录名，也不受 Windows 非法字符影响）。
- 事件每条含 `event_id` / `schema_version` / `tenant_id` / `user_key` / `fact_key` / `source_session` / `source_trace` / `ts`。

#### 12.11.6 折叠、归档与运维

```python
store.fold("acme", "u_1001")    # 单用户折叠：先归档超期事件，再按 fact_key 取最新
store.fold_all()                # 按租户索引批量折叠，单用户异常计入 skipped
store.run()                     # 折叠调度入口（lifespan 与每日 cron 调用的就是它）
```

`UserFoldReport` 字段：`users_scanned` / `users_folded` / `events_archived` / `users_skipped`。

| 操作 | 做法 | 说明 |
| :--- | :--- | :--- |
| 立即刷新画像 | `store.run()` 或 `profile_view()` | 无需等每日 03:00 |
| 审计历史事件 | `store.load_events(t, u, include_archived=True)` | 含归档事件，用于回溯 |
| 调小保留期 | 改 `retention_days` 后重启 | 下次折叠即归档超期月文件 |
| 换命名空间 | 改 `salt` 后重启 | 旧目录保留但不再被读取，需要迁移请自行搬目录 |

#### 12.11.7 回执码速查

| 回执 | 含义 | 处理 |
| :--- | :--- | :--- |
| `[L3_STORED]` | 新事实已落盘 | 正常 |
| `[L3_IDEMPOTENT]` | 相同事实重复提交 | 预期行为，无需处理 |
| `[L3_PROFILE]` | 读到折叠画像 | 正常 |
| `[L3_EMPTY]` | 尚无已折叠事实 | 先写入，或调 `store.run()` |
| `[L3_DISABLED]` | 未携带 `user_id` / L3 或知识库关闭 | 补 `user_id`，检查两个开关 |
| `[MEMORY_DISABLED]` | 运行时记忆后端未装配 | 检查装配阶段是否注入 `runtime_memory` |

#### 12.11.8 注意事项

- **单进程假设**：`get_user_memory_store` 是进程内单例（按 `(root, salt)` 缓存），写锁与索引一致性只在单进程内成立；多进程部署请让每个进程使用独立 `root`，或改造成外部存储。
- **写入即时可见性**：同一轮请求内写入的事实不会回流到本轮 `user_profile`，下一轮请求生效（与 L2 会话内记忆的职责分离）。
- **勿提交运行期数据**：`data/user_memory/` 含明文身份索引，必须加入版本控制忽略项。
- **PII 合规**：若业务要求连索引也不落明文，可只保留 `user_key` 并外部维护映射表（当前实现为便于审计保留明文）。

### 12.12 常用命令速查

```powershell
# 全量回归（忽略既有断裂的 event_driven_planning 冒烟）
python -m pytest tests -q --ignore=tests/test_event_driven_planning_smoke.py

# 仅跑本规范的回归资产
python -m pytest tests/test_budget_reflection_smoke.py tests/test_l3_user_memory_smoke.py -q

# 启动服务（FastAPI 应用实例在 api/server.py: app）
python -m uvicorn api.server:app --host 0.0.0.0 --port 8000

# 预算种子回编译（见 §12.7）
python -m infra.budget.policy_compiler --vault-root "..\workspace\knowledge_vault\20_wiki" --catalog "config\task_type_catalog.json" --output "config\budget_policy.json" --policy-version v2
```

### 12.13 上线前自检清单

| # | 检查项 | 通过判据 |
| :--- | :--- | :--- |
| 1 | 配置合法 | 服务能正常启动（非法值会直接启动失败） |
| 2 | 检查点生效 | 启动日志显示检查点后端已绑定；重启后同 session 能续上下文 |
| 3 | 裁剪生效 | 连续多轮后 `messages` 长度稳定（A4） |
| 4 | GC 生效 | 启动日志出现 GC 调度已启动；`data/gc_archive/sessions.jsonl` 有记录 |
| 5 | L3 生效 | 启动日志出现 `l3-profile-fold` 定时任务；带 `user_id` 的请求能写入并在下一轮注入 |
| 6 | 预算可审计 | trace 含 `source` / `card_id` / `policy_version` |
| 7 | 反思可用 | 知识库开启时订阅者已注册；产出只出现在 `debug` |
| 8 | 数据不入库 | `data/` 下运行期产物已加入忽略项 |
