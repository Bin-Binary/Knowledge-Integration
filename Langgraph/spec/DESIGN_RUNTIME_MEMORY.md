# 架构设计规范（Spec）：运行时工作记忆体、执行验真门禁与 Skill 基线融合架构

- **文档版本**: `v2.0.0`
- **建议落点**: `components/internal_knowledge/DESIGN_RUNTIME_MEMORY.md`
- **定位与核心主题**: 阐述如何利用自研六边形与插件化体系（`ToolProviderCatalog` / `AcquisitionPluginRegistry` / `OrganizationPluginRegistry` / `AgentPluginCatalog` / LangGraph 横切治理节点），通过**横向插件扩展**与**纵向全链路深度集成**，将 `internal_knowledge` 打造为“运行时引用记忆体 + 执行验真候选沉淀引擎”，并与外部 `okl-ingest` Skill 基线库实现零冲突协同。

---

## 1. 架构全景：为什么现有底座天然支撑“横向扩展 + 纵向集成”？

本系统严格遵循**六边形架构（Ports & Adapters）**与**依赖倒置（DIP）**。本次演进**无需修改任何核心框架与编排主干代码**，完全通过**横向挂载插件（Horizontal Plugins）**与**纵向接入生命周期管道（Vertical Pipeline Hooks）**实现能力闭环：

```text
================================================================================
                          【纵向深度集成主干链路】
================================================================================

  [1. 入口前置检索]  graphs/retrieval_graph.py (或 ContextGuard)
         │  调用 FederatedKnowledgeStorage.retrieve()
         │  联合召回：Global Wiki (1.0/0.8) + Skill code-kb Baseline (0.65/0.45)
         ▼
  [2. 规划与并发执行] PlanAndSolveAgent ➔ LocalSandboxAgent / Subagents
         │  运行期调用横向工具插件：
         │  ├─ memory__store_note  ──▶ 毫秒级直写会话级 runtime_memory/{session_id}/
         │  └─ memory__read_refs   ──▶ 100% 无损水合读取原文（消除摘要失真）
         ▼
  [3. 真实执行验真门禁] graphs/memory_graph.py (memory_commit 节点)
         │  校验 ExecutionVerificationGate（终态完成 + 工具退出码==0 + 证据锚定）
         ├─ ❌ 未通过验真 ──▶ 会话级 runtime_memory 隔离丢弃（零污染）
         └─ ✅ 通过验真   ──▶ 异步触发后台候选沉淀管道（0ms 阻塞主链路）
                                    │
                                    ▼
  [4. 后台异步知识提炼] ExecutionTrajectoryAcquirer ➔ KnowledgeOrganizer ➔ LocalMarkdownStorage
                                    │  提取成功 SOP + 最终答案 + 有效引用原文
                                    │  提炼 L2/L3/L4 图谱 ➔ 落盘至 data/llm_wiki/debug/
                                    ▼
  [5. 闭环审核与晋升]   promote_artifact(DEBUG ➔ RELEASE ➔ GOLD)
                        晋升后在联邦检索中自动遮蔽（Overlay Shadowing）外部 Skill 的旧偏差

================================================================================
  【横向扩展插槽】
   • 工具层：@ToolProviderCatalog.register_provider("runtime_memory_tools")
   • 采集层：@AcquisitionPluginRegistry.register("execution_trajectory", routes=[(CHAT, "*")])
   • 存储层：FederatedKnowledgeStorage(wiki_storage, skill_baseline_storage) 组合适配
   • 组织层：@OrganizationPluginRegistry.register(OrgStage.EVALUATE, "verified_exec_rule")
================================================================================
```

---

## 2. 双库落盘治理规范（OverlayFS 物理隔离与遮蔽机制）

