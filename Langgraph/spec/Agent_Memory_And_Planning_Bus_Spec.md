# 架构设计规范（Spec）：同构记忆引擎（Isomorphic Memory Engine）—— 事件驱动三层规划与双轨记忆沉淀架构

- **文档版本**: `v3.3.0`（融合三层职责解耦 `Plan-Dispatcher-SubAgent`、控制论护栏与边界对齐定稿版）
- **文档状态**: `APPROVED FOR PHASE 1`
- **建议落点**: `/spec/Agent_Memory_And_Planning_Bus_Spec.md`
- **关联组件**: `internal_knowledge` (`LocalMarkdownStorage`, `PipelineEnvelope`, `organization`), `AsyncEventBus`, `PlanOrchestrator`, `TaskDispatcher`, `ThinkTool`

---

## 1. 核心架构定位与设计目标

### 1.1 架构破局：三层执行解耦 + 双轨同构记忆
为彻底解决多智能体协作中的“上下文膨胀（Context Bloat）”、“角色职责耦合”与“经验无法跨会话沉淀”三大痛点，本规范构建了基于 **异步事件总线（`AsyncEventBus`）** 的三层分工体系，并 100% 复用 `internal_knowledge` 底座实现双轨记忆隔离：

```text
[用户请求 / 外部状态变化]
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    Async Event Bus (异步事件总线)                        │
│              * 严格遵循 Pass-by-Reference (仅传递 MemoryRef 句柄)        │
└──┬──────────────────────────┬──────────────────────────┬────────────────┘
   │ (1) 触发勘探/动态重规划    │ (2) 订阅 PlanUpdatedEvent │ (5) 验真通过闭环
   ▼                          ▼                          ▼
┌──────────────────────┐   ┌──────────────────────┐   ┌───────────────────┐
│  Plan 组件 (统筹者)   │   │ 调度组件 (Dispatcher) │   │ CandidatePromotion│
│ * 不感知具体子代理     │   │ * 感知子代理花名册     │   │ Pipeline (轨道二)  │
│ * think + 只读勘探    │   │ * 路由匹配与并发控制   │   └─────────┬─────────┘
│ * 产出抽象原子 Todos  │   └──────────┬───────────┘             │
└──────────┬───────────┘              │ (3) 派生一次性子代理       │
           │                          ▼                          │
           │               ┌──────────────────────┐              │
           │               │ Sub-Agents (执行者)   │              │
           │               │ * 单原子步/受限轮次   │              │
           │               │ * 完成即退场          │              │
           │               └──────────┬─────▲─────┘              │
           │ 规划/勘探快照外置          │     │ 100% 无损水合      │ 异步图谱提炼
           ▼                          ▼     │                    ▼
┌─────────────────────────────────────────────┐       ┌───────────────────┐
│ 轨道一：WorkingMemoryEngine (会话级物理隔离)  │       │ 轨道二：20_wiki    │
│ 10_inbox/runtime_memory/<session_id>        │       │ (debug -> gold)   │
└─────────────────────────────────────────────┘       └───────────────────┘
```

### 1.2 四大核心设计原则
1. **战略、调度与战术严格隔离**：`Plan` 只管“做什么（Todos）”，`Dispatcher` 只管“派给谁与并发控制”，`Sub-Agent` 只管“单步原子执行并退场”。
2. **无状态瞬时执行，有状态外置流转**：一次性子代理完成即销毁，跨步骤上下文 100% 通过轨道一 `WorkingMemoryEngine` 的 `MemoryRef` 句柄无损接力。
3. **传引用而非传值（Pass-by-Reference）**：主上下文与总线消息体严禁携带大段原始文本，统一使用 `[MemoryRef: info_<id>]` 流转。
4. **快慢路径物理隔离**：在线期仅走纯本地磁盘 I/O；重型 LLM 图谱提炼剥离至任务验真后的异步后台管线。

---

## 2. 三层职责边界与硬性契约（消除架构模糊点）

