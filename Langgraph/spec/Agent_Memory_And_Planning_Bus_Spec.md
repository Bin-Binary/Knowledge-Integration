# 架构设计规范（Spec）：同构记忆引擎（Isomorphic Memory Engine）—— 融合事件驱动规划与双轨记忆沉淀架构

- **文档版本**: `v3.2.0`（融合 Event Bus 与 `think` 规划台定稿版）
- **文档状态**: `APPROVED FOR PHASE 1`
- **建议落点**: `/spec/Isomorphic_Memory_Engine.md`
- **关联组件**: `internal_knowledge` (`LocalMarkdownStorage`, `PipelineEnvelope`, `organization`), `AsyncEventBus`, `ThinkTool`

---

## 1. 核心架构定位与设计目标

### 1.1 背景与核心痛点
在多智能体（Multi-Agent）与长链路复杂任务执行中，传统架构面临三大核心瓶颈：
1. **上下文膨胀（Context Bloat）**：子代理探索产生的万字日志与代码切片直接回传主上下文，导致推理延迟飙升、注意力稀释甚至触发 Token 溢出。
2. **静态规划僵化**：传统的同步线性循环（`Think -> Act -> Observe`）无法在子任务执行期间实时响应外部环境突变或异步子代理的新发现。
3. **经验孤岛**：会话内的排障过程与有效代码路径随会话结束而销毁，无法低成本转化为跨会话的全局生产知识。

### 1.2 架构破局：三位一体协同底座
本规范提出以 **100% 复用现有 `internal_knowledge` 四大底座能力**（四层抽象粒度 `Information -> Labeling -> Relating -> Ontology` + 三层生命周期隔离 `debug -> release -> gold` + `PipelineEnvelope` 黑板模式 + 单层独立落盘 `save_informations`）为核心，引入 **`think` 空壳规划工具** 与 **异步事件总线（Event Bus）**，构建“感知-推演-记忆”闭环：

```text
[用户请求 / 外部状态变化]
         │
         ▼
┌────────────────────────────────────────────────────────────────┐
│                Async Event Bus (异步事件总线)                   │
│         * 严格遵循 Pass-by-Reference (仅传递 MemoryRef 句柄)    │
└──┬─────────────────────────┬───────────────────────────────┬───┘
   │ (1) 触发/重规划          │ (2) 异步派发子任务             │ (5) 验真通过闭环
   ▼                         ▼                               ▼
┌─────────────────────┐   ┌────────────────────────┐   ┌────────────────────────────┐
│  Think 空壳工具      │   │   Sub-Agents (子代理)   │   │ CandidatePromotionPipeline │
│  (零副作用规划台)     │   │                        │   │ (轨道二：离线图谱沉淀)      │
└──────────┬──────────┘   └──────────┬──────▲──────┘   └─────────────┬──────────────┘
           │ 规划快照外置              │      │                       │
           │ (<15ms L1 直写)          │      │ 100% 无损水合          │ 异步提炼 (0ms 阻塞)
           ▼                         ▼      │                       ▼
┌───────────────────────────────────────────┐          ┌────────────────────────────┐
│ 轨道一：WorkingMemoryEngine (会话级物理隔离) │          │ 轨道二：Global Knowledge    │
│ 10_inbox/runtime_memory/<session_id>      │          │ 20_wiki (debug->release)   │
└───────────────────────────────────────────┘          └────────────────────────────┘
```

### 1.3 四大核心设计原则
1. **零新轮子原则（Zero Reinvention）**：不引入独立的文本摘要/改写小模型，完全基于 `LocalMarkdownStorage` 的 `Information` 卡片与 `mtime_ns` 内存索引实现原文外置与检索。
2. **传引用而非传值（Pass-by-Reference）**：主智能体上下文与 Event Bus 消息体中严禁携带大段原始文本，全链路统一使用轻量级 `[MemoryRef: info_<id>]` 句柄流转。
3. **快慢路径物理隔离（Fast/Slow Path Isolation）**：在线运行期仅走纯本地磁盘 I/O（`<15ms`）；重型 LLM 图谱提炼（`Labeling -> Relating -> Ontology`）完全剥离至任务验真后的异步后台管线。
4. **规划与执行解耦（Decoupled Planning）**：通过 `think` 工具显式结构化推理状态，并通过事件总线驱动子任务并发与动态重规划。
## 2. 双轨同构记忆引擎规范（一套内核，物理隔离）