由于外部 `code-kb/`（按 `repos/{repo}/submodules/`、`flows/`、`global/` 组织的强状态文档树）与自研 `llm_wiki/`（按 `{debug|release|gold}/{information|labeling|relating|ontology}/{id}.md` 组织的扁平不可变图谱）在物理结构与更新协议上互斥，系统强制执行**三区物理隔离 + 跨库单向引用 + 检索层叠加遮蔽**：

### 2.1 物理分区矩阵

```text
data/
├── code-kb/                  ◀── 【只读基线层 (LowerDir / Read-Only)】
│   ├── index.md                  由外部 okl-ingest / okl-authoring 独家维护
│   ├── repos/{repo}/...          本系统对其拥有 100% 读权限，0% 写权限
│   └── global/...                （重跑 Skill 刷新基线时，绝不与自研产物冲突）
│
├── runtime_memory/           ◀── 【瞬态工作区 (Ephemeral Scratchpad)】
│   └── {session_id}/             会话级引用化存储（info_xxx.md），随会话隔离
│       └── debug/information/    仅存未验证的中间切片，任务失败即焚，成功则提纯晋升
│
└── llm_wiki/                 ◀── 【主权演进层 (UpperDir / Read-Write)】
    ├── .patch_queue.jsonl        自研四层图谱仓库，拥有完整写与晋升权限
    ├── debug/                    仅接收经过【执行验真门禁】的候选知识
    ├── release/                  人工审核通过的知识
    └── gold/                     生产验证通过的黄金知识（检索权重 1.0，覆盖基线偏差）
```

### 2.2 四条核心治理铁律
1. **写入主权绝对隔离（谁建的目录，谁负责写）**：`data/code-kb/` 对自研引擎完全只读（`save()` 为 No-Op），确保外部 `okl-ingest` 随时重跑刷新而不损坏 `lint` 契约；自研系统所有新增知识卡片一律走 `LocalMarkdownStorage` 写入 `data/llm_wiki/debug/`。
2. **跨库单向引用规范**：仅允许 `llm_wiki` 卡片在 `SourceURI` 或 `overrides_baseline` 元数据中单向引用 `code-kb` 路径；严禁在 `code-kb/` 文件中反向写入 `[[lbl_xxx]]` 或 `[[ont_xxx]]` 链接。
3. **检索层“源锚点叠加遮蔽（Overlay Shadowing）”**：当 `llm_wiki` 中 `gold`（`1.0`）或 `release`（`0.8`）级卡片声明了 `overrides_baseline` 或命中相同源码路径锚点时，联邦检索器在召回阶段**自动屏蔽或降权** `code-kb` 中对应的旧基线条目；若自研卡片仍处于 `debug`（`0.4`），则两者并存并显式标注可信度来源。
4. **依赖方向红线**：`infra/` 层严禁反向导入 `components/internal_knowledge/`，所有工具提供者与门禁逻辑均内聚在 `components/internal_knowledge/` 内部。

---

## 3. 横向扩展设计（Horizontal Extension）：零侵入插件挂载

基于系统现有的四大自发现注册表（`ToolProviderCatalog`、`AcquisitionPluginRegistry`、`OrganizationPluginRegistry`、`AgentPluginCatalog`），本次演进所有新增能力均以**独立插件类 + 装饰器注册 + 构造签名自动注入（Auto-DI）**方式横向挂入，对现有代码零侵入。