### 2.1 角色一：`Plan` 组件（统筹者 / Governor Activity）
- **核心定位**：全局掌控者，**完全不感知任何具体子代理的存在或实现细节**。
- **四大核心职责**：
  1. **受限勘探**：在生成计划前，使用 `think` 空壳工具与只读勘探工具（受限最大轮次 `<= 3` 轮）摸清环境现状。
  2. **原子拆解**：基于勘探结果，将目标拆解为相互独立或具备明确依赖关系的原子 `Todos`（DAG）。
  3. **进度追踪**：订阅 `TodoCompletedEvent` 与 `TodoFailedEvent`，维护全局检查点（Checkpoint）状态。
  4. **动态重规划**：感知外部环境变更（`EnvironmentAlertEvent`）或关键步骤失败，触发局部或全局重规划。
- **【边界消除契约 1】勘探期读写权限隔离**：
  - `Plan` 组件的勘探工具集**严格限定为业务环境只读**（如 `read_file`、`grep`、`list_dir`），**禁止拥有任何修改业务代码或执行高危副作用命令的写权限**（所有变更必须拆解为 Todo 交由子代理执行）。
  - `Plan` 组件唯一的“写权限”是向 **轨道一（`WorkingMemoryEngine`）** 写入规划快照与勘探摘要。

### 2.2 角色二：调度组件（`Dispatcher` / 路由与生命周期管理者）
- **核心定位**：资源调度中枢，**感知系统中注册的所有具体职能子代理花名册**，对每个原子 Todo 的派发、并发与结果回收负责。
- **核心职责**：
  1. **能力路由（Capability Routing）**：订阅 `PlanUpdatedEvent`，读取抽象 Todo 中的 `capability_tag`，匹配最合适的职能子代理（如 `CodeSearchAgent`、`PatchExecutorAgent`、`TestRunnerAgent`）。
  2. **并行调度与背压控制**：解析 Todo 依赖图（DAG），对无前置依赖的就绪 Todos 实施并发派发（受并发信号量控制）。
  3. **一次性生命周期管理**：执行 **“一代理一原子步，完成即退场（Ephemeral Lifecycle）”** 策略，防止单个子代理因多步累积导致上下文腐烂；捕获子代理超时/崩溃并上报 `TodoFailedEvent`。

### 2.3 角色三：子代理（`Ephemeral Sub-Agent` / 战术执行者）
- **核心定位**：无状态、短生命周期的原子执行器。
- **核心职责**：
  1. 接收单个原子 Todo 指令及输入句柄 `input_memory_refs`。
  2. 调用 `storage.load_contents(input_memory_refs)` **100% 无损水合**前序步骤的原始代码/日志切片。
  3. 在**受限轮次**（默认 `max_turns <= 8`）内专注完成该单一原子步骤(`max_turns -1 轮注入直写轨道一命令，防止最后一轮未落盘被退场`)。
  4. 将产物（代码变更说明、测试输出、检索切片）毫秒级 直写轨道一 `WorkingMemoryEngine`，向总线发布 `TodoCompletedEvent(output_memory_refs=[...])` 后**立即销毁退场**。

---

## 3. 双轨同构记忆引擎规范

基于现有 `LocalMarkdownStorage` 与 `create_default_knowledge_engine(vault_root=...)` 工厂，实例化两个物理隔离、底层数据结构 100% 同构的引擎实例：

### 3.1 轨道一：会话级运行时工作记忆体（`WorkingMemoryEngine`）
- **存储路径**：`../workspace/knowledge_vault/10_inbox/runtime_memory/<session_id>/`
- **【边界消除契约 2】支撑“一代理一退场”的跨步状态总线**：
  - 由于子代理执行完单步即销毁，所有中间状态必须沉淀于轨道一：
  - **毫秒级 L1 直写**：直接调用 `LocalMarkdownStorage.save_informations([Information(...)])`（纯磁盘 I/O `< 15ms`，不走 LLM 图谱加工），落盘为 `debug/information/info_<id>.md`。
  - **轻量引用句柄**：统一返回 `[MemoryRef: info_<8位哈希> | 主题: <topic> | 摘要: <不超过50字核心结论>]`。
  - **100% 无损水合**：接力子代理通过 `storage.load_contents(["info_<id>"])` 原样读取 `# Information` 代码围栏。

