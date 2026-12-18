---
name: long-horizon-task-audit
description: >
  长程多智能体执行日志（Session Log）、外部计费账单（Billing Usage）与知识库产出（Knowledge Artifacts）的交叉取证、根因拓扑定位与控制论自进化闭环诊断协议。
---

# Long-Horizon Task Audit & Cybernetic Evolution Protocol

## 1. 协议约束与原语基线

1. **口径隔离（Schema & Metric Isolation）**：计费指标（`Prompt/Cached/Completion Tokens`）锚定外部账单数据源；行为指标（`Round/Folding/ToolCalls/WallClock`）锚定运行期日志。日志缺失 `usage` 遥测字段时，严禁推算局部 Token 分摊值。
2. **多源计数互证（Cross-Source Count Reconciliation）**：强制校验 `TotalSteps + RelayFuseCount == WorkerColdStartCount (Round #1)` 与 `HTTP_200_Count == PlannerCalls + WorkerRounds + ReflectorCalls`。
3. **物理路径绑定（Physical Codebase Anchoring）**：所有组件映射、架构缺陷定位与改进路线，必须绑定至仓库物理文件路径（`module/file.py::symbol`），禁止停留在抽象层级。
4. **语义压缩锚点（Semantic Compression Tokens）**：本 Skill 内定义的领域原语（如 `事后折叠缓存雪崩`、`读放大熔断死循环`、`配额契约漂移`）即人机协同的持久指令键值（Instruction Anchors），后续迭代直接通过原语键值触发对应诊断与重构范式。

---

## 2. 报告强制拓扑结构（12 章 + 附录）

### 头部元数据块
固定字段：`Task`、`SessionID`、`TraceID`、`LogPath (Lines/Size)`、`TimeRange & WallClock (ms/min)`、`BaselineReport`、`RuntimeMemoryPath`、`ReflectionCardPath`。

### `## 0. 与前序基线的对比分析`
* **`### 0.1 核心指标对照`**：Markdown 对比矩阵（墙钟、失败阶段、HTTP 状态码分布、规划探测轮次与折算、单棒执行与接力熔断、控熵剪切频次、产出体积、双链图谱质量、反思卡状态、账单 Token 矩阵、终态）。
* **`### 0.2 前序遗留项的验证结果`**：强制包含 `关联组件` 列。

  | 修复项 | 前序编号 | 关联组件（精确至物理路径/符号） | 本轮生产证据 | 结论 |
* **`### 0.3 本轮新暴露的问题`**：强制包含 `关联组件` 列，问题描述锚定语义压缩词。

  | 编号 | 问题定性（语义压缩词） | 严重度 | 关联组件（精确至物理路径/符号） | 证据锚点 |
* **`### 0.4 尚未验证的遗留项`**：列出本轮未触达执行分支的边界条件（如 `abort_event` 穿透、重规划游标约束、检查点断点续跑、单轮写入分片阈值、跨仓入库）。

### `## 1. 执行摘要`
全局 KPI 汇总表 + 一句话状态定性（界定系统所处阶段：`正确性收敛期` vs `控制论经济性调优期`）。

### `## 2. 预算分配`
* **`### 2.1 两相位解析结果`**：对比规划期与执行期 `task_type` 解析键、四级回退路径（Level 1–4）及全量配额键值对，定位子类回退盲区。
* **`### 2.2 预算利用率`**：配额阈值 vs 实测峰值对比表，标记结构性超载项与越界未钳制项。
* **`### 2.3 候选预算卡审计`**：展示反思产出的 YAML/Markdown 候选卡，执行**门禁前静态模式校验（Pre-Gate Schema Validation）**，排查分隔符漂移、Legacy 键倒缩与统计分母混用缺陷。

### `## 3. 执行时间线`
按 `路由与预算`、`规划探测`、`执行期 DAG 推进`、`反思与回包` 四阶段拆解时序，定位并行度波峰、接力熔断密集区与 SSE 事件帧分布。

### `## 4. 根因分析`
构建完整因果传导链（使用 **Mermaid 有向图** 呈现上下游点火器与放大器拓扑），逐条解剖：
1. **上下游因果链**：`事后折叠缓存雪崩` 与 `读放大熔断死循环` 的正反馈耦合机制；
2. **负载与配额失配**：批量写盘步长模型与通用探索配额的数学冲突；
3. **契约漂移**：反思生成侧与预算解析侧的 `配额契约漂移`；
4. **网关与容器缺陷**：规划器并发越界与 `装配层签名失配` 的测试覆盖盲区。