基于现有 `LocalMarkdownStorage` 与 `create_default_knowledge_engine(vault_root=...)` 工厂，实例化两个物理隔离、底层数据结构 100% 同构的引擎实例，分别承担在线高速缓存与离线长期知识沉淀职责。

### 2.1 轨道一：会话级运行时工作记忆体（`WorkingMemoryEngine`）
- **实例作用域**：会话级隔离（`SessionVaultPool` 按 `session_id` 动态挂载，任务完结可归档或按 TTL 清理）。
- **物理存储路径**：`../workspace/knowledge_vault/10_inbox/runtime_memory/<session_id>/`
- **运行期四大标准原语**：
  1. **毫秒级 L1 直写（Fast-Path Write）**：
     - 严禁在在线运行期调用 `3.2 / 3.3 / 3.4` 阶段的重型 LLM 图谱加工管线。
     - 直接调用 `LocalMarkdownStorage.save_informations([Information(...)])`，以纯本地磁盘 I/O（目标延迟 `< 15ms`）落盘至 `debug/information/info_<id>.md`。
  2. **轻量引用句柄（`MemoryRef`）**：
     - 落盘成功后，仅向主上下文及事件总线返回结构化引用字符串，格式强制约束为：
       `[MemoryRef: info_<8位哈希> | 主题: <topic_tag> | 摘要: <不超过50字的核心结论与行号定位>]`
  3. **100% 无损原文水合（Lossless Hydration）**：
     - 下游子智能体（如 `general-purpose`、`code-fixer`）在接收到 `MemoryRef` 后，按需调用 `storage.load_contents(["info_<id>"])`。
     - 原样读取 `# Information` 下的原始代码围栏、堆栈日志或规划快照，确保零信息折损。
  4. **运行期同构检索（In-Session Retrieval）**：
     - 在长链路多轮循环中，任意智能体均可调用 `storage.retrieve(query)`，直接复用 `LocalMarkdownStorage` 内置的 `mtime_ns` 内存索引与混合分词/向量内核检索本会话已沉淀的碎片。

### 2.2 轨道二：闭环知识候选沉淀管线（`CandidatePromotionPipeline`）
- **实例作用域**：全局共享生产知识库（联合只读基线 `code-kb`）。
- **物理存储路径**：`../workspace/knowledge_vault/20_wiki/`
- **异步晋升三大门禁与流程**：
  1. **真实执行验真门禁（Verification Gate）**：
     - 仅当主任务达成 `outcome == SUCCESS` 且通过客观验证（如单元测试通过、接口返回预期状态码、人工确认接受）时，才允许触发沉淀。
  2. **零阻塞后台提炼（Zero-Blocking Async Organization）**：
     - 通过事件总线异步唤醒或主图出口中间件（`MemoryCommitMiddleware` + `asyncio.create_task`）在后台执行，**对用户前端响应 `0ms` 阻塞**。
     - 收集本次验真通过的最终答案、有效操作序列（SOP）及命中的关键 `info_id` 原文，注入全局 `20_wiki` 引擎。
  3. **四层图谱化与三层生命周期流转**：
     - 触发 `organization.organize()`，执行完整 LLM 提炼，生成 `Labeling`（概念/故障模式）、`RelatingConcepts`（有向因果/依赖边）与 `Ontology`（领域闭环体）。
     - 初始落盘至全局 `20_wiki/debug/` 候选区，后续通过跨会话复现计数或人工 Review 晋升至 `release/` 与 `gold/`。

---
## 3. 显式规划台（`think`）与异步事件总线（Event Bus）规范

### 3.1 `think` 空壳工具契约（Explicit Planning Workbench）
`think` 是一个**无外部环境副作用（No-Op）**的内置工具，用于在执行动作前强制模型进行结构化推演，并将冗长的思考草稿自动外置到轨道一记忆体中。

#### 3.1.1 工具入参 Schema 定义
```json
{
  "name": "think",
  "description": "在调用具体执行工具或派发子任务前，用于拆解复杂目标、评估风险、关联已有 MemoryRef 并生成可执行步骤的结构化思考工作台。",
  "parameters": {
    "type": "object",
    "properties": {
      "current_goal": {
        "type": "string",
        "description": "当前阶段要解决的核心子目标"
      },
      "cited_memory_ids": {
        "type": "array",
        "items": { "type": "string" },
        "description": "本轮推演所依赖的轨道一记忆句柄 ID 列表（如 ['info_a1b2c3d4']），倒逼模型复用已有探索结果"
      },
      "reasoning_trace": {
        "type": "string",
        "description": "详细的对比分析、假设排除与逻辑推导过程（此字段将被自动外置落盘，不污染后续主对话流）"
      },
      "next_actions": {
        "type": "array",
        "items": {
          "type": "object",
          "properties": {
            "step_id": { "type": "string" },
            "target_agent": { "type": "string" },
            "instruction": { "type": "string" },
            "required_memory_refs": { "type": "array", "items": { "type": "string" } }
          },
          "required": ["step_id", "target_agent", "instruction"]
        },
        "description": "结构化的下一步行动 DAG 列表"
      }
    },
    "required": ["current_goal", "cited_memory_ids", "reasoning_trace", "next_actions"]
  }
}
```

