# 架构设计规范（Spec）：同构记忆引擎（Isomorphic Memory Engine）——运行时工作记忆体与知识候选闭环沉淀架构

- **文档版本**: `v3.0.0`
- **建议落点**: `/spec/Isomorphic_Memory_Engine.md`
- **核心架构定位**: **同构记忆引擎（Isomorphic Memory Engine）** —— 100% 复用现有 `internal_knowledge` 组件的四大底座能力（四层抽象粒度 `Information -> Labeling -> Relating -> Ontology` + 三层生命周期隔离 `debug -> release -> gold` + `PipelineEnvelope` 黑板模式 + 单层独立落盘 `save_informations`），通过**双轨实例化**，同时驱动**【在线运行时工作记忆体（Working Memory）】**与**【离线/异步知识候选闭环沉淀（Candidate Promotion Pipeline）】**。

---

## 1. 核心架构设计：一套内核，双轨隔离（Working Memory vs. Global Knowledge）

### 1.1 为什么现有 `internal_knowledge` 是天生完美的同构记忆底座？
为了彻底解决“子代理循环叠加上下文导致响应慢，同时需要保留原文给子代理、又不想撑爆主上下文”的核心痛点，我们借鉴“合理引用（文件外置 + 按引用查原文）”的思想，但**不引入任何破坏性的新轮子或独立的文本改写小模型**。

现有的 `internal_knowledge` 组件（四层抽象粒度 `Information -> Labeling -> Relating -> Ontology` + 三层生命周期隔离 `debug -> release -> gold` + `PipelineEnvelope` 黑板模式 + 单层独立落盘 `save_informations`）正是为**“运行时记忆体（Working Memory）+ 知识候选闭环沉淀”**量身定做的完美底座：
- **不把运行时的杂乱中间过程混写进全局生产知识库 `./data/llm_wiki`**；
- 而是利用现成的 `create_default_knowledge_engine(vault_root=...)` 工厂，实例化出**两个物理隔离、同构运转的引擎实例**：

#### 轨道一：会话级运行时工作记忆体（`WorkingMemoryEngine`）
- **存储路径**：`vault_root="./data/runtime_memory/<session_id>"`（随会话物理隔离，任务结束可清理或归档）。
- **核心用法（快路径 `fast_save_note` + `load_contents` + 运行期 `retrieve`）**：
  1. **毫秒级零 LLM 延迟直写 L1**：不走昂贵的 `3.2 / 3.3 / 3.4` 全套 LLM 图谱加工（否则慢模型跑一次要几十秒，会拖垮实时响应），而是直接调用 `storage.save_informations([Information(...)])`，以纯本地磁盘 I/O 毫秒级（`<5ms`）落盘为标准 L1 卡片（`debug/information/info_<id>.md`）。
  2. **轻量引用句柄交接（Context Reference）**：落盘后只向主智能体上下文返回一个轻量引用句柄，例如：
     `[MemoryRef: info_a1b2c3d4 | 主题: auth_flow | 摘要: 登录鉴权与 Token 刷新核心链路 L45-L120]`
  3. **100% 无损原文水合（Lossless Hydration）**：下游子智能体（如 `general-purpose`）收到 `info_a1b2c3d4` 后，直接调用工具按 `artifact_id` 触发 `storage.load_contents(["info_a1b2c3d4"])`，**100% 无损读取完整原始符号切片**（`# Information` 代码围栏原样留存）。
  4. **运行期同构检索**：多智能体在长链路循环中还可随时调用 `storage.retrieve()`，复用 `LocalMarkdownStorage` 自带的 `mtime_ns` 内存索引与混合分词/向量内核检索本会话已探索过的记忆片段。

#### 轨道二：闭环知识候选沉淀路径（`CandidatePromotionPipeline`）
- **存储路径**：`vault_root="./data/llm_wiki"`（联合只读基线 `./data/code-kb`）。
- **核心用法（真实执行验真 ➔ 异步后台图谱提炼 ➔ 生命周期晋升）**：
  1. 当任务顺利达成（`outcome == SUCCESS` 且通过**真实执行验真门禁**）或智能体主动确认某条运行时记忆具备长期复用价值时；
  2. 通过**异步后台任务**（`asyncio.create_task` 或主图 `memory_commit` 节点，对用户前端响应 `0ms` 阻塞）把实证答案、成功操作步骤（SOP）及命中的 `info_id` 原文送入全局知识库引擎（`./data/llm_wiki`）；
  3. 触发 `organization.organize()` 提炼为 `Labeling`（概念/规则/故障模式）、`RelatingConcepts`（有向语义边）与 `Ontology`（知识闭环体），落盘写入全局 `debug/` 缓冲区；
  4. 完成 **“运行时工作记忆（`runtime_memory`） ➔ 真实执行验真门禁 ➔ 候选知识沉淀（`llm_wiki/debug`） ➔ 审核/复现晋升（`release` / `gold`）”** 的完整闭环！

---

### 1.2 为什么这个设计完美解决所有痛点？（四维深度对比）

| 核心痛点 | 传统做法 / 外部补丁方案的缺陷 | 同构记忆引擎（双轨运行时记忆体方案） |
| :--- | :--- | :--- |
| **1. 上下文膨胀导致推理慢** | 子智能体把 3,000 字源码/调研结果直接作为 `tool_call` 返回给主智能体，消息列表随轮次滚雪球 | 调研结果毫秒级写入运行时 `debug/information/info_xxx.md`，主智能体上下文里只留 **1 行 ID 引用 + 一句话摘要**（节省 **90%+** Input Token） |
| **2. 摘要失真，下游缺少原文** | 只传抽象摘要会导致写文档或改代码的子智能体丢失路径、行号与边界细节，产生幻觉 | L1 `Information` 天然保存**高保真原始符号切片**（`# Information` 代码围栏原样留存），下游按 `info_id` 水合读取 **100% 无损原文** |
| **3. 额外训练改写小模型成本高** | 对方方案需要单独标注数据、训练并部署文本改写小模型，增加网络 RTT 延迟与故障点 | **零额外模型成本**：写入 L1 纯本地磁盘 I/O（`<5ms`），检索复用系统自带的 `mtime_ns` 内存索引 + 双字滑窗/向量检索 |
| **4. 临时记忆污染正式知识库** | 每次探索的中间试错废话全进正式库，导致正式库噪声爆炸 | **物理与生命周期双重隔离 + 验真门禁**：运行时记忆写在会话级 `runtime_memory/`，只有最终通过真实执行验证的候选才异步送入全局 `llm_wiki/debug/` |