### 3.2 轨道二：闭环知识候选沉淀管线（`CandidatePromotionPipeline`）
- **存储路径**：`../workspace/knowledge_vault/20_wiki/`（联合只读基线 `code-kb`）
- **异步闭环流程**：
  1. **真实执行验真门禁**：仅当 `Plan` 确认所有关键 Todos 达成且通过客观验证（如单测通过）时触发。
  2. **零阻塞后台提炼**：订阅 `TaskVerifiedSuccessEvent`，通过 `asyncio.create_task` 在后台（前端响应 `0ms` 阻塞）调用 `organization.organize()`，将实证答案、SOP 及命中的 `info_id` 原文提炼为 `Labeling -> RelatingConcepts -> Ontology`，写入 `20_wiki/debug/` 等待晋升至 `release` / `gold`。

---

## 4. `think` 规划台与异步事件总线契约

### 4.1 `think` 空壳工具契约（与具体子代理完全解耦）
- **【边界消除契约 3】抽象能力标签替代具体代理名称**：`think` 输出的原子 `todos` 中严禁出现具体子代理名称，仅声明抽象的 `capability_tag` 与 `acceptance_criteria`。

```json
{
  "name": "think",
  "description": "Plan 统筹者专用工作台：在勘探与重规划阶段梳理逻辑、引用已有 MemoryRef 并输出与具体子代理无关的原子 Todos。",
  "parameters": {
    "type": "object",
    "properties": {
      "current_goal": { "type": "string", "description": "当前阶段核心目标" },
      "cited_memory_ids": {
        "type": "array",
        "items": { "type": "string" },
        "description": "本轮决策引用的轨道一记忆句柄列表（如 ['info_a1b2c3d4']）"
      },
      "reasoning_trace": {
        "type": "string",
        "description": "详细推演与权衡过程（由 Hook 自动外置落盘至轨道一，不污染主上下文）"
      },
      "todos": {
        "type": "array",
        "items": {
          "type": "object",
          "properties": {
            "todo_id": { "type": "string" },
            "depends_on": { "type": "array", "items": { "type": "string" } },
            "capability_tag": {
              "type": "string",
              "enum": ["code_explore", "file_modify", "command_exec", "doc_verify"],
              "description": "抽象能力需求标签，由 Dispatcher 负责映射到具体子代理"
            },
            "atomic_instruction": { "type": "string", "description": "单步原子执行指令" },
            "input_memory_refs": { "type": "array", "items": { "type": "string" } },
            "acceptance_criteria": { "type": "string", "description": "该原子步的客观完成标准" }
          },
          "required": ["todo_id", "capability_tag", "atomic_instruction", "acceptance_criteria"]
        }
      }
    },
    "required": ["current_goal", "cited_memory_ids", "reasoning_trace", "todos"]
  }
}
```
- **Thought Offloading Hook**：每次调用 `think` 后，Hook 自动将 `reasoning_trace` 与 `todos` 落盘至轨道一，向主上下文仅返回 `{"status": "OK", "plan_ref": "[MemoryRef: info_plan_xxx]"}`，并发布 `PlanUpdatedEvent`。

### 4.2 异步事件总线（`AsyncEventBus`）标准事件矩阵