#### 3.1.2 思考快照外置 Hook（Thought Offloading）
- **执行逻辑**：当主 Agent 调用 `think` 时，工具拦截器（Hook）将完整的 `reasoning_trace` 与 `next_actions` 封装为 `Information` 对象（`source_type="planning_snapshot"`），毫秒级直写轨道一（`WorkingMemoryEngine`）。
- **返回值压缩**：工具向 LLM 返回的 `ToolMessage` 仅包含极简确认与句柄：
  `{"status": "OK", "snapshot_ref": "[MemoryRef: info_plan_9f8e | 主题: planning | 摘要: 已生成3步执行计划]"}`
- **总线联动**：同步向 `AsyncEventBus` 发布 `PlanUpdatedEvent`。

---

### 3.2 异步事件总线（`AsyncEventBus`）事件矩阵
事件总线采用进程内轻量级异步发布-订阅模型（`asyncio.Queue` / 回调分发），作为连接“规划台”、“子代理执行群”与“双轨记忆引擎”的神经中枢。

#### 3.2.1 核心标准事件定义

| 事件名称（Event Class） | 发布者（Publisher） | 订阅者（Subscriber） | 核心 Payload 字段（严格传引用） | 触发的系统行为 |
| :--- | :--- | :--- | :--- | :--- |
| **`PlanUpdatedEvent`** | `ThinkTool` Hook | 任务调度器 (`Orchestrator`) | `session_id`, `plan_version`, `snapshot_ref`, `next_actions` | 解析 `next_actions` DAG，并发派发无依赖的子任务 |
| **`SubTaskCompletedEvent`** | 各执行子代理 (`Sub-Agent`) | 主规划器 (`Main Planner`) | `session_id`, `step_id`, `status`, `output_memory_refs: list[str]` | 汇总子任务产出的 `MemoryRef` 句柄，唤醒主 Agent 进行下一轮 `think` 或收敛 |
| **`MemoryCommittedEvent`** | `WorkingMemoryEngine` | 审计日志 / 实时监控面板 | `session_id`, `info_id`, `topic`, `byte_size` | 记录运行时记忆增量，触发上下文水位线统计 |
| **`EnvironmentAlertEvent`** | 外部监听器 / 工具异常拦截器 | 主规划器 (`Main Planner`) | `session_id`, `alert_type`, `error_ref: str` | 中断当前待执行队列，注入高优异常句柄，强制主 Agent 触发动态重规划 |
| **`TaskVerifiedSuccessEvent`** | 真实执行验真门禁 (`Verifier`) | `CandidatePromotionPipeline` | `session_id`, `task_summary`, `golden_info_ids: list[str]` | 启动**轨道二**后台异步任务，将高价值原文切片提炼入 `20_wiki/debug/` |
## 4. 控制论控制环（Cybernetic Control Loop）与系统防崩溃护栏

本架构的底层运行律严格遵循 **控制论环流图式（`Monitor ➔ Intercept ➔ Solidify ➔ Evolve`）**，通过主规划器的主动降维与基线重注，维持多智能体系统在长链路运行中的低熵稳态。

### 4.1 控制论同构映射与端到端呼吸循环（Breathing Cycle）

```text
  [Target Process: 子代理并行探索 / 外部工具流 (高熵、开放视界)]
         │
         │ 1. Dimension Stripping (降维剪切：<15ms 直写 L1 落盘)
         ▼
  [Reduced Event: MemoryCommittedEvent + 轻量 MemoryRef 句柄]
         │
         │ 2. Precipitation (印记沉淀：写入轨道一 / 验真后晋升轨道二)
         ▼
  [Imprint Legacy: 结构化 Markdown 卡片 (info_id) + 历史规划快照]
         │
         │ 3. Baseline Re-injection (基线重注：作为下一轮 cited_memory_ids 输入)
         ▼
  [Governor Activity: 主规划器调用 think 工作台 -> 发起新动作 / 塑性校准]
```