---

### 1.3 全链路双驱架构全景图

```text
================================================================================
              【同构记忆引擎 (Isomorphic Memory Engine) 双驱架构】
         共享同一套四层模型 (L1~L4) + KnowledgeStorageProtocol + 检索内核
================================================================================

  ┌──────────────────────────────────────────────────────────────────────────┐
  │                【轨道 A：WorkingMemoryEngine (在线运行时记忆)】             │
  │                                                                          │
  │  [1. 联邦前置检索]  FederatedKnowledgeStorage.retrieve()                  │
  │         ├─ 全局长期知识库: data/llm_wiki/ (gold=1.0, release=0.8)          │
  │         └─ 外部 Skill 基线: data/code-kb/ (high=0.65, low=0.45, 只读)     │
  │                                                                          │
  │  [2. 运行期引用闭环] LocalSandboxAgent / _explorer_subagent / Subagents   │
  │         ├─ memory__store_note  ──▶ 毫秒级直写 runtime_memory/{sid}/ (<5ms) │
  │         ├─ memory__search      ──▶ 检索本会话工作记忆 + 全局知识库         │
  │         └─ memory__read_refs   ──▶ 按 info_xxx / ont_xxx 无损水合原文      │
  └────────────────────────────────────┬─────────────────────────────────────┘
                                       │ 任务收敛后进入【真实执行验真门禁】
                                       ▼
  ┌──────────────────────────────────────────────────────────────────────────┐
  │                 【跨态转换闸门：ExecutionVerificationGate】                │
  │   校验：status=="completed" + 工具退出码==0 + 证据锚定 + 非重复防抖          │
  │     ├─ ❌ 未通过验真 ──▶ 会话级 runtime_memory 隔离丢弃（零污染）          │
  │     └─ ✅ 通过验真   ──▶ 触发后台异步任务（0ms 阻塞前端响应）              │
  └────────────────────────────────────┬─────────────────────────────────────┘
                                       │
                                       ▼
  ┌──────────────────────────────────────────────────────────────────────────┐
  │             【轨道 B：CandidatePromotionPipeline (离线候选沉淀)】           │
  │                                                                          │
  │  [3. 轨迹提纯采集] ExecutionTrajectoryAcquirer (SourceScheme.CHAT)        │
  │         └─ 提取：原始问题 + 实证答案 + 成功工具 SOP + 被引用的 info_xxx 原文 │
  │  [4. 四阶图谱组织] KnowledgeOrganizer (3.1 快筛 -> 3.2 概念 -> 3.3 边 -> 3.4 本体) │
  │  [5. 隔离落盘与晋升] data/llm_wiki/debug/ ──(复现命中/审核)──▶ gold/ (1.0) │
  │                      在联邦检索中通过 Overlay Shadowing 自动遮蔽基线偏差    │
  └──────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 双库落盘治理与六边形架构红线

### 2.1 三区物理隔离矩阵（OverlayFS 治理模型）
由于外部 `okl-ingest` / `okl-authoring` Skill 群生成的 `code-kb/`（按 `repos/{repo}/submodules/`、`flows/`、`global/` 组织的强状态文档树）与自研 `llm_wiki/`（按 `{debug|release|gold}/{information|labeling|relating|ontology}/{id}.md` 组织的扁平不可变图谱）在物理结构与更新协议上互斥，系统强制执行**三区物理隔离 + 跨库单向引用 + 检索层叠加遮蔽**：

```text
data/
├── code-kb/                  ◀── 【只读基线层 (LowerDir / Read-Only)】
│   ├── index.md                  由外部 okl-ingest / okl-authoring 独家维护
│   ├── repos/{repo}/...          本系统对其拥有 100% 读权限，0% 写权限
│   └── global/...                （重跑 Skill 刷新基线时，绝不与自研产物冲突）
│
├── runtime_memory/           ◀── 【在线瞬态工作区 (WorkingMemoryEngine)】
│   └── {session_id}/             会话级同构存储（info_xxx.md），随会话隔离
│       └── debug/information/    支持运行期高速检索与按 ID 水合；任务失败即焚
│
└── llm_wiki/                 ◀── 【离线/长期主权演进层 (GlobalKnowledgeEngine)】
    ├── .patch_queue.jsonl        自研四层图谱仓库，拥有完整写与晋升权限
    ├── debug/                    仅接收经过【执行验真门禁】的候选知识
    ├── release/                  人工审核通过的知识
    └── gold/                     生产验证通过的黄金知识（检索权重 1.0，覆盖基线偏差）