| 事件名称 | 发布者 | 订阅者 | 核心 Payload（严格传引用 `<512B`） | 驱动行为 |
| :--- | :--- | :--- | :--- | :--- |
| **`PlanUpdatedEvent`** | `Plan` (`ThinkTool` Hook) | `Dispatcher` | `session_id`, `plan_version`, `plan_ref`, `todos` | 解析 DAG 依赖，按 `capability_tag` 路由并并发派生一次性子代理 |
| **`TodoCompletedEvent`** | `Sub-Agent` (退场前) | `Plan`, `Dispatcher` | `session_id`, `plan_version`, `todo_id`, `output_memory_refs` | `Dispatcher` 释放并发槽位并解锁下游依赖 Todo；`Plan` 更新检查点 |
| **`TodoFailedEvent`** | `Sub-Agent` / `Dispatcher` | `Plan` | `session_id`, `plan_version`, `todo_id`, `error_ref`, `retry_count` | 若超出 `Dispatcher` 单步重试上限，触发 `Plan` 介入动态重规划 |
| **`EnvironmentAlertEvent`** | 外部监听器 / 文件监控 | `Plan`, `Dispatcher` | `session_id`, `alert_type`, `error_ref` | `Dispatcher` 挂起未启动的旧版 Todos；`Plan` 触发塑性校准与重规划 |
| **`TaskVerifiedSuccessEvent`** | `Plan` (全局验收通过) | `CandidatePromotionPipeline` | `session_id`, `task_summary`, `golden_info_ids` | 异步启动**轨道二**后台图谱提炼（`0ms` 阻塞主响应） |

---

## 5. 控制论控制环（Cybernetic Control Loop）与系统防崩溃护栏

本架构的底层运行律严格遵循 **控制论环流图式（`Monitor ➔ Intercept ➔ Solidify ➔ Evolve`）**：`Plan` 作为拥有控制主权的 `Governor Activity`，通过强制降维（外置落盘为 `MemoryRef`）对抗子代理并发探索（`Target Process`）产生的上下文熵增，并将沉淀的 `Imprint Legacy` 重新注入下一轮规划基线。

### 5.1 两大控制论病理失效与强制工程护栏

| 病理模式（Pathology） | 架构表现与触发诱因 | 强制工程护栏（Macro Invariants） |
| :--- | :--- | :--- |
| **1. 印记反噬**<br>*(Imprint Reflection Counter-bite)* | `Plan` 将过时的历史 `MemoryRef` 或旧版 `plan_version` 误当成当前鲜活状态，陷入原地反复 `think` 的死锁。 | **① 塑性校准（Plastic Calibration）**：所有 `MemoryRef` 与 Todo 事件绑定单调递增的 `plan_version`；触发 `EnvironmentAlertEvent` 时自动作废旧版 `info_id`。<br>**② 轮次硬熔断**：`Plan` 勘探上限 `<= 3` 轮，单步连续 `think <= 2` 次，全局重规划上限 `<= 3` 次；子代理单次执行上限 `<= 5` 轮。 |
| **2. 过程暴政淹没**<br>*(Process Tyranny Inundation)* | 多子代理并发产生海量原始日志，流速远超 `Plan` 的上下文消化上限，导致 Token 溢出或事件雪崩。 | **① 背压速率匹配（Rate-Matching）**：`Dispatcher` 配置全局并发子代理信号量（默认 `max_concurrency = 4`）。<br>**② 强制降维拦截**：子代理单次工具返回超过 `2,000 chars` 时，拦截器自动旁路直写轨道一，强制降维为 `MemoryRef` 句柄后再流转。 |

---

## 6. Phase 1 落地与验收清单

- [ ] **双轨同构存储隔离**：完成 `SessionVaultPool` 封装，验证轨道一（`10_inbox/runtime_memory/<session_id>`）与轨道二（`20_wiki`）物理隔离且共享 `LocalMarkdownStorage` 内核，L1 直写 P99 延迟 `< 15ms`。
- [ ] **三层组件解耦实现**：实现 `PlanOrchestrator`（仅持只读勘探工具 + `think`）、`TaskDispatcher`（持子代理注册表 + 并发信号量）与 `EphemeralSubAgent`（单步完成即销毁 + `load_contents` 无损水合）。
- [ ] **契约与护栏校验**：验证 `think` Schema 剥离具体代理依赖；验证 `AsyncEventBus` 全链路 Payload `< 512B`；验证 `plan_version` 过期丢弃与轮次熔断器生效。
- [ ] **轨道二零阻塞沉淀**：验证 `TaskVerifiedSuccessEvent` 触发后台 `organization.organize()` 写入 `20_wiki/debug/` 且对主流程响应延迟增加为 `0ms`。