### `## 5. 接力与错误汇总`
* **`### 5.1 接力熔断明细`**：逐次记录触发步号、棒次、时间戳、熔断耗时与接力终态，核算并行重叠时间差。
* **`### 5.2 工具调用画像`**：工具频次、占比、唯一路径率（计算读写比与冗余率）。
* **`### 5.3 错误面`**：分离真实异常、`SECURITY` 策略拦截与自愈接力熔断造成的 `ERROR` 日志级别污染。
* **`### 5.4 诚实性与完成度对比`**：对比图谱机械闸门指标（`PAGES / WIKILINKS / BROKEN / ORPHANS`）与自报未闭环遗留清单。

### `## 6. 产出物清单`
分目录统计知识库产物、运行时记忆归档（`10_inbox`）、反思归档（`20_wiki`）与会话原始流文件。

### `## 7. 改进建议`（强制绑定物理文件路径）
每条整改项必须明确列出**需变更的物理文件列表**、重构原语与预期量化阈值：
* **`### 7.1 工具结果引用缓存与状态游标（解决读放大熔断死循环）`** -> 指明变更文件（如：`infra/tools/fs_cache.py`、`components/context/entropy_reducer.py`、`skills/okl-authoring/templates/*`）
* **`### 7.2 负载感知型步长预算分档`** -> 指明变更文件（如：`components/budget/resolver.py`、`config/budget_policies/*.yaml`、`components/planning/dag_planner.py`）
* **`### 7.3 单一事实来源配额契约与门禁前校验`** -> 指明变更文件（如：`components/reflection/budget_reflector.py`、`schemas/budget_policy.py`）
* **`### 7.4 增量分块流式转发、日志降级与全图装配冒烟测试`** -> 指明变更文件（如：`agents/plan_solve_agent.py`、`infra/observability/logger.py`、`tests/integration/test_assemble_smoke.py`）
* **`### 7.5 下一轮验证清单（V1–Vn）`**：定义可机械判定的布尔验收条件。

### `## 8. 会话指标汇总`
全量运行期与账单期指标速查表。

### `## 9. 总体判断`
七维星级评估矩阵（任务完成度、规划质量、调度韧性、预算治理、执行效率、可观测性、诚实性）与重构优先级排序。

### `## 10. Token 经济学交叉验证（外部账单 × 运行日志）`
* **`### 10.1 数据来源与口径声明`**
* **`### 10.2 账单算术复核`**：命中/未命中/输出单价复算、夜间折扣系数、分母对齐校验（`cache_hit / input` vs `cache_hit / total`）。
* **`### 10.3 单次调用密度`**
* **`### 10.4 行为假设逐条取证`**：使用日志精确事件计数证伪或修正账单侧推论。
* **`### 10.5 关键架构缺陷定位`**：揭示超限上下文全额计费发包后再执行截断的 `事后折叠缓存雪崩` 机理。
* **`### 10.6 未命中成本定性归因` & `### 10.7 杠杆与收益测算`**：基于标价与实付折扣系数推演成本压缩目标区间。

### `## 11. 关键洞察`
包含但不限于以下系统级洞察：
1. **系统拐点自省（Correctness-to-Economics Inflection Point）**：论证系统越过「正确性收敛拐点」（`0 失败 / 0 结构化 400 / 0 重规划`）后，主矛盾由架构修补切换为基于遥测探针的 Token 配比调优。
2. **上下文三角耦合约束（Coupled Context Optimization Triangle）**：揭示 `前缀缓存命中率`、`输入输出信噪比` 与 `单棒有效产出率` 之间的非线性耦合，证明单旋钮贪心调参引发震荡的制御机理。
3. **语义压缩词解码表（Semantic Compression Lexicon）**：沉淀本轮诊断提炼出的领域原语解码表（见第 3 节）。

### `## 12. 自进化闭环落地路线（下一轮目标）`（强制绑定物理文件路径）
* **`### 12.1 P0 传感器（Observability Sensors）`**：指明捕获底层 `usage` 字段与落盘 `economics.json` 的变更文件（如：`infra/llm/client_adapter.py`、`infra/observability/recorder.py`、`schemas/economics.py`）。
* **`### 12.2 P1 执行器（Actuator Knobs）`**：指明新增白名单限流参数与 `静态前缀固化` 的变更文件（如：`schemas/budget_policy.py`、`components/context/preflight_limiter.py`、`agents/workspace_builder.py`）。
* **`### 12.3 P2 反思冒泡（Pareto-Gated Policy Promotion）`**：定义归一化帕累托多目标评分公式、权重定标落盘规范、质量硬门禁与连续优胜升级条件，指明变更文件（如：`components/reflection/budget_reflector.py`、`components/budget/policy_store.py`）。
* **`### 12.4 分期验收目标（A/B/C 三阶段）`**
* **`### 12.5 下一轮验证清单增补` & `### 12.6 风险与对冲矩阵`**