```

### 2.2 四条不可妥协的工程铁律
1. **写入主权绝对隔离（谁建的目录，谁负责写）**：`data/code-kb/` 对自研引擎完全只读（`save()` 为 No-Op），确保外部 `okl-ingest` 随时重跑刷新而不损坏 `lint` 契约；自研系统所有新增知识卡片一律走 `LocalMarkdownStorage` 写入 `data/llm_wiki/debug/`。
2. **跨库单向引用规范**：仅允许 `llm_wiki` 卡片在 `SourceURI` 或 `overrides_baseline` 元数据中单向引用 `code-kb` 路径；严禁在 `code-kb/` 文件中反向写入 `[[lbl_xxx]]` 或 `[[ont_xxx]]` 链接。
3. **检索层“源锚点叠加遮蔽（Overlay Shadowing）”**：当 `llm_wiki` 中 `gold`（`1.0`）或 `release`（`0.8`）级卡片声明了 `overrides_baseline` 或命中相同源码路径锚点时，联邦检索器在召回阶段**自动屏蔽或降权** `code-kb` 中对应的旧基线条目；若自研卡片仍处于 `debug`（`0.4`），则两者并存并显式标注可信度来源。
4. **六边形依赖方向红线（对齐 `QA-01` Q5 & Q12）**：
   - `infra/` 层严禁反向导入 `components/internal_knowledge/`；
   - 因此，运行时记忆工具提供者（`IsomorphicMemoryToolProvider`）必须内聚在 **`components/internal_knowledge/tools.py`** 中，通过 `@ToolProviderCatalog.register_provider` 向上注册（`components` 依赖 `infra`，方向 100% 合规）。

## 3. 横向扩展设计（Horizontal Extension）：零侵入插件挂载

基于系统现有的四大自发现注册表（`ToolProviderCatalog`、`AcquisitionPluginRegistry`、`OrganizationPluginRegistry`、`AgentPluginCatalog`），同构记忆引擎的所有新增能力均以**独立插件类 + 装饰器注册 + 构造签名自动注入（Auto-DI）**方式横向挂入，对现有代码零侵入。

### 3.1 横向扩展点一：在线记忆与检索工具插件（`IsomorphicMemoryToolProvider`）
* **落点文件**：`components/internal_knowledge/tools.py`
* **注册方式**：通过 `@ToolProviderCatalog.register_provider(provider_id="isomorphic_memory_tools", priority=15)` 注册。`AggregatedToolRegistry.build_from_catalog()` 启动时自动扫描加载，`LocalSandboxAgent` 与 `McpToolAgent` 无需修改一行代码即可自动获得记忆工具。
* **子智能体权限共享**：在 `infra/deepagent/spec.py` 的 `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单中追加以下 4 个工具，使 `_explorer_subagent` 调研完大模块后可直接落盘工作记忆并仅向主智能体返回一行引用：

| 工具名称 | 入参契约 | 核心动作（同构复用 `LocalMarkdownStorage`） | 返回给上下文的轻量凭证 |
| :--- | :--- | :--- | :--- |
| `memory__store_note` | `topic: str`<br>`summary: str`<br>`content: str` | 构造 `Information`（`SourceScheme.CHAT`）并调用会话级 `runtime_storage.save_informations()`（纯磁盘 I/O，**跳过 LLM 图谱提取**，耗时 `<5ms`） | `[MemoryRef: info_<hash>] 主题: xxx \| 摘要: xxx` |
| `memory__search` | `query: str`<br>`scope: Literal["working", "global", "all"]` | 同构调用 `LocalMarkdownStorage.retrieve`（`working` 查本会话工作记忆，`global` 查联邦长期知识库，`all` 联合检索），自动执行权重排序与遮蔽 | 排序后的线索 ID（`info_`/`ont_`/`kb_`）与单行摘要 |
| `memory__read_refs` | `artifact_ids: List[str]` | 自动路由至会话级 `runtime_storage` 或全局 `FederatedKnowledgeStorage.load_contents(ids)`，按 ID 批量水合加载 100% 原始文本 | 完整无损的 Markdown 卡片正文 |
| `memory__promote_to_wiki_candidate` | `info_ids: List[str]`<br>`problem_context: str` | 闭环沉淀入口：将本轮验证有长期价值的运行时记忆切片打包进 `PipelineEnvelope(raw_infos=...)`，后台异步触发全局引擎 `organization.organize()` + `storage.save()` 落盘到全局 `debug/` 候选区 | 后台候选沉淀任务提交回执 |

### 3.2 横向扩展点二：离线/异步轨迹采集处理器（`ExecutionTrajectoryAcquirer`）
* **落点文件**：`components/internal_knowledge/acquisition/handlers/execution_trajectory_handler.py`
* **注册方式**：通过 `@AcquisitionPluginRegistry.register("execution_trajectory", routes=[(SourceScheme.CHAT, "*")])` 注册（`handlers/__init__.py` 的 `pkgutil` 自动扫描发现）。
* **核心职责**：专门解析**经过真实执行验证的会话轨迹（`SourceScheme.CHAT`）**。过滤掉失败的试错轮次与中间寒暄，将“用户原始问题 + 最终验证通过的答案 + 关键成功工具调用链（SOP）+ 最终方案真正引用的 `MemoryRef` 原文”洗成高纯度 `Information` 切片列表（`topic="verified_execution"`），无缝送入 `KnowledgeOrganizer` 进行离线态图谱构建。

### 3.3 横向扩展点三：组织启发式评估规则（`verified_execution` 快筛）
* **落点文件**：`components/internal_knowledge/organization/heuristics/execution_rules.py`
* **扩展方式**：在 `DEFAULT_INFO_HEURISTIC_RULES` 字典中注册 `SourceScheme.CHAT: heuristic_verified_execution`。凡是由 `ExecutionVerificationGate` 验真放行的 `CHAT` 轨迹切片，直接给予正向快筛高分（`0.90`），跳过 3.1 阶段的 LLM 质量打分，把大模型算力 100% 留给 3.2 概念抽取与 3.3 因果/依赖关系建边。

### 3.4 横向扩展点四：联邦存储组合层（`FederatedKnowledgeStorage` + `SkillBaselineStorageAdapter`）
* **落点文件**：
  * `components/internal_knowledge/storage/skill_baseline_adapter.py`
  * `components/internal_knowledge/storage/federated_storage.py`