#### 标准端到端执行时序
1. **对抗性监控与截断（Monitor & Intercept）**：主规划器（Governor）通过 `think` 拆解任务并经由 `AsyncEventBus` 派发子代理（Target Process）。子代理在达到上下文阈值或完成阶段探索时，立即将万字原始日志/代码切片写入轨道一（`10_inbox/runtime_memory/<session_id>`），完成**维度剥离（Dimension Stripping）**。
2. **快照固化（Solidify）**：轨道一生成不可变的 L1 卡片（`info_<id>.md`），并通过总线投射有界事件 `MemoryCommittedEvent`（仅含 50 字节 `MemoryRef` 句柄）。
3. **基线重注与演化（Evolve）**：主规划器接收句柄，在下一轮 `think` 的 `cited_memory_ids` 中将其重注为新的认知基线；任务通过真实执行验真后，经由 `TaskVerifiedSuccessEvent` 异步提炼进轨道二（`20_wiki`），成为跨会话的全局冷启动基线（Global Imprint Legacy）。

---

### 4.2 两大控制论病理失效（Pathological Failures）与工程熔断护栏

为防止系统退化为单向死锁（`Imprint Freeze`）或高熵崩溃，Phase 1 必须在中间件层强制落地以下两项硬性护栏：

| 病理模式（Pathology） | 架构表现与触发诱因 | 强制工程护栏（Macro Invariants） |
| :--- | :--- | :--- |
| **1. 印记反噬**<br>*(Imprint Reflection Counter-bite)* | 主规划器将过时的历史 `MemoryRef`（如已修复的旧报错、废弃计划）误判为当前真实环境，在 `think` 中反复引用旧印记导致控制环死锁，丧失能动性。 | **① 塑性校准（Plastic Calibration）**：所有 `MemoryRef` 绑定单调递增的 `epoch` 版本号；当外部触发 `EnvironmentAlertEvent` 时，自动标记受影响的历史 `info_id` 为 `stale`。<br>**② 循环熔断（Cycle Guard）**：单步连续 `think` 上限 `<= 2` 次，全局重规划上限 `<= 3` 次，超限强制转入人工接管或收敛输出。 |
| **2. 过程暴政淹没**<br>*(Process Tyranny Inundation)* | 多子代理并发产生海量探索流，信息演化速率远超主规划器（Governor）的采样与消化上限，导致事件队列积压、上下文雪崩。 | **① 背压速率匹配（Rate-Matching）**：`AsyncEventBus` 配置最大并发子代理信号量（默认 `max_concurrency = 4`）与 200ms 事件微批聚合（Micro-batching）。<br>**② 强制外置阈值**：单次工具返回超过 `2,000 chars` 时，拦截器自动将其旁路转存至轨道一，强制降维为 `MemoryRef` 后再放行进入主上下文。 |

---

## 5. Phase 1 落地与验收清单（Deliverables & Acceptance Criteria）

- [ ] **双轨存储初始化**：完成 `SessionVaultPool` 封装，验证轨道一（`10_inbox/runtime_memory/<session_id>`）与轨道二（`20_wiki`）物理目录完全隔离且共享 `LocalMarkdownStorage` 内核。
- [ ] **毫秒级 L1 直写验证**：在无 LLM 参与下，单次 `save_informations` 落盘 + `MemoryRef` 句柄生成 P99 延迟 `< 15ms`；子代理通过 `load_contents` 水合原文实现 100% 字节级无损还原。
- [ ] **`think` 规划台与快照外置**：实现 `think` 工具 Schema 校验与 Thought Offloading Hook，确保长篇 `reasoning_trace` 100% 剥离出主对话流，仅留存 `snapshot_ref`。
- [ ] **异步事件总线与背压控制**：上线 `AsyncEventBus`，验证 `PlanUpdatedEvent`、`SubTaskCompletedEvent`、`TaskVerifiedSuccessEvent` 全链路严格遵循 Pass-by-Reference（Payload `< 512B`），且轨道二异步提炼对前端响应阻塞为 `0ms`。

#### 3.2.2 总线消息体硬性约束（Anti-Bloat Contract）
- **严禁传值（No Raw Text in Payload）**：任何 `Event` 对象的字段中**禁止出现超过 512 字节的原始文本、代码片段或日志正文**。所有大体积数据必须先落盘至轨道一获取 `info_id`，再以 `MemoryRef` 形式放入事件载荷。