### `## 附录 A：日志关键行索引`
记录关键状态跃迁的日志行号与原始事件锚点。

---

## 3. 语义压缩词解码表（Semantic Compression Lexicon）

本解码表作为人机共享原语协议，后续诊断与代码重构直接引用压缩词锚定问题场景与解法范式：

| 语义压缩词 | 领域锚点 | 问题场景与解法范式解码 |
| :--- | :--- | :--- |
| **`事后折叠缓存雪崩`**<br>`Post-hoc Folding Cache Avalanche` | 编译原理 / 分布式缓存 | **场景**：超限上下文（>200KB）全额计费发送后，响应阶段才执行控熵折叠，破坏前缀哈希连续性，触发下轮 `Prefix Cache` 全量失效与全价重算。<br>**解法**：将上下文治理前移为 **`事前限流 (Pre-flight Throttling)`** 与单次工具读取字节截断。 |
| **`读放大熔断死循环`**<br>`Read-Amplification Fuse Loop` | 存储系统 / 控制论 | **场景**：重复读取同一文件灌满上下文 -> 触发控熵剪切丢失取证 -> 下一轮重新读取 -> 步长撞顶（24 轮）触发硬熔断 -> 接力冷启动继续重读。<br>**解法**：构建 `(path, mtime, size)` 维度的 **`工具结果引用缓存 (Tool-Result Reference Cache)`** 与追加型文件行号游标读取。 |
| **`静态前缀固化`**<br>`Static Prefix Pinning` | LLM 推理架构 | **场景**：多并行/接力 Worker 冷启动时重复读取相同模板与规范文件，产生冷启动重复计算开销。<br>**解法**：将高频静态骨架下沉至 System Prompt 头部免疫区（`IMMUNE_OR_STATIC`），实现跨实例前缀共享。 |
| **`配额契约漂移`**<br>`Quota Schema Drift` | 配置治理 / 契约测试 | **场景**：反思生成侧与预算解析侧使用不一致键名分隔符（`write\|2_3` vs `write\|2-3`）、已废弃 Legacy 键倒缩（`max_rounds` 覆盖 `max_worker_rounds`）或混淆单步与会话累计口径。<br>**解法**：强制实施 **`单一事实来源键名常量 (Single-Source Key Constants)`** 与 **`门禁前静态模式校验 (Pre-Gate Schema Validation)`**。 |
| **`装配层签名失配`**<br>`Assembly Signature Mismatch` | 软件架构 / 依赖注入 | **场景**：单元测试覆盖独立模块，但全链路容器装配入口与中间件工厂函数的关键字参数签名不一致，引发启动期 `TypeError`。<br>**解法**：引入 **`全图装配冒烟测试 (Full-Graph Assembly Smoke Test)`** 拦截依赖注入断裂。 |
| **`单帧流式退化`**<br>`Single-Frame Streaming Degradation` | 网络协议 / SSE | **场景**：长程任务执行期仅推送状态心跳，终答复生成完毕后以单个百 KB 级 `token` 帧下发，导致首字延迟（TTFT）退化为总墙钟。<br>**解法**：在收口节点构建 **`增量分块转发管道 (Incremental Chunked Relay)`**。 |
| **`遥测盲区自进化悖论`**<br>`Telemetry-Blind Evolution Paradox` | 控制论 / 可观测性 | **场景**：系统内部缺乏 `usage` 计费传感器，反思模块无法感知真实 Token 成本，导致自动生成的预算策略陷入盲调与劣化。<br>**解法**：将底层响应 `usage` 采集与 `economics.json` 落盘设为反思器启用的 **`前置硬门禁 (Hard Precondition)`**。 |
| **`帕累托门控冒泡`**<br>`Pareto-Gated Policy Promotion` | 多目标控制论 | **场景**：单指标（如仅压低读取字符数或轮次）调优引发上下文三角耦合震荡，导致低成本低质量配置晋升。<br>**解法**：以质量硬门禁为前提，采用定标权重的 **`帕累托多目标评分 (Pareto Multi-Objective Scoring)`**，要求连续优胜方可执行权威卡升级。 |