* **扩展方式**：遵循 `QA-03`（组合优于继承），在 `components/internal_knowledge/factory.py` 中通过 `storage=FederatedKnowledgeStorage(...)` 注入，完全实现 `KnowledgeStorageProtocol`：
  * **写入路由（`save`）**：100% 路由至 `LocalMarkdownStorage`（`data/llm_wiki/debug/`），对 `SkillBaselineStorageAdapter` 执行只读隔离（No-Op）。
  * **检索路由（`retrieve`）**：并发检索 `LocalMarkdownStorage` 与 `SkillBaselineStorageAdapter`，按成熟度权重（`gold=1.0 > release=0.8 > skill_high=0.65 > skill_low=0.45 > debug=0.40`）排序并执行 **Overlay 源锚点遮蔽**。
  * **水合路由（`load_contents`）**：按 ID 前缀分发（`info_/lbl_/rel_/ont_` 走主库，`kb_` 前缀走 Skill 基线库）。

---

## 4. 纵向深度集成设计（Vertical Integration）：系统端到端怎么用？

纵向集成打通了 **“装配容器（`app/container.py`） ➔ 主控状态机（`graphs/`） ➔ 原子执行器（`components/agents/`） ➔ 同构记忆引擎（`components/internal_knowledge/`）”** 的全生命周期闭环，实现**在线记忆检索实时响应（`<5ms`）**与**离线知识库构建异步无感沉淀（`0ms` 阻塞）**。

### 4.1 阶段一：应用启动装配（`app/container.py` 组合根接线）
在唯一组合根 `app/container.py` 中完成双轨存储实例化与共享依赖池注入（利用 `inspect.signature` 自动匹配构造函数参数，无需修改工厂签名）：

```python
# app/container.py 装配示意（伪代码规约）
# 1. 实例化长期知识库底座（主权演进库 + Skill 只读基线）
wiki_storage = LocalMarkdownStorage(vault_root="./data/llm_wiki")
skill_baseline = SkillBaselineStorageAdapter(kb_root="./data/code-kb")
federated_storage = FederatedKnowledgeStorage(
    wiki_storage=wiki_storage,
    baseline_storage=skill_baseline,
)

# 2. 装配全局同构记忆引擎（承担离线/异步知识库构建与联邦检索）
global_knowledge_engine = create_default_knowledge_engine(
    llm_client=llm_pool["knowledge"],
    storage=federated_storage,
    workspace_root=workspace_root,
)

# 3. 实例化会话级在线工作记忆工厂（同构复用 LocalMarkdownStorage，按 session_id 隔离）
def runtime_storage_factory(session_id: str) -> LocalMarkdownStorage:
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id) or "default"
    return LocalMarkdownStorage(vault_root=f"./data/runtime_memory/{safe_sid}")

# 4. 注入 shared_deps，ToolProviderCatalog 自动装配 IsomorphicMemoryToolProvider
shared_deps.update({
    "runtime_storage_factory": runtime_storage_factory,
    "global_knowledge_engine": global_knowledge_engine,
    "federated_storage": federated_storage,
})
```

### 4.2 阶段二：在线运行时记忆与检索用法（`PlanAndSolveAgent` & `LocalSandboxAgent` 协同实战）
以一个典型的复杂研发任务（例如：*“分析 `l2ss` 仓库的报文分发机制，修复超时重试缺陷并补全测试”*）为例，系统在运行期的标准作业流如下：

1. **前置联邦检索（`retrieval_graph`）**：
   * 系统自动调用 `global_knowledge_engine.fast_retrieve()`。
   * 联合召回 `code-kb/repos/l2ss/flows/报文分发/主干流程.md`（权重 `0.65`，静态基线）以及 `llm_wiki/gold/lbl_l2ss_timeout_bug_a1b2.md`（权重 `1.0`，历史验证过的修复经验）。
   * 拼装为 `RouteContext.rag_context` 注入规划器与执行器。
2. **并发调研与引用化落盘（`_explorer_subagent`）**：
   * `LocalSandboxAgent` 并发派发 2 个 `_explorer_subagent` 核实源码细节。
   * 子智能体读取完 800 行源码后，调用 `memory__store_note(topic="l2ss_dispatch_impl", summary="确认 dispatch_packet 在 L112 未重置超时计时器", content="<800行关键源码与调用链>")`。
   * 数据以标准 `Information` 卡片落盘至 `data/runtime_memory/{session_id}/debug/information/info_8f9e2d1a.md`，子智能体向主智能体仅返回一行引用：`[MemoryRef: info_8f9e2d1a] 主题: l2ss_dispatch_impl | 摘要: ...`。主智能体上下文体积压缩 **90%+**。
3. **运行期记忆检索与按引用无损水合（`general-purpose` / `LocalSandboxAgent`）**：
   * 在后续多轮排查中，若子智能体需要回顾先前探索过的细节，可直接调用 `memory__search(query="超时计时器", scope="working")` 毫秒级定位 `info_8f9e2d1a`；
   * 准备修改代码时，执行者调用 `memory__read_refs(["info_8f9e2d1a"])` 获取 **100% 无损源码原文**（无二手摘要失真），调用 `edit_file` 修改代码，并调用 `execute("pytest tests/test_dispatch.py")` 运行真实单测验证通过（`exit_code == 0`）。

### 4.3 阶段三：跨态转换门禁与离线知识库异步构建（`graphs/memory_graph.py` 横切节点）
任务执行完毕离开 `execution` 节点后，主图流经横切治理节点 `memory_commit_node`（严格遵守 `QA-01` Q3 信息隐藏原则，外部状态机不泄漏 `PipelineEnvelope`，仅读取标准 `AgentResponse`）：

#### 1. 四重硬性验真门禁（`ExecutionVerificationGate.verify(state)`）