### 3.1 横向扩展点一：工具插件层（`RuntimeMemoryToolProvider`）
* **落点文件**：`components/internal_knowledge/tools.py`
* **注册方式**：通过 `@ToolProviderCatalog.register_provider(provider_id="runtime_memory_tools", priority=15)` 注册。`AggregatedToolRegistry.build_from_catalog()` 启动时自动扫描加载，`LocalSandboxAgent` 与 `McpToolAgent` 无需修改一行代码即可自动获得记忆工具。
* **子智能体权限共享**：在 `infra/deepagent/spec.py` 的 `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单中追加以下 3 个工具，使 `_explorer_subagent` 调研完大模块后可直接落盘工作记忆并仅向主智能体返回一行引用：

| 工具名称 | 入参契约 | 核心动作 | 返回给上下文的轻量凭证 |
| :--- | :--- | :--- | :--- |
| `memory__store_note` | `topic`, `summary`, `content` | 构造 `Information` 并调用会话级 `runtime_storage.save_informations()`（纯磁盘 I/O，**跳过 LLM 图谱提取**，耗时 `<5ms`） | `[MemoryRef: info_<hash>] 主题: xxx \| 摘要: xxx` |
| `memory__read_refs` | `artifact_ids: List[str]` | 调用 `FederatedKnowledgeStorage.load_contents(ids)`，支持同时读取 `info_xxx`（工作记忆）、`lbl_/ont_`（主库）与 `kb_xxx`（Skill 基线） | 100% 无损原始 Markdown 卡片正文 |
| `memory__search_knowledge` | `query: str`, `top_k: int` | 调用 `FederatedKnowledgeStorage.retrieve()` 联合检索主库与 Skill 基线，自动执行权重排序与遮蔽 | 排序后的线索 ID 与单行高密摘要 |

### 3.2 横向扩展点二：采集处理器层（`ExecutionTrajectoryAcquirer`）
* **落点文件**：`components/internal_knowledge/acquisition/handlers/execution_trajectory_handler.py`
* **注册方式**：通过 `@AcquisitionPluginRegistry.register("execution_trajectory", routes=[(SourceScheme.CHAT, "*")])` 注册（`handlers/__init__.py` 的 `pkgutil` 自动扫描发现）。
* **核心职责**：专门解析**经过真实执行验证的会话轨迹（`SourceScheme.CHAT`）**。过滤掉失败的试错轮次与中间寒暄，将“用户原始问题 + 最终验证通过的答案 + 关键成功工具调用链（SOP）+ 最终方案真正引用的 `MemoryRef` 原文”洗成高纯度 `Information` 切片列表（`topic="verified_execution"`）。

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
## 4. 纵向深度集成设计（Vertical Integration）：系统端到端怎么用？

纵向集成打通了 **“装配容器（`app/container.py`） ➔ 主控状态机（`graphs/`） ➔ 原子执行器（`components/agents/`） ➔ 知识引擎（`components/internal_knowledge/`）”** 的全生命周期闭环，对用户请求主链路保持 **0ms 额外阻塞**。

### 4.1 阶段一：应用启动装配（`app/container.py` 组合根接线）
在唯一组合根 `app/container.py` 中完成三区存储实例化与共享依赖池注入（利用 `inspect.signature` 自动匹配构造函数参数，无需修改工厂签名）：

```python
# app/container.py 装配示意（伪代码规约）
# 1. 实例化三区存储底座
wiki_storage = LocalMarkdownStorage(vault_root="./data/llm_wiki")
skill_baseline = SkillBaselineStorageAdapter(kb_root="./data/code-kb")
federated_storage = FederatedKnowledgeStorage(
    wiki_storage=wiki_storage,
    baseline_storage=skill_baseline,
)

# 2. 装配全局知识引擎（注入联邦存储）
global_knowledge_engine = create_default_knowledge_engine(
    llm_client=llm_pool["knowledge"],
    storage=federated_storage,
    workspace_root=workspace_root,
)

# 3. 实例化会话级运行时记忆工厂（按 session_id 隔离目录，支持 TTL 自动清理）
def runtime_storage_factory(session_id: str) -> LocalMarkdownStorage:
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id) or "default"
    return LocalMarkdownStorage(vault_root=f"./data/runtime_memory/{safe_sid}")