| 维度 | 校验条件 | 拦截的反例（直接丢弃不入库） |
| :--- | :--- | :--- |
| **终态完整性** | `agent_response.status == "completed"` 且未触发 `recovery_node` 降级 | 超时中断、Token 耗尽降级、达到最大递归步数强退 |
| **工具执行健康度** | 遍历 `agent_response.steps`，核心行动工具（`execute` / `write_file` / `edit_file` / MCP 写入）均成功返回（`exit_code == 0` 或落盘成功，无 `Traceback`） | 脚本运行报错退出、路径越权被拒、测试校验失败 |
| **引用证据锚定** | 本轮会话的 `runtime_memory/{session_id}/` 中存在被最终回复引用的 `info_xxx` 切片，或产生了结构完整的实证答案（`len(final_answer) >= 150`） | 纯寒暄对话、未查任何证据的空洞回复 |
| **非重复防抖** | 计算 `(normalized_problem, referenced_info_ids)` 指纹，24 小时内已沉淀过的相同问题直接跳过 | 用户连续重试同一问题导致的重复图谱提取 |

#### 2. 分流处置与离线态异步构建
* **❌ 验真未通过**：直接标记该会话的 `runtime_memory/{session_id}/` 为待清理状态（立即删除或随 TTL 回收），**100% 阻断错误经验或半成品进入全局知识库**。
* **✅ 验真通过**：使用 `asyncio.create_task(_background_promote_to_wiki(...))` 在后台异步启动离线知识库构建流水线，**主图立即结束并向用户返回最终答复（0ms 阻塞）**：
  1. 构造 `SourceURI(scheme=SourceScheme.CHAT, location=f"verified/{session_id}", anchor=trace_id)`；
  2. 触发 `global_knowledge_engine.acquire()`（由 `ExecutionTrajectoryAcquirer` 提取最终答案 + 成功 SOP 步骤 + 被最终方案引用的 `info_xxx` 原文，过滤失败试错轮次）；
  3. 触发 `global_knowledge_engine.organize()`（自动抽取 `Labeling` 概念、`RelatingConcepts` 因果边与 `Ontology` 本体）；
  4. 触发 `global_knowledge_engine.save()` 落盘至 `data/llm_wiki/debug/`（Frontmatter 自动注入 `verified_by_execution: true` 与 `overrides_baseline` 关联路径）。

### 4.4 阶段四：长期闭环演化（自动晋升与基线遮蔽）
1. **自动晋升闭环**：当某个沉淀在 `data/llm_wiki/debug/` 的候选卡片，在后续的用户提问中再次被 `FederatedKnowledgeStorage` 召回，且该次任务同样通过了 `ExecutionVerificationGate` 验真（`outcome == SUCCESS`）时，系统自动调用 `wiki_storage.promote_artifact(aid, layer, DEBUG, GOLD)` 将其晋升至 `gold/` 区。
2. **双库 Overlay 治理铁律**：
   * `data/code-kb/` 永远保持 **100% 只读**，外部 `okl-ingest` Skill 随时重跑全量刷新也不会破坏自研沉淀；
   * `data/llm_wiki/gold/` 中的高权重卡片（`1.0`）在检索时通过 `overrides_baseline` 自动遮蔽 `code-kb/` 中的过时基线条目，实现**“静态广度铺路 + 在线工作记忆 + 离线实证纠偏”**的同构自进化闭环。

---

## 5. 分步开发实施清单（预计总工作量：2 人天）

| 阶段 | 扩展方向 | 涉及模块与目标文件 | 核心验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | 横向：在线记忆与检索工具 | 新增 `components/internal_knowledge/tools.py`<br>微调 `infra/deepagent/spec.py` | 主/子智能体可调用 `memory__store_note`、`memory__search`、`memory__read_refs` 与 `memory__promote_to_wiki_candidate`；零 `infra -> components` 反向依赖 |
| **Phase 2** | 横向：联邦存储与基线适配器 | 新增 `components/internal_knowledge/storage/skill_baseline_adapter.py`<br>新增 `components/internal_knowledge/storage/federated_storage.py`<br>接线 `components/internal_knowledge/factory.py` | 联合检索 `llm_wiki` 与 `code-kb` 并按动态权重排序；命中 `gold/release` 纠偏卡片时自动遮蔽旧基线；`code-kb/` 保持 100% 只读零修改 |
| **Phase 3** | 横向：离线轨迹采集与评估 | 新增 `acquisition/handlers/execution_trajectory_handler.py`<br>新增 `organization/heuristics/execution_rules.py` | `@AcquisitionPluginRegistry.register` 自动扫描发现，零改工厂代码；验真轨迹 0.90 高分直通跳过冗余打分 |
| **Phase 4** | 纵向：验真门禁与异步建库 | 新增 `components/internal_knowledge/verification_gate.py`<br>接入 `graphs/memory_graph.py` & `app/container.py` | 失败/降级任务 0 条写入全局库；成功任务在后台异步生成带 `verified_by_execution: true` 的 `llm_wiki/debug/` 候选图谱，主链路 0ms 额外延迟 |
| **Phase 5** | 纵向：生命周期治理 | 增强 `components/internal_knowledge/storage/local_markdown_storage.py` | 超过 24 小时的会话级 `runtime_memory/` 自动清理；候选卡片复现命中并验真成功时自动触发 `DEBUG -> GOLD` 晋升 |

---

## 6. 可行性评估报告（基于代码逐项验证）

> **评估时间**：基于 `Knowledge-Integration-main/Langgraph/` 全量代码审查
> **评估方法**：对 Spec 中引用的 18 项基础设施 + 8 项集成锚点逐一代码验证

### 6.1 总体结论：高度可行，约 80% 基础设施已就绪

Spec 的核心论点——"现有 `internal_knowledge` 组件是天生完美的同构记忆底座"——经验证成立。14/18 项基础设施已存在且完全匹配，8/8 项集成锚点已就绪。剩余工作确属横向扩展，遵循已有插件模式。但存在 **3 处架构偏差** 需修正，且工时估算需从 2 人天修正为约 5.5 人天。

### 6.2 已存在且完全匹配的基础设施（14/18 项）

| Spec 假设 | 代码位置 | 备注 |
|:---|:---|:---|
| 四层抽象 `Information→Labeling→Relating→Ontology` | `schemas/{information,labeling,relating_concepts,ontology}.py` | Pydantic `ImmutableSchema` 子类 |
| 三层生命周期 `debug→release→gold` + 权重 `1.0/0.8/0.4` | `schemas/wiki_governance.py:4` (`WikiMaturityStage`) + `base_storage.py:28` | `DEFAULT_STAGE_WEIGHTS` |
| `PipelineEnvelope` 黑板模式 | `schemas/pipeline_envelope.py:21` | `protocols.py:7` 显式标注"黑板模式" |
| `save_informations()` 单层独立落盘 | `local_markdown_storage.py:161` | `asyncio.to_thread` 毫秒级磁盘 I/O |
| `create_default_knowledge_engine(vault_root=...)` 工厂 | `factory.py:29` | 签名完全匹配，含 `storage` 可选注入 |
| `LocalMarkdownStorage` + `mtime_ns` 内存索引 | `local_markdown_storage.py:33-73` | `_DocIndexEntry.mtime_ns` + 增量失效 |
| `retrieve()` / `load_contents()` | `base_storage.py:130, 177` | 继承自 `BaseKnowledgeStorage` |
| 四大自发现注册表 | `infra/tools/registry.py:40`, `acquisition/registry.py:28`, `organization/registry.py:32`, `agents/registry.py:23` | 全部含 `discover()` + `pkgutil` |
| `KnowledgeStorageProtocol` | `protocols.py:98` | `@runtime_checkable` |
| `SourceScheme.CHAT` | `schemas/source_uri.py:14` | 7 种枚举值之一 |
| `AggregatedToolRegistry.build_from_catalog()` | `infra/tools/registry.py:114` | `inspect.signature` 自动注入 |
| `KnowledgeOrganizer.organize()` 四阶图谱 | `organization/organizer.py:114` | 含超时与幂等 merge |
| `DEFAULT_INFO_HEURISTIC_RULES` (含 `CHAT` 键) | `organization/heuristics/__init__.py:9` | 已映射 `SourceScheme.CHAT` |
| `promote_artifact()` 生命周期晋升 | `local_markdown_storage.py:310` | `shutil.move` + 缓存失效 |

### 6.3 已存在的集成锚点（8/8 项）