# 4. 注入 shared_deps，ToolProviderCatalog 自动装配 RuntimeMemoryToolProvider
shared_deps.update({
    "runtime_storage_factory": runtime_storage_factory,
    "global_knowledge_engine": global_knowledge_engine,
    "federated_storage": federated_storage,
})
```

### 4.2 阶段二：任务执行期（`PlanAndSolveAgent` & `LocalSandboxAgent` 协同实战）
以一个典型的复杂研发任务（例如：*“分析 `l2ss` 仓库的报文分发机制，修复超时重试缺陷并补全测试”*）为例，系统在运行期的标准作业流如下：

1. **前置联邦检索（`retrieval_graph`）**：
   * 系统自动调用 `global_knowledge_engine.fast_retrieve()`。
   * 联合召回 `code-kb/repos/l2ss/flows/报文分发/主干流程.md`（权重 `0.65`，静态基线）以及 `llm_wiki/gold/lbl_l2ss_timeout_bug_a1b2.md`（权重 `1.0`，历史验证过的修复经验）。
   * 拼装为 `RouteContext.rag_context` 注入规划器与执行器。
2. **并发调研与引用化降噪（`_explorer_subagent`）**：
   * `LocalSandboxAgent` 并发派发 2 个 `_explorer_subagent` 核实源码细节。
   * 子智能体读取完 800 行源码后，调用 `memory__store_note(topic="l2ss_dispatch_impl", summary="确认 dispatch_packet 在 L112 未重置超时计时器", content="<800行关键源码与调用链>")`。
   * 子智能体向主智能体仅返回一行引用：`[MemoryRef: info_8f9e2d1a] 主题: l2ss_dispatch_impl | 摘要: ...`。主智能体上下文体积压缩 **85%**，彻底解决多轮对话推理变慢问题。
3. **按引用直读原文与真实执行（`general-purpose` / `LocalSandboxAgent`）**：
   * 主智能体调用 `think__reflect_and_plan` 制定修改步骤，派发执行子智能体。
   * 执行者调用 `memory__read_refs(["info_8f9e2d1a"])` 获取 **100% 无损源码原文**（无二手摘要失真），调用 `edit_file` 修改代码，并调用 `execute("pytest tests/test_dispatch.py")` 运行真实单测验证通过（`exit_code == 0`）。

### 4.3 阶段三：真实执行验真门禁与后台异步沉淀（`graphs/memory_graph.py` 横切节点）
任务执行完毕离开 `execution` 节点后，主图流经横切治理节点 `memory_commit_node`（严格遵守 `QA-01` Q3 信息隐藏原则，外部状态机不泄漏 `PipelineEnvelope`，仅读取标准 `AgentResponse`）：

#### 1. 四重硬性验真门禁（`ExecutionVerificationGate.verify(state)`）

| 维度 | 校验条件 | 拦截的反例（直接丢弃不沉淀） |
| :--- | :--- | :--- |
| **终态完整性** | `agent_response.status == "completed"` 且未触发 `recovery_node` 降级 | 超时中断、Token 耗尽降级、达到最大递归步数强退 |
| **工具执行健康度** | 遍历 `agent_response.steps`，核心行动工具（`execute` / `write_file` / `edit_file` / MCP 写入）均成功返回（`exit_code == 0` 或落盘成功，无 `Traceback`） | 脚本运行报错退出、路径越权被拒、测试校验失败 |
| **引用证据锚定** | 本轮会话的 `runtime_memory/{session_id}/` 中存在被最终回复引用的 `info_xxx` 切片，或产生了结构完整的实证答案（`len(final_answer) >= 150`） | 纯寒暄对话、未查任何证据的空洞回复 |
| **非重复防抖** | 计算 `(normalized_problem, referenced_info_ids)` 指纹，24 小时内已沉淀过的相同问题直接跳过 | 用户连续重试同一问题导致的重复图谱提取 |

#### 2. 分流处置与后台零阻塞沉淀
* **❌ 验真未通过**：直接标记该会话的 `runtime_memory/{session_id}/` 为待清理状态（立即删除或随 TTL 回收），**100% 阻断错误经验或半成品进入全局知识库**。
* **✅ 验真通过**：使用 `asyncio.create_task(_background_promote_to_wiki(...))` 在后台异步执行沉淀，**主图立即结束并向用户返回最终答复（0ms 阻塞）**：
  1. 构造 `SourceURI(scheme=SourceScheme.CHAT, location=f"verified/{session_id}", anchor=trace_id)`；
  2. 触发 `global_knowledge_engine.acquire()`（由 `ExecutionTrajectoryAcquirer` 提取最终答案 + 成功 SOP 步骤 + 被最终方案引用的 `info_xxx` 原文，过滤失败试错轮次）；
  3. 触发 `global_knowledge_engine.organize()`（自动抽取 `Labeling` 概念、`RelatingConcepts` 因果边与 `Ontology` 本体）；
  4. 触发 `global_knowledge_engine.save()` 落盘至 `data/llm_wiki/debug/`（Frontmatter 自动注入 `verified_by_execution: true` 与 `overrides_baseline` 关联路径）。

### 4.4 阶段四：长期闭环演化（自动晋升与基线遮蔽）
1. **自动晋升闭环**：当某个沉淀在 `data/llm_wiki/debug/` 的候选卡片，在后续的用户提问中再次被 `FederatedKnowledgeStorage` 召回，且该次任务同样通过了 `ExecutionVerificationGate` 验真（`outcome == SUCCESS`）时，系统自动调用 `wiki_storage.promote_artifact(aid, layer, DEBUG, GOLD)` 将其晋升至 `gold/` 区。
2. **双库 Overlay 治理铁律**：
   * `data/code-kb/` 永远保持 **100% 只读**，外部 `okl-ingest` Skill 随时重跑全量刷新也不会破坏自研沉淀；
   * `data/llm_wiki/gold/` 中的高权重卡片（`1.0`）在检索时通过 `overrides_baseline` 自动遮蔽 `code-kb/` 中的过时基线条目，实现**“静态广度铺路 + 动态实战纠偏”**的自进化闭环。

---

## 5. 分步开发实施清单（预计总工作量：2 人天）

| 阶段 | 扩展方向 | 涉及模块与目标文件 | 核心验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | 横向：工具插件 | 新增 `components/internal_knowledge/tools.py`<br>微调 `infra/deepagent/spec.py` | 主/子智能体可调用 `memory__store_note` 与 `memory__read_refs`；零 `infra -> components` 反向依赖；长调研上下文体积下降 **70%+** |
| **Phase 2** | 横向：联邦存储 | 新增 `components/internal_knowledge/storage/skill_baseline_adapter.py`<br>新增 `components/internal_knowledge/storage/federated_storage.py`<br>接线 `components/internal_knowledge/factory.py` | 联合检索 `llm_wiki` 与 `code-kb` 并按动态权重排序；命中 `gold/release` 纠偏卡片时自动遮蔽旧基线；`code-kb/` 保持 100% 只读零修改 |
| **Phase 3** | 横向：采集与评估 | 新增 `acquisition/handlers/execution_trajectory_handler.py`<br>新增 `organization/heuristics/execution_rules.py` | `@AcquisitionPluginRegistry.register` 自动扫描发现，零改工厂代码；验真轨迹 0.90 高分直通跳过冗余打分 |
| **Phase 4** | 纵向：验真与图挂载 | 新增 `components/internal_knowledge/verification_gate.py`<br>接入 `graphs/memory_graph.py` & `app/container.py` | 失败/降级任务 0 条写入全局库；成功任务在后台异步生成带 `verified_by_execution: true` 的 `llm_wiki/debug/` 候选图谱，主链路 0ms 额外延迟 |
| **Phase 5** | 纵向：生命周期治理 | 增强 `components/internal_knowledge/storage/local_markdown_storage.py` | 超过 24 小时的会话级 `runtime_memory/` 自动清理；候选卡片复现命中并验真成功时自动触发 `DEBUG -> GOLD` 晋升 |