| Spec 假设 | 代码位置 | 备注 |
|:---|:---|:---|
| `LocalSandboxAgent` + `_explorer_subagent` | `components/agents/tool_agents.py:90, 115` | `_EXPLORER_SUBAGENT` dict 注入 `DeepWorkerSpec` |
| `PlanAndSolveAgent` / `McpToolAgent` | `plan_solve_agent.py:39`, `tool_agents.py:172` | 均经 `@AgentPluginCatalog.register_plugin` |
| `AgentResponse` (含 `status`/`steps`/`final_answer`) | `schemas/execution.py:22` | `AgentStatus` 枚举: `COMPLETED/NEEDS_INPUT/MAX_STEPS_REACHED/FAILED` |
| `RouteContext.rag_context` | `schemas/context.py:26` | `Optional[str]`，由 `KnowledgeRagMiddleware` 填充 |
| `fast_retrieve()` 快路径检索 | `internal_knowledge_engine.py:38` | 协议在 `protocols.py:123` |
| `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单 | `infra/deepagent/spec.py:20` | 当前 5 个工具，需追加记忆工具名 |
| `app/container.py` 组合根 | `app/container.py:89` | `build_from_catalog` + `inspect.signature` DI |
| `MemoryCommitMiddleware` 出口切面 | `graphs/middlewares/memory_commit.py:13` | 洋葱中间件，幂等守卫 |

### 6.4 Spec 与实际代码的 3 处架构偏差

**偏差 1：`graphs/memory_graph.py` 不存在——实际是洋葱中间件架构**
- Spec 第 4.3 节描述"主图流经横切治理节点 `memory_commit_node`"，暗示 `StateGraph.add_node()` 节点。
- **实际**：系统使用洋葱中间件 `MemoryCommitMiddleware`（`graphs/middlewares/memory_commit.py:13`）。执行期洋葱顺序：`MemoryCommit(出口) → RouteApproval(审批) → KnowledgeRag(前置检索) → Execution(核心)`。
- **修正**：Phase 4 的验真门禁应**内嵌于 `MemoryCommitMiddleware` 内**或作为其内部前置子步骤，而非新建 `graphs/memory_graph.py`。

**偏差 2：`retrieval_graph` 不存在——检索是 `KnowledgeRagMiddleware`**
- Spec 第 4.2 节描述"系统自动调用 `global_knowledge_engine.fast_retrieve()`"作为前置检索图节点。
- **实际**：由 `KnowledgeRagMiddleware`（`graphs/middlewares/knowledge_rag.py:17`）在执行前切面完成，结果写入 `state["rag_context"]`。
- **修正**：联邦检索的接入点已就绪——只需在 `container.py:244` 把 `create_default_knowledge_engine` 的 `storage` 参数替换为 `FederatedKnowledgeStorage` 即可，`KnowledgeRagMiddleware` 无需修改。

**偏差 3：`fast_save_note()` 不存在**
- Spec 第 1.1 节多次引用"快路径 `fast_save_note`"。
- **实际**：此方法从未实现。等价物是 `LocalMarkdownStorage.save_informations()`（`local_markdown_storage.py:161`），通过 `asyncio.to_thread` 实现毫秒级磁盘 I/O，符合 Spec 描述的 `<5ms` 跳过 LLM 特性。
- **修正**：`memory__store_note` 工具应直接调用 `runtime_storage.save_informations([Information(...)])`，无需新建方法。

### 6.5 需新建的文件（7 个，均确认当前不存在）

| 文件 | 复杂度 | 依赖的已有基础设施 |
|:---|:---:|:---|
| `components/internal_knowledge/tools.py` | 中 | `ToolProviderCatalog.register_provider` + `save_informations` |
| `storage/skill_baseline_adapter.py` | 中 | `KnowledgeStorageProtocol` + `BaseKnowledgeStorage` |
| `storage/federated_storage.py` | **高** | 组合两个 storage + Overlay Shadowing 逻辑 |
| `acquisition/handlers/execution_trajectory_handler.py` | 低 | `AcquisitionPluginRegistry.register` + `pkgutil` 自扫描 |
| `organization/heuristics/execution_rules.py` | 低 | `DEFAULT_INFO_HEURISTIC_RULES` 追加键值 |
| `verification_gate.py` | 中 | `AgentResponse` 字段校验 + 防抖指纹 |
| (集成接线) `container.py` + `MemoryCommitMiddleware` 增强 | 中 | 已有组合根 + 中间件洋葱模型 |

### 6.6 工时估算修正

| 工作项 | Spec 估算 | 修正估算 | 理由 |
|:---|:---:|:---:|:---|
| P1: 工具插件 + 白名单 | — | 0.5 人天 | 4 个工具，遵循已有 `ToolProvider` 模式 |
| P2: 联邦存储 + 基线适配器 + Overlay | — | **1.5 人天** | Overlay Shadowing 是全新逻辑，需处理两种目录结构的路径映射 |
| P3: 轨迹 handler + 启发式规则 | — | 0.5 人天 | 完全遵循已有 3 个 handler 的模式 |
| P4: 验真门禁 + 异步管线 + 中间件集成 | — | **1.5 人天** | 需适配中间件架构（非 graph node）+ 异步任务生命周期 |
| P5: TTL 清理 + 自动晋升 | — | 0.5 人天 | `promote_artifact` 已存在 |
| 联调测试 | — | 1.0 人天 | 双轨联调 + Overlay 验证 |
| **合计** | **2 人天** | **5.5 人天** | |

### 6.7 各 Phase 可行性评级

| Phase | 可行性 | 核心风险 |
|:---|:---:|:---|
| P1 在线记忆工具 | **高** | 工具需兼容 DeepAgents `BaseTool` 协议；4 个工具名需追加到 `SUBAGENT_INHERITED_READONLY_TOOLS` |
| P2 联邦存储 + Overlay | **中高** | Overlay Shadowing 需处理 `code-kb` Obsidian 树状结构与 `llm_wiki` 扁平结构间的路径锚点匹配 |
| P3 轨迹采集 + 启发式 | **高** | 完全遵循已有 handler 模式，`pkgutil` 自扫描已验证 |
| P4 验真门禁 + 异步建库 | **中** | 异步后台任务的生命周期管理（进程退出、超时兜底）；适配中间件架构 |
| P5 生命周期治理 | **高** | `promote_artifact` 已存在；TTL 清理是简单文件系统操作 |

### 6.8 四项落地建议的现有架构消解分析

> **目的**：逐一验证评估报告末尾提出的 4 项建议，确认哪些已被现有架构直接消解（无需额外工作）、哪些部分消解（已有模式可复用）、哪些仍需新建。

#### 建议 1：修正 Spec 中的 3 处架构偏差 → **已被现有架构完全消解（0 额外工作）**

| 偏差 | 现有架构的消解方式 | 代码证据 |
|:---|:---|:---|
| `graphs/memory_graph.py` 不存在 | 洋葱中间件 `MemoryCommitMiddleware` 已提供出口切面 + 幂等守卫（`has_unresolved_error` / `is_aborted_without_response` / `not final_response` 三重门控），验真门禁可直接内嵌为 `commit_turn` 的前置子步骤 | `graphs/middlewares/memory_commit.py:13-44` |
| `retrieval_graph` 不存在 | `KnowledgeRagMiddleware` 已在执行前切面完成联邦检索，结果写入 `state["rag_context"]`，只需在 `container.py:244` 注入 `FederatedKnowledgeStorage` 即可 | `graphs/middlewares/knowledge_rag.py:17-100` |
| `fast_save_note()` 不存在 | `LocalMarkdownStorage.save_informations()`（`asyncio.to_thread` 磁盘 I/O）已是等价物，`memory__store_note` 工具直接调用即可 | `local_markdown_storage.py:161-163` |

**结论**：3 处偏差均为 Spec 文档描述与实际实现的术语错位，**现有中间件架构已完全覆盖所需能力**，只需在 Spec 中修正术语（`memory_commit_node` → `MemoryCommitMiddleware`、`retrieval_graph` → `KnowledgeRagMiddleware`、`fast_save_note` → `save_informations`），**零代码工作量**。

#### 建议 2：Overlay Shadowing 技术验证 → **未被消解，但已有 2 个可复用模式（High 风险降至 Medium）**

| 子问题 | 现有架构提供的基础 | 仍缺什么 |
|:---|:---|:---|
| 路径锚点匹配 | `Information.source: Optional[SourceURI]` 含 `location` + `anchor` 字段，`SourceURI` 支持 `file://` / `repo:` 等协议，序列化为紧凑 URI 字符串存入 Frontmatter | `code-kb` 的 Obsidian 文档树路径与 `llm_wiki` 卡片的 `source.location` 之间的**映射函数**（需自定义规则） |
| 权重排序 | `BaseKnowledgeStorage.DEFAULT_STAGE_WEIGHTS`（`gold=1.0 > release=0.8 > debug=0.4`）+ `_sync_search_vault` 已实现跨 stage 加权排序 | 将单库跨 stage 排序**泛化为双库跨 stage 排序**（`gold_wiki=1.0 > release_wiki=0.8 > skill_high=0.65 > skill_low=0.45 > debug_wiki=0.4`） |
| 遮蔽逻辑 | `AggregatedToolRegistry` 已实现按 priority 的工具遮蔽（`registry.py:162`: `"shadowed by higher-priority provider"`） | 将工具级遮蔽**推广至知识卡片级**——需要在 `_sync_search_vault` 的结果合并阶段按 `source.location` 路径锚点去重 |
| `overrides_baseline` 元数据 | `BaseMarkdownArtifactWriter` 的 `.patch_queue.jsonl` 机制已在 Frontmatter 层面支持高水位只读区的补丁队列 | `Information` schema 需**新增可选 `overrides_baseline: Optional[str]` 字段**（Frontmatter 序列化），并在 `InformationArtifactWriter._render_new_markdown` 中注入 |

**结论**：Overlay Shadowing 是 4 项建议中**唯一未被现有架构消解的**。但现有代码提供了 2 个可复用模式（权重排序 + 遮蔽语义），且 `SourceURI` 已具备路径锚点表达能力。剩余工作集中在 `FederatedKnowledgeStorage.retrieve()` 的合并排序逻辑 + `Information` schema 新增 1 个字段，**风险从 High 降至 Medium**。

#### 建议 3：异步后台任务生命周期管理 → **核心模式已被现有架构部分消解（Medium → Low）**

| 子问题 | 现有架构的消解方式 | 代码证据 | 仍缺什么 |
|:---|:---|:---|:---|
| 超时控制 | `asyncio.wait_for` 已在知识引擎全链路使用：`KnowledgeOrganizer._run_with_stage_timeout()`（`organizer.py:94`）、`InternalKnowledgeEngine.execute()`（`engine.py:106`）、各 Organization 插件均独立配置超时 | 后台任务只需**复用 `organize_timeout_seconds` 参数**即可 | 无 |
| 异常兜底 | `InternalKnowledgeEngine` 已实现 **P1-2 部分持久化保护**：`organize()` 超时或异常后仍执行 `storage.save(current_env)` 落盘已采集产物（`engine.py:112-120`）；`KnowledgeOrganizer` 的 3.3/3.4 阶段异常降级保留已提取概念（`organizer.py:314-325`） | 后台知识沉淀任务可直接复用此模式——即使图谱构建中途异常，已提取的 `raw_infos` 和 `labels` 仍会落盘 | 无 |
| 任务取消与清理 | `app/application.py` 的 `astream_turn` 已展示标准范式：`asyncio.create_task` + `finally` 块中 `task.cancel()` + `asyncio.gather(..., return_exceptions=True)`（`application.py:182-183, 294-296`） | 后台任务可参考此范式，但**方向不同**——后台任务需要"fire-and-forget"而非"请求结束后 cancel" | 需要一个**轻量任务注册表**（`Set[asyncio.Task]`）+ `atexit` 或应用关闭钩子确保 pending 任务完成 |
| 中间件异常边界 | `compose_middlewares` 已为每个中间件包裹独立异常边界，异常自动转为 `FailureContext` 交由 `recovery_node`（`base.py:54-83`） | 验真门禁逻辑若内嵌于 `MemoryCommitMiddleware`，天然获得异常边界保护 | 无 |

**结论**：超时控制 + 异常兜底 + 部分持久化 **3 个核心模式已被现有架构完全消解**。唯一缺失的是"fire-and-forget 后台任务的生命周期注册表"，这是一个约 20 行的轻量工具类（`Set[asyncio.Task]` + `__del__` / `atexit` 回收），**工时从 Medium 降至 Low（约 0.2 人天）**。

#### 建议 4：Session ID 生命周期 → **已被现有架构完全消解（0 额外工作）**

| 子问题 | 现有架构的消解方式 | 代码证据 |
|:---|:---|:---|
| `session_id` 如何注入 | 调用方（`AgentApplication.invoke_turn` / `ainvoke_turn` / `astream_turn`）将 `session_id` 作为必填参数传入，`_prepare_turn()` 将其写入 `initial_state["session_id"]`（`application.py:89, 99`） | `session_id` 是 `MasterAgentState` 的一等公民字段（`state.py:20`） |
| 跨轮次持久化 | LangGraph `MemorySaver` checkpointer 以 `thread_id = session_id` 持久化图状态（`application.py:54, 97`），同一 `session_id` 的多次 `invoke_turn` 自动恢复历史状态 | `config = {"configurable": {"thread_id": session_id}}`（`application.py:97`） |
| 中间件可读 | `KnowledgeRagMiddleware._build_read_envelope()` 已从 `state.get("session_id")` 读取（`knowledge_rag.py:41`），证明 `session_id` 在中间件层可可靠访问 | `session_id = state.get("session_id") or "default_agent"` |
| `runtime_memory/{session_id}/` 可用 | `_prepare_turn` 确保 `session_id` 在图执行前已注入 state，`runtime_storage_factory(session_id)` 可从任何中间件或工具中通过 `shared_deps` 获取 | Spec 第 4.1 节的 `runtime_storage_factory` 可直接使用 `state["session_id"]` |

**结论**：`session_id` 生命周期**完全由现有架构保障**——从调用方注入 → LangGraph checkpointer 持久化 → 中间件/工具可读，全链路无缺口。**零额外工作量**。

### 6.9 消解汇总

| 建议 | 消解状态 | 残余工作量 | 说明 |
|:---|:---:|:---:|:---|
| 1. 修正 3 处架构偏差 | **完全消解** | 0 | 现有中间件架构已覆盖，仅需修正 Spec 术语 |
| 2. Overlay Shadowing POC | **未消解**（有 2 个可复用模式） | ~1.0 人天 | 唯一真正新增逻辑：双库合并排序 + 路径锚点去重 + `Information` 新增 1 字段 |
| 3. 异步任务生命周期 | **大部分消解**（3/4 子问题已解决） | ~0.2 人天 | 超时 + 异常兜底 + 部分持久化已有；仅缺轻量任务注册表 |
| 4. Session ID 生命周期 | **完全消解** | 0 | `_prepare_turn` + `MemorySaver` + 中间件读取全链路已验证 |
| **合计残余** | **2/4 完全消解，1/4 大部分消解，1/4 未消解** | **~1.2 人天** | 原 4 项建议总估算约 3.0 人天，消解后降至 1.2 人天 |

