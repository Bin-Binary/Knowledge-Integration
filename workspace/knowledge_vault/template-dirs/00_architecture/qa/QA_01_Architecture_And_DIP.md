---
title: QA-01 粗粒度：方法论、原则、设计与架构相关
tags: [qa, architecture, dip, hexagonal, acl, lifecycle]
stage: gold
---

# 粗粒度：方法论、原则、设计与架构相关

返回总纲：[[Internal_Knowledge_Architecture]]

### Q1：依赖倒置原则（DIP）与六边形架构（Ports & Adapters）
* **核心疑惑**：为什么强调协议（`protocols/`）是系统起点，且核心业务组件绝对不能导入 LangGraph、OpenAI SDK 或具体存储驱动？
* **核心答案**：核心领域层（`schemas/` + `protocols/` + `components/`）必须保持绝对纯粹，只依赖 Python 原生库与基础类型校验器。依赖箭头永远只从外向内单向流动（`外部框架 -> 协议/数据契约 <- 具体算子`）。外部框架（如 LangGraph）仅仅是六边形最外层的驱动适配器，核心系统随时可零成本脱离它独立运行、迁移至微服务或暴露为 MCP Server。
* **架构拓扑（一句话精髓：核心领域定义标准插孔，所有外部框架和底层存储都必须自己配转接头来插它）**：
  ```text
           [ LangGraph 主图 ]          [ FastAPI 接口 ]
                   │                           │
                   ▼ (左侧：驱动适配器)         ▼
          ┌─────────────────────────────────────────┐
          │          Ports (端口 = protocols/)       │
          │   ┌─────────────────────────────────┐   │
          │   │   Core Domain (核心领域层)       │   │
          │   │   schemas/ + Engine + Base*     │   │
          │   └─────────────────────────────────┘   │
          │          Ports (端口 = protocols/)       │
          └─────────────────────────────────────────┘
                   ▲ (右侧：被驱动适配器)       ▲
                   │                           │
          [ LocalMarkdownStorage ]     [ LLM 推理算子 ]
  ```

### Q2：防腐层（ACL）与域内黑板模式（Blackboard Pattern）的边界划分
* **核心疑惑**：系统内部号称“零胶水代码”，但接入 LangGraph 时还是要在节点里写字段翻译代码，这两者是否矛盾？
* **核心答案**：不矛盾，这是域内高内聚与跨边界防腐层（Anti-Corruption Layer）的职责正交：
  * **域内零胶水**：内部五大环节（`Storage` / `Application` / `Acquisition` / `Organization` / `Engine`）统一以 `PipelineEnvelope` 作为唯一通用黑板载体接力演化，组件间严丝合缝，零格式转换。
  * **边界防腐层**：异构系统（如 LangGraph 的 `MasterAgentState`）拥有各自的状态结构。边界处的 Adapter 节点专门承担“出入站翻译”脏活，守住核心领域层的 100% 纯净。

### Q3：信息隐藏（Information Hiding）与外部状态机零泄漏
* **核心疑惑**：外部系统（如 LangGraph 主图）需要在全局 State 中定义 `knowledge_envelope` 吗？如果遗留外部系统难以改动，如何实现低成本兼容？
* **核心释义**：不该让外部知道的内部变量（如 `PipelineEnvelope`），绝不暴露到外部系统的全局状态（`MasterAgentState`）里；当外部旧系统改不动时，通过外围适配层而非修改核心代码实现互操作。
* **核心答案**：
  * **状态隐藏（黑盒单节点挂载 vs 白盒多节点编排）**：
    * **黑盒单节点挂载（推荐）**：通过 `InternalKnowledgeEngineProtocol.query_and_learn(problem)` 门面方法对外暴露极简契约。`PipelineEnvelope` 仅作为节点局部临时变量创建并销毁，对外仅输出 `rag_context` 字符串，实现零模型泄漏。
    * **白盒多节点编排（按需）**：仅当需要利用 LangGraph 原生条件边控制循环或做 Human-in-the-loop（人工审核中断）时，才将其隔离在子图私有 State（`KnowledgeSubGraphState`）中，跑完后依然只向主图输出标准结果字段。
  * **异构系统兼容三策**：
    1. **智能补全适配层（Enriching Adapter）**：对外系统缺字段时自动补齐默认值（如生成 `trace_id`）或挂载轻量预处理将杂乱输入浓缩为标准 `problem`。
    2. **旁路事件监听（Sidecar / MQ Consumer）**：对无主动调用意识的系统订阅现有 Git Webhook 或消息队列，在后台静默触发 `acquire -> organize -> save` 沉淀知识。
    3. **行业标准兼容协议外壳**：为引擎包裹一层 **MCP Server**、**OpenAPI REST** 或 **OpenAI `/v1/chat/completions` 兼容接口**，实现多 Agent 生态零改造接入。

### Q4：数据治理生命周期与开闭原则（OCP）演进
* **核心疑惑**：如何防止 AI 自动生成的未审核知识污染生产环境？同时如何保证未来新增采集源、领域关系或组织算子时不修改核心调度器？
* **核心答案**：
  1. **三层生命周期物理隔离（`debug -> release -> gold`）**：
     * **写入隔离**：自动化自学习流水线（`Acquisition -> Organization -> Storage`）**仅拥有 `debug/` 目录的写权限**，严禁直接写入 `release/` 或 `gold/`。
     * **权重遮蔽检索**：`Storage.retrieve` 召回时按可信度加权（`gold: 1.0 > release: 0.8 > debug: 0.4`），当同一逻辑 ID 存在高成熟度版本时自动遮蔽低层级副本。
     * **跨层晋升零断链**：所有文件命名与跨文件引用（如 `[[lbl_101]]`）均基于内容指纹生成的全局唯一逻辑 ID，文件在目录间审核晋升时无需重写任何内部链接。
  2. **双注册表插件化演进（OCP）**：
     * **采集侧**：通过 `@BaseKnowledgeAcquirer.register(SourceScheme.XXX)` 装饰器注册协议解析器，新增数据源（如 Notion、Confluence、AST）只需新增实现类并注册。
     * **组织侧**：通过 `@OrganizationPluginRegistry.register(stage=...)` + `pkgutil` 启动扫描自动装配微算子，新增质量过滤器或建边策略对 `KnowledgeOrganizer` 零侵入。       
  3. **开闭原则扩展点**：
    * **开放域概念**：`Labeling.label` 保持 `str`（无法穷举，辅以泛化元分类枚举 `category: NodeCategory` 支持结构化过滤）。
    * **领域关系边**：核心层仅定义通用关系 `GeneralRelationType`，通过泛型 `Generic[RelTypeT]` 注入具体领域枚举（如 `CodeRelationType`），禁止核心文件反向导入业务代码，同时在模型内拦截 `label_1_id == label_2_id` 的无效自环边。
    * **零配置算子发现**：新算子通过装饰器注册表 + `pkgutil` 动态包扫描实现自动发现，主干代码零修改。

### Q5：组件层（`components/`）与编排适配层（`graphs/`、`api/`）的依赖红线是什么？
* **核心疑惑**：组件之间能否互相导入？图编排层能否直接引用注册表或异常映射器等组件工具？
* **核心答案**：严格遵守**单向依赖铁律（零例外）**，防止网状耦合与循环导入：
  1. **适配层（`graphs/`、`api/`）禁入具体组件**：编排层与网关层只能导入 `protocols/`、`schemas/` 与 `infra/`，全局搜索 `from components` 必须为 0 条。若某个映射器（如 `ExceptionMapper`）同时被图编排层和组件层需要，必须下沉至 `infra/`；注册表则抽象为 `AgentRegistryProtocol` 放入 `protocols/`。
  2. **一级业务组件之间禁止横向互导**：例如 `IntentRecognizer` 严禁直接 `import CatalogRouter`。组件间的协作必须通过 `protocols/` 声明依赖，由组合根（`bootstrap.py`）在启动时统一注入。
  3. **二级共享基类收拢原则（`components/_shared/`）**：仅当某个抽象模板或无状态算子**跨 2 个及以上一级业务域复用**时（如 `BaseQualityEvaluator` 同时服务于知识库切片打分与持久化记忆价值评估），才收入 `components/_shared/`；域内私有基类（如 `BaseRecoveryManager`）保留在各自领域目录内以维持高内聚。

### Q6：混合向量检索（Hybrid GraphRAG）在六边形架构中的职责切分
* **核心疑惑**：向量检索与存储横跨底层驱动（Qdrant/Embedding）与领域知识图谱（`20_wiki` 分层索引与 `[[双链]]` 扩展），在 `infra/` 与 `components/internal_knowledge/` 之间如何划清边界？
* **核心释义**：
  1. **基础设施层（`infra/vector/`）**：只负责“数字与通用载体”的存取算（文本转向量、向量相似度计算、通用键值对过滤），**严禁感知任何业务语义**。
  2. **能力层（`components/internal_knowledge/storage/`）**：负责“领域知识规则”的翻译与图谱游走（L1~L4 差异化摘要提取、生命周期权重过滤、解析 `[[双链]]` 执行 1-Hop/多跳上下文水合）。
* **核心答案**（遵循 DIP 双向隔离，通过 `protocols/vector_store.py` 桥接）：
  ```text
  [ components/internal_knowledge/storage/HybridVectorMarkdownStorage ]
      │  ① 解析 20_wiki 抽取单行判据 + 组装过滤条件 (stage/layer/degree)
      │  ② 拿到锚点 ID 后解析底部 [[双链]] 执行确定性图谱扩展
      ▼ (依赖通用契约：EmbeddingProviderProtocol / VectorStoreProtocol)
  [ protocols/vector_store.py ]
      ▲ (底层驱动实现，零业务语义)
  [ infra/vector/LocalSentenceEmbedder + QdrantVectorStore ]
  ```
  * **演进收益**：Qdrant 在架构中仅作为轻量级“语义锚点指针库”（只存摘要向量、YAML 元数据与逻辑 ID），完整正文与拓扑关系依然保留在 Markdown Vault 中。未来将本地 Qdrant 切换为远程集群、pgvector 或更换云端 Embedding API 时，只需在 `infra/vector/` 替换适配器并在 `app/container.py` 改一行接线，知识库检索与双链扩展逻辑**零修改**。
* **代码正反例对比**：
  * **❌ 反例（业务语义污染基础设施层）**：
    ```python
    # 错误示范：infra/vector/qdrant_store.py 中出现领域概念与双链解析
    class QdrantVectorStore:
        def search_wiki(self, query_vec: list[float], stage: str):
            # 违反边界：底层存储驱动不应知道 "20_wiki"、"gold" 或 "[[双链]]" 是什么
            hits = self._client.query_points(..., query_filter={"stage": stage})
            for hit in hits:
                md_text = Path(f"20_wiki/{stage}/labeling/{hit.id}.md").read_text()
                links = re.findall(r"\[\[(.*?)\]\]", md_text)  # 图谱扩展逻辑泄漏到 infra
    ```
  * **✅ 正例（通用契约隔离，领域规则收口于能力层）**：
    ```python
    # 1. infra/vector/qdrant_store.py（纯技术驱动，只认通用字典过滤）
    class QdrantVectorStore(VectorStoreProtocol):
        def search(self, collection: str, query_vector: list[float], filters: dict, top_k: int):
            return self._client.query_points(
                collection_name=collection,
                query=query_vector,
                query_filter=self._build_filter(filters),
                limit=top_k,
            )

    # 2. components/internal_knowledge/storage/hybrid_storage.py（领域规则 + 双链游走）
    class HybridVectorMarkdownStorage(LocalMarkdownStorage):
        def __init__(self, embedder: EmbeddingProviderProtocol, vector_store: VectorStoreProtocol, **kwargs):
            super().__init__(**kwargs)
            self._embedder = embedder
            self._vector_store = vector_store

        def _sync_search_vault(self, problem: str) -> list[str]:
            vec = self._embedder.embed_text(problem)
            hits = self._vector_store.search("ci_20_wiki", vec, filters={"stage": ["gold", "release"]}, top_k=3)
            return [h.payload["artifact_id"] for h in hits]  # 拿到锚点后再由能力层执行双链水合
    ```

### Q_7：为什么大模型高可用（异构灾备切换）必须下沉到网关切面，而不能放在状态机恢复层？

• 归属档案：[[QA_01_Architecture_And_DIP]]（粗粒度）
• 核心疑惑：在多模型灾备场景下（如主模型 GLM-V5.1 限流时自动切换备用模型 DeepSeek-v4-Flash-SZ），为什么将其实现为 LangGraph 状态机恢复节点（recovery_node）的插件会导致代码严重膨胀，而下沉为 LLM Adapter 切面（Middleware）却能实现新节点零改动？
• 核心释义：网关级透明切面（Middleware / Decorator）是指在调用底层外部服务的客户端外层包裹装饰器，在不改变接口签名和上层业务感知的前提下，透明完成重试、熔断、格式清洗或主备切换。
• 核心答案：必须遵循关注点分离（SoC）与正交解耦原则——基础设施高可用（重试、异构模型切换、本地正则清洗）属于网关/客户端层职责，必须在调用点内部毫秒级闭环；状态机恢复层（Recovery Graph）只负责业务级语义自愈（如低置信度反问澄清）与最终静态降级。若将模型切换放在状态机层，状态机必须感知每个业务节点的输入构造、中间产物结构及回填路由，每新增一个业务子图就要同步修改恢复插件、装配容器与图路由边，严重违反开闭原则（OCP）且会中断已完成的前置多步迭代。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：在状态机恢复层实现 ModelFailoverRecovery 插件，并在 /app/container.py 注入 stage_executors 重建知识引擎，同时在 recovery_graph.py 和 master_graph.py 中硬编码回填 knowledge:deep_learn 的状态增量。死穴所在：业务节点拓扑与基础设施高可用强耦合，新增任意子图都必须修改 4 个核心架构文件，且子图内部第 N 步限流会导致前 N-1 步成果全部作废重跑。
	• ✅ 正例（Best Practice）：编写实现 StructuredLLMProtocol 与 StreamingLLMProtocol 的 ModelFailoverMiddleware，在 /app/llm_factory.py 中以洋葱模型包裹在 LocalJsonHealerMiddleware(HybridLangChainAdapter) 外层。核心收益：业务组件（HybridIntentRecognizer、WorkspaceGapRouter）与图路由层零修改、零感知，单次 LLM 调用失败时在毫秒级内部切换 DeepSeek 继续执行，只有双模型全挂时才冒泡至 recovery_node 走静态降级。


### Q_8：为什么需要消除中间层与标准化映射器之间的异常转换重叠，建立单一事实来源？

• 归属档案：[[QA_01_Architecture_And_DIP]]（粗粒度）
• 核心疑惑：当调用链路中已经存在统一的 RegistryExceptionMapper 负责将第三方异常映射为标准错误码时，为什么在 LLM 调用切面中再写一层 LLMErrorNormalizerMiddleware 会导致双轨制维护与架构冗余？
• 核心释义：单一事实来源（Single Source of Truth, SSOT）是指某一类映射规则或领域知识在系统中仅在一个权威位置维护，避免多处重复转换导致语义割裂或同步遗漏。
• 核心答案：必须区分“调用链路中的热修复（Middleware）”与“节点边界的事后快照（Mapper）”的职责边界。LocalJsonHealerMiddleware 能够原地清洗并返回合法业务对象，是不可替代的运行时热修复；而单纯把 RateLimitError、APITimeoutError 等 SDK 异常转译为业务异常的 LLMErrorNormalizerMiddleware，其转换规则与 RegistryExceptionMapper 完全重合。保留双层转译会导致同一异常写两遍映射逻辑，一旦新增第三方 SDK 就需两处同步修改。因此应删除单纯转译型中间件，将所有底层异常的归一化收敛到 RegistryExceptionMapper 配置表中。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：同时保留 LLMErrorNormalizerMiddleware（将 OpenAI SDK 异常转译为 ModelServiceUnavailableError）和 RegistryExceptionMapper（再次配置 RateLimitError 映射规则），增加一层无实质收益的异步装饰器调用栈。死穴所在：违反单一事实来源原则，同一类三方异常的映射逻辑分散在切面与配置表两处，新增 SDK 时极易遗漏或产生状态码定义冲突。
	• ✅ 正例（Best Practice）：仅保留 LocalJsonHealerMiddleware 与 ModelFailoverMiddleware 处理调用期热修复与主备切换；删除 LLMErrorNormalizerMiddleware，将所有未捕获的底层三方 SDK 异常直接穿透至节点 except 块，由 RegistryExceptionMapper 依据 DEFAULT_EXCEPTION_SPECS 统一映射为 FailureContext。核心收益：消除冗余装饰器栈，所有三方异常映射规则收口于单一声明式配置表，维护成本减半。

### Q_9：如何识别职责“过度集中（God Object / 跨层越权）”信号，并通过“能力下沉”避免牵一发动全身？

• 归属档案：[[QA_01_Architecture_And_DIP]]（粗粒度）
• 核心疑惑：在系统演进过程中，为什么当我们试图让一个全局协调器（如状态机恢复节点 recovery_node）同时接管不同业务阶段的重放执行、参数重组与状态回填时，会导致“每加一个新功能就要改四五个文件”的联动爆炸？
• 核心释义：职责过度集中（Over-Centralization）是指上层编排器越权承担了本该由底层组件自治消化的基础设施细节，从而退化为全知全能的“上帝对象”；能力下沉（Push-Down / Localization）则是将通用横切能力下移到距离调用点最近的边界层（如网关中间件）闭环解决。
• 核心答案：核心诊断标准是“散弹式修改（Shotgun Surgery）”——当扩展一个单点业务节点，却被迫同时修改插件类、依赖容器、恢复节点和主图路由边时，说明全局恢复层承担了不该属于它的“阶段重放与状态映射”职责。架构演进中必须遵循“就近自治原则”：能在单次底层接口调用内部解决的技术性重试与主备模型切换，绝不上抛到全局业务工作流编排层。把模型切换下沉到 infra/middlewares/ 后，全局恢复层卸载了所有与阶段输入输出耦合的重放器，重新回归轻量化。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：为了让 knowledge:deep_learn 支持主模型限流切换，在 ModelFailoverRecovery 中引入 stage_executors 回调字典，在 container.py 编写 _replay_knowledge_deep_learn 重建引擎并手动封包状态，再到 recovery_graph.py 和 master_graph.py 中硬编码字典合并与专属前向推进分支。死穴所在：全局恢复层被迫知晓所有业务子图的内部构造与状态 Schema，职责高度集中，系统扩展成本随节点数呈线性恶化。
	• ✅ 正例（Best Practice）：将“主模型挂掉切换备用模型”这一纯技术高可用能力下沉至 ModelFailoverMiddleware，直接在单次 generate_structured 调用内部完成切换与返回；删掉恢复层的所有阶段重放器与状态回填分支，让 recovery_node 仅处理极少数双模型全挂后的静态降级与业务反问。核心收益：彻底消除跨文件联动修改，新增任意业务子图或智能体无需在恢复层和主控图写一行适配代码。

### Q_10：为什么存储治理适合用 ABC 模板方法，而采集、组织与运用环节必须坚持“零继承 Protocol + 组合模式”？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：既然全链路都在强调“零继承 Protocol 与组合优于继承”，为什么 `BaseKnowledgeStorage` 和 `BaseMarkdownArtifactWriter` 依然使用了 `ABC` 抽象基类，而 `BaseKnowledgeApplicator` 却需要重构剥离 `ABC`？
* **核心释义**：
  * **好莱坞原则（模板方法）**：由父类死锁不可逾越的控制流骨架与安全红线，子类只负责填空底层介质动作。
  * **组合装饰器（Decorator/Composite）**：通过包裹实现了相同 `Protocol` 的内部组件来增强行为，支持无限层嵌套而不产生类爆炸。
* **核心答案**：架构模式的选择取决于**变化点在“骨架流程”还是在“底层动作”**。存储治理（`BaseKnowledgeStorage` / `BaseMarkdownArtifactWriter`）拥有全系统级刚性安全红线——所有自动化产物必须死锁在 `debug/` 缓冲区、命中 `release/` 或 `gold/` 必须进 `.patch_queue.jsonl`、且必须生成 `StorageReceipt`——用 `ABC` 模板方法能从语法层面防止新存储后端绕过治理规则；而运用（`Application`）、采集（`Acquisition`）和组织（`Organization`）的控制流高度动态，未来随时会扩展多级链式组合求解器（如规则快答 ➔ LLM 求解），若用 `ABC` 继承会导致内外层重复播报状态与重复校验，必须采用“零继承 `Protocol` + 组合守卫装饰器”。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 让所有求解器强制继承 ABC 基类
    class BaseKnowledgeApplicator(ABC, KnowledgeApplicationProtocol):
        async def resolve(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
            emit_component_status("【运用】开始诊断...")
            res = await self._evaluate_and_solve(...)
            return envelope.model_copy(update={"problem_resolution": ResolveProblem.model_validate(...)})
    ```
    *死穴所在*：一旦未来引入组合求解器（先走本地缓存规则求解，未命中再调用 `LLMKnowledgeApplicator`），内外两层都继承自 `BaseKnowledgeApplicator`，会导致状态播报打印两次、Pydantic 重校验重复执行，且无法接入第三方无继承适配器。
  * ✅ **正例（Best Practice）**：
    ```python
    # 独立求解器零继承实现协议，外层通过组合守卫装饰器统一收口校验与日志
    class LLMKnowledgeApplicator(KnowledgeApplicationProtocol):
        async def resolve(self, envelope: PipelineEnvelope) -> PipelineEnvelope: ...

    class GuardedKnowledgeApplicator(KnowledgeApplicationProtocol):
        def __init__(self, inner: KnowledgeApplicationProtocol) -> None:
            self._inner = inner
        async def resolve(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
            # 统一前置校验、委托执行、ResolveProblem.model_validate 闭环重校验
            ...
    ```
    *核心收益*：彻底消灭继承树耦合，支持任意层级的求解器串联组合，同时保持对上层 `InternalKnowledgeEngine` 的纯协议透明性。

### Q_11：底层大模型/网络原生异常与业务封装异常（`KnowledgePipelineError`）在全链路中应如何分流，才能不破坏全局异常恢复节点？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：既然系统预定义了 `KnowledgePipelineError`，为什么不能在所有组件的 `try...except Exception` 中把捕获到的异常全部包装成 `KnowledgePipelineError` 统一抛出？
* **核心释义**：**声明式异常映射器（`DEFAULT_EXCEPTION_SPECS`）**通过匹配原生异常类型（如 `RateLimitError`、`APITimeoutError`）精确分派恢复策略（如 429 退避重试、504 切换备用模型）。
* **核心答案**：必须实行**“原生基础设施异常直接透传 + 业务规则阻断/降级汇总抛出 `KnowledgePipelineError`”的双轨分流机制**。如果在单次推理或路由组件（如 `GapRouter`、`LLMLabelExtractor`、`LLMKnowledgeApplicator`）内部用宽泛的 `except Exception` 吞掉原生异常并强行改写为 `KnowledgePipelineError`，会把具体的 `model.rate_limited`（429）或 `model.unavailable`（504）掩盖成笼统的业务错误码，导致上层专门的模型恢复节点彻底失明；只有当发生纯业务规则阻断（如缺失上下文、路径越界、工作区未匹配到文件）或容错批处理 100% 全军覆没（如关系建模所有窗口均调用失败）时，才应抛出 `KnowledgePipelineError` 触发局部保底落盘或引导用户。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 在 CompositeKnowledgeAcquirer._resolve_target_uris 中无差别捕获原生异常
    try:
        routed_uris = await self._gap_router.route(...)
    except Exception as exc:
        raise KnowledgePipelineError(message=f"路由失败: {exc}", stage="gap_routing") from exc
    ```
    *死穴所在*：大模型触发 `RateLimitError` (429) 时被改写为 `knowledge.gap_routing_error`，外层 `registry_exception_mapper` 无法识别限流状态码，导致恢复节点放弃退避重试而直接向用户报错中断。
  * ✅ **正例（Best Practice）**：
    ```python
    # 单次前置调用让原生异常直接冒泡；批处理后置阶段仅在 100% 窗口全灭时抛业务降级信号
    routed_uris = await self._gap_router.route(...)  # 原生 RateLimitError/APITimeoutError 直接透传
    if not routed_uris:
        raise KnowledgePipelineError(message="未匹配到文件", stage="gap_routing")  # 纯业务阻断抛业务异常

    # LLMRelationBuilder.build() 中单窗口失败返回 None，全窗口全灭抛出业务异常触发 Organizer 部分落盘保护
    if total_windows > 0 and failed_windows == total_windows:
        raise KnowledgePipelineError(message="所有关系推理窗口均调用失败", stage="organization")
    ```
    *核心收益*：基础设施波动能精准触发模型恢复节点自愈，而局部增强阶段（3.3 建边 / 3.4 聚拢）失败又能触发 `KnowledgeOrganizer` 的 `P1-2` 保护，保住前面已消耗 Token 提取的 `Labeling` 概念节点顺利落盘。

### Q_12：当业务组件从“分层目录”向“高内聚独立组件”演进时，领域数据模型、专属协议与领域异常应该放在项目根目录还是收敛进组件内部？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：目前 `schemas/internal_knowledge`、`protocols/internal_knowledge` 和 `KnowledgePipelineError` 都放在全局根目录（`schemas/`、`protocols/`、`infra/`）下，导致 `internal_knowledge` 组件反而要反向依赖基础设施里的业务异常，且跨项目复用时文件散落四处。
* **核心释义**：
  * **稳定性依赖原则（SDP）**：组件只能依赖比自己更稳定的通用底座（如 `ImmutableSchema`、`StructuredLLMProtocol`），严禁让底层基础设施反向知晓具体业务领域的异常或状态。
  * **组件自包含（Self-Contained Vertical Slice）**：仅服务于单一领域的子协议、数据载体与业务异常应内聚在组件目录内，实现“拷走即用”。
* **核心答案**：全局根目录只应保留**跨多个业务组件共享的通用契约与极薄底座**（如 `ImmutableSchema`、`StructuredLLMProtocol`、`AppBaseError`）；所有**仅被 `internal_knowledge` 内部子算子实现的协议**（如 `LabelExtractorProtocol`）、**领域数据模型**（如 `PipelineEnvelope`、`Ontology`）以及**领域专属异常**（`KnowledgePipelineError`），在架构演进时都应当收口进 `components/internal_knowledge/` 内部。全局异常映射器只需通过鸭子类型属性（`error_code`、`user_friendly_hint`）识别异常，无需导入具体领域异常类，从而彻底消除循环与反向依赖。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. 把知识库专属阶段异常定义在全局基础设施 infra/exceptions.py 中
    class KnowledgePipelineError(Exception):
        def __init__(self, message: str, stage: Literal["acquisition", "organization", ...]): ...

    # 2. 只有 internal_knowledge 内部使用的子协议散落在全局 protocols/internal_knowledge.py
    ```
    *死穴所在*：基础设施层 `infra` 被迫耦合了“知识采集/组织”等业务阶段概念；外部若想单独提取 `internal_knowledge` 组件，必须跨 4 个顶层目录手动翻找依赖文件。
  * ✅ **正例（Best Practice）**：
    ```python
    # 组件内部自包含目录结构（V2 演进目标）：
    # components/internal_knowledge/
    #   ├── exceptions.py   (定义 KnowledgePipelineError，仅继承通用基类)
    #   ├── protocols.py    (定义内部子算子协议 LabelExtractorProtocol 等)
    #   ├── schemas/        (定义 PipelineEnvelope / Ontology 等领域模型，仅继承根 ImmutableSchema)
    #   └── __init__.py     (统一对外暴露门面)
    ```
    *核心收益*：实现垂直切片高内聚，依赖方向严格单向指向底层稳定底座，组件具备零胶水独立打包与迁移能力。

---

### Q_13：为什么插件装配容器（如 `app/container.py`）和知识落盘适配器（如 `LocalMarkdownStorage`）必须通过“构造函数签名自省注入”与“跨层上下文显式传参”来消除隐式断链？

- **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度：方法论、架构原则 DIP、系统边界、模块依赖方向、全链路生命周期）
- **核心疑惑**：为什么底层组件明明已经实现了自动扫描（`discover()`）和摘要生成（`slice_summary`），但在运行时却出现“新插件拿不到 `knowledge_engine` 依赖”或“落盘后的 L1 文件核心摘要依然显示默认占位符”的隐式断链？
- **核心释义**：**声明式签名依赖注入（Signature-Based DI）与显式上下文桥接**是指组合根（Composition Root）通过 `inspect.signature` 动态匹配目标组件构造函数声明的依赖项，并在跨层数据转换边界（`GraphBatchContext`）显式聚合传递中间产物元数据，而非依赖硬编码传参或隐式约定。
- **核心答案**：
  1. **避免组合根成为扩展瓶颈**：在依赖倒置架构中，`app/container.py` 是全系统的唯一组合根。若在装配插件时硬编码 `spec.agent_cls(llm_client=llm)`，每当新增一个需要 `knowledge_engine` 或 `output_dir` 的垂直 Agent，就必须修改容器代码，破坏了插件自发现的开闭原则（OCP）。
  2. **防止跨层数据桥接丢失字段**：`LLMLabelExtractor` 在 3.2 阶段将生成的 `slice_summary` 写入 `Labeling.rich_semantics`，而 `InformationArtifactWriter` 在 4.0 阶段从 `GraphBatchContext.info_summaries` 读取摘要。若 `LocalMarkdownStorage.build_batch_context` 未显式聚合该字段，上游计算结果就会在落盘边界静默丢失，导致 L1 卡片退化为默认占位符并丧失 50% 的摘要检索加权（`summary_bonus`）。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：
    ```python
    # 反例1（app/container.py）：硬编码实例化参数，新增插件无法获取可选依赖
    registry.register_instance(spec.agent_cls(llm_client=llm))

    # 反例2（local_markdown_storage.py）：构建 GraphBatchContext 时漏传 info_summaries
    return GraphBatchContext(
        trace_id=envelope.trace_id,
        info_to_labels=info_to_labels,
        # 漏传 info_summaries，导致 InformationArtifactWriter 永远读取到空字典 {}
    )
    ```
    *死穴*：插件扩展被迫侵入核心容器代码；跨层元数据断链导致下游静默退化为占位文本且难以从报错日志直接察觉。
  - ✅ **正例（Best Practice）**：
    ```python
    # 正例1（app/container.py）：基于 inspect.signature 按需匹配注入 shared_deps
    sig = inspect.signature(spec.agent_cls.__init__)
    init_kwargs = {"llm_client": llm}
    for param_name in sig.parameters:
        if param_name not in ("self", "llm_client") and param_name in extra_deps:
            init_kwargs[param_name] = extra_deps[param_name]
    registry.register_instance(spec.agent_cls(**init_kwargs))

    # 正例2（local_markdown_storage.py）：在 build_batch_context 中显式聚合 slice_summary 回填
    info_summaries[lbl.info_id] = summary
    return GraphBatchContext(..., info_summaries=info_summaries)
    ```
    *核心收益*：新增任意依赖签名的业务 Agent 均实现“零改 `container.py` 自动装配”；跨层图谱元数据端到端无损闭环，L1 摘要渲染与检索加权全链路打通。

### Q_14：如何在异步图（LangGraph）阻塞执行期间，打破前端 SSE 假死并避免双重遥测事件重复？

- **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度：全链路生命周期与异步通信边界）
- **核心疑惑**：底层 `DeepAgentWorkerRunner.run` 调用的是阻塞式 `graph.ainvoke(...)`，必须等全部推理轮次结束才返回 `AgentStep` 列表；若同时引入实时 `progress_queue` 旁路推送与收尾阶段批量回放，如何兼顾“秒级进度可见”与“前端时间线不重复”？
- **核心释义**：**双流聚合与状态去重（Dual-Stream Multiplexing & Deduplication）**是指在门面层通过独立异步协程并行消费“图状态更新流”与“ContextVars 旁路遥测队列”，并以状态标志位屏蔽收尾阶段的冗余回放。
- **核心答案**：必须在应用门面层（`AgentApplication.astream_turn`）建立 `merged_queue` 并行泵取 `streaming_graph.astream` 与 `progress_queue`，同时设置 `has_realtime_telemetry` 标记屏蔽执行器收尾时批量回放的 `step` 事件，并增加 8 秒超时 `heartbeat` 保活。若不这样做，要么长耗时任务在执行期间前端长达数分钟无响应导致连接超时假死，要么任务结束瞬间前端时间线会重复刷出两份一模一样的工具调用卡片。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：仅依赖 `BaseDeepToolAgent.stream` 在 `await self.run()` 返回后遍历 `resp.steps` 吐出进度，或直接同时消费 `progress_queue` 与 `custom` 的 `step` 事件而不加过滤。**死穴所在**：前者导致 60 轮推理期间前端完全黑盒阻塞且易触发网关 SSE 超时断连；后者导致 `DeepAgentGuardMiddleware` 实时推送一次、收尾 `BaseDeepToolAgent.stream` 再回放一次，前端进度条出现双份噪声。
  - ✅ **正例（Best Practice）**：在 `AgentApplication.astream_turn` 中并发启动 `_pump_graph` 与 `_pump_progress` 汇入 `merged_queue`，外层使用 `asyncio.wait_for(..., timeout=8.0)` 注入 `phase="heartbeat"` 保活心跳，并在收到首个 `progress` 事件后置位 `has_realtime_telemetry = True`，自动跳过 `chunk_type == "step"` 的收尾回放。**核心收益**：全链路实现毫秒级实时遥测透传、零重复卡片渲染与长推理防断连保活。

### Q_15：引入 DeepAgents 等自主智能体框架时，如何防止它吞并自研主控图并守住四层依赖倒置（DIP）边界？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：DeepAgents 自带规划（`write_todos`）、记忆、人工审批与路由能力，直接用它替换现有 `graphs/` 还是仅下沉到 `infra/`？全量替换会破坏什么？
* **核心释义**：**防腐层与下沉运行时（Anti-Corruption Runtime）**——将外部重型 Agent 框架封装在基础设施层（`infra/`）内，仅借用其“长上下文自动压缩 + 沙箱工具 + 隔离子智能体”能力，严禁其反向控制全局路由、审批门与状态持久化。
* **核心答案**：
  1. **架构定位必须是“确定性大脑 + 自主化特种兵”**：全局意图识别、8节点主图拓扑（`master_graph`）、路由审批（`governance_graph`）、DAG 任务重规划（`LLMPlanner`）与三阶段知识库治理（`debug → gold → release`）必须保留自研，保证业务确定性；DeepAgents 仅下沉到 `infra/deepagent_runtime.py`，作为单兵深度执行引擎供 `SkillExecutorAgent` 等原子节点调用。
  2. **零反向依赖铁律**：`infra/` 下任何模块严禁导入 `components/`、`graphs/` 或 `app/`。通过 `DeepWorkerSpec` 不可变配置接收提示词与能力边界，内部异常统一经 `RegistryExceptionMapper` 映射为 `FailureContext` 上抛，由外层 `recovery_node` 接管。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `graphs/master_graph.py` 中直接用 `create_deep_agent` 替代整个主状态图，并在 `infra/deepagent_runtime.py` 中直接 `from components.internal_knowledge import ...` 硬编码知识库路径与审批逻辑。
    * *死穴所在*：彻底破坏四层隔离（循环依赖），且 DeepAgents 线性 `write_todos` 无法替代 `LLMPlanner` 的显式 DAG 并发与动态重规划，同时绕过了 `RouteApprovalMiddleware` 路由级审批门。
  * ✅ **正例（Best Practice）**：在 `infra/deepagent_runtime.py` 中构建纯底层工厂 `DeepAgentRuntimeFactory` 与 `DeepAgentWorkerRunner`，在 `components/agents/tool_agents.py` 中让 `SkillExecutorAgent` 组合该 Runner，外部仍暴露标准 `AgentProtocol`（`RouteContext -> AgentResponse`）。
    * *核心收益*：上层 `PlanAndSolveAgent` 调度逻辑一行未改，底层却白嫖了长上下文自动压缩与大输出转存能力，完美消除 60+ 轮源码分析的 Token 溢出。

### Q_16：底层通用工具是否应在描述中引导调用上层扩展工具？如何防止大模型“工具退化”走 Shell 绕路？
归属档案：[[QA_01_Architecture_And_DIP]]（粗粒度）
核心疑惑：本地大模型习惯性通过 `builtin__run_shell` 执行 `type` 或 `python -c` 变相读写文件、调 Git，若直接在 `BuiltInToolProvider` 中点名引导调用 `git__*` 或 `builtin__read_multiple_files` 是否合理？
核心释义（可选）：**反向耦合（Reverse Coupling）** 指底层基础组件显式依赖或知晓上层可选扩展插件的存在，导致底层无法独立复用或环境裁剪时产生误导。
核心答案：**不合理，底层 Provider 必须保持绝对纯净，仅声明自身职责禁区；路由导向由基类用一句不点名任何具体工具的通用原则统一兜底。** 如果在 `BuiltInToolProvider` 中点名 `git__*` 或批量工具，一旦某环境未挂载对应插件，System Prompt 就会诱导模型调用不存在的工具；如果在基类中用 `if "tool_name" in bound_names` 硬编码拼接提示，则会违反开闭原则（OCP），导致每新增一个工具都要修改基类源码。
真实正反例对比：
- ❌ 反例（Anti-Pattern）：在底层 `BuiltInToolProvider.get_tools_for_agent` 的 `run_shell` 描述中写死 `"Git 操作请优先使用 git__* 专属工具，批量读请用 builtin__read_multiple_files"`，或在 `BaseToolCallingAgent` 中硬编码判断工具名动态拼接路由规则。**死穴**：底层组件反向耦合上层可选插件，扩展新工具时需反复修改核心基类。
- ✅ 正例（Best Practice）：`BuiltInToolProvider` 仅界定自身边界（`"仅适用于测试、编译、环境探测等系统级操作，严禁用于读取或写入文本文件"`）；同时在 `BaseToolCallingAgent._assemble_messages` 的 `os_hint` 中注入一句通用原则（`"存在专用工具时必须优先调用专用工具，严禁通过通用 Shell 命令行变相替代"`），各扩展工具（`GitToolProvider`、`BatchFileToolProvider`）仅通过自身标准的 `description` 自治描述能力。**核心收益**：零反向耦合、零自定义元数据字段，未来新增任何工具插件均无需修改基类。

---

### Q_NEW：为什么主图洋葱链（ContextGuardMiddleware）无法治理 DeepAgent 内部的上下文膨胀，如何实现双层窗口协同与算法复用？
- **归属档案**：`[[QA_01_Architecture_And_DIP]]`（粗粒度）
- **核心疑惑**：主图入口已经挂载了 `ContextGuardMiddleware` 做上下文窗口治理，为什么 `local_sandbox_agent` 在单次长任务执行到 `Round #8+` 时，消息列表仍会膨胀到数十条导致单轮推理耗时从 20 秒暴增至数分钟？
- **核心释义**：
  - **外层会话窗口（Session-Level Window）**：治理跨多轮 HTTP 请求之间的历史对话记忆（`safe_history`），运行在进入执行节点之前。
  - **内层执行窗口（In-Task Trajectory Window）**：治理单次节点内部 ReAct 循环中几十轮 `AIMessage` 与长文本 `ToolMessage` 的工具调用轨迹。
- **核心答案**：两者的生命周期与所处时空维度完全隔离。主图 `ContextGuardMiddleware` 仅在 `execution` 节点启动前执行一次，无法介入单次节点内部的多轮工具调用循环。必须在 `infra/middlewares/` 中挂载内层滑动窗口中间件（`DeepAgentContextWindowMiddleware`），同时将滑动窗口压缩算法下沉抽取为无状态纯函数内核（`infra/context_compactor.py`），供内外两层共用同一套折叠逻辑，在不破坏 `tool_call_id` 配对骨架的前提下锁定单轮输入 Token 上限。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：仅依赖主图 `ContextGuardMiddleware` 裁剪 `context.safe_history[-6:]`，在 `DeepAgent` 内部对 `read_file` 返回的数万字符源码全文不做任何折叠，直接原样传给后续 20 轮 `awrap_model_call`（死穴：输入 Token 随轮次指数级滚雪球，后期单轮推理卡死数分钟，且提示词里被迫堆砌大量“单次只读 150 行”的保姆级软约束）。
  - ✅ **正例（Best Practice）**：将折叠算法抽离至 `infra/context_compactor.py` 的 `compact_tool_messages()`，在 `DeepAgentContextWindowMiddleware.awrap_model_call` 中通过 `request.override(messages=...)` 构造临时视图，永久保留头部 `SystemMessage` + 首条 `HumanMessage` 与尾部最近 12 条交互，将中间早期超长 `ToolMessage` 原地折叠为 200 字摘要（核心收益：不污染 LangGraph 状态快照，单轮推理耗时恒定在 20~30 秒，大幅削减提示词软约束）。

---

### Q_NEW：当平台自研协议与第三方框架（DeepAgents / LangChain）并存导致执行通路分叉时，如何收口底层高可用容灾避免重复代码？
- **归属档案**：`[[QA_01_Architecture_And_DIP]]`（粗粒度）
- **核心疑惑**：平台常规组件走 `ModelFailoverMiddleware -> LocalJsonHealerMiddleware -> HybridLangChainAdapter` 洋葱链，而 `DeepAgentWorkerRunner` 编译前通过 `extract_chat_models()` 剥离了外层中间件，导致容灾逻辑不得不在 `ModelFailoverMiddleware` 和 `DeepAgentGuardMiddleware` 中写两遍，如何彻底收敛？
- **核心释义**：**防腐层（Anti-Corruption Layer, ACL）**是在自研核心协议与外部第三方框架之间建立的隔离边界，防止外部原生对象（如 `BaseChatModel`）的接口契约反向污染上层业务架构。
- **核心答案**：在集成异构框架时，通过 `extract_chat_models()` 隔离接口差异是合理的，但“主备模型容灾”与“网关瞬态 400 JSON 序列化抽风（如 LiteLLM 返回 `Unterminated string`）原地重试”属于最底层的物理模型基础设施能力，不应在中间层分叉。应将其下沉封装为继承自 LangChain 原生 `BaseChatModel` 的 `ResilientChatModel`，使两条通路在最底层共享唯一一套容灾内核。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：在 `ModelFailoverMiddleware.generate_with_tools` 和 `DeepAgentGuardMiddleware.awrap_model_call` 中各自维护一套 `try/except` 容灾切换与 `BadRequestError` 重试分支，甚至在 `PlanAndSolveAgent` 中硬编码匹配错误字符串触发重规划（死穴：双处维护极易漏改，且 `BadRequestError` 作为 `APIStatusError` 子类若捕获顺序不当会导致重试分支成为不可达代码）。
  - ✅ **正例（Best Practice）**：提取公共判定器 `is_transient_gateway_bad_request()`，并在 `infra/deepagent/spec.py` 中定义原生 `ResilientChatModel(BaseChatModel)` 统一封装 `primary` 与 `backup` 模型（包括 `bind_tools` 透传 `with_fallbacks`），让 `DeepAgentGuardMiddleware` 剥离全部容灾分支瘦身至 ~110 行（核心收益：主智能体、并发子智能体与常规适配器 100% 共享唯一底层容灾通路，局部抽风 1 秒原地恢复，不惊动外层 `LLMPlanner.replan`）。

---

### Q_NEW：为什么大型结构化 JSON 在 max_tokens 边界被网关拦截报 400 时，不能依赖原地重试，而必须降级为“大纲提取 + 列表分片流式生成”？

* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：内网网关在结构化输出触及 max_tokens 上限时直接返回 400 BadRequestError ("Unterminated string")，掩盖了正常的 finish_reason="length" 信号，导致原地重发必然再次触发相同的物理长度截断。
* **核心释义**：列表分片增量生成（Item-by-Item Chunking）是指将单次超长结构化输出拆解为“1 次轻量骨架大纲提取 + N 次小批量并发流式详情填充”，再在本地合并校验为完整强类型对象的降级架构。
* **核心答案**：当输出体积受限于模型单次最大输出窗口（max_tokens）这一物理边界时，任何不改变输入载荷与响应粒度的重试（原地重试或直接切备用模型）都会命中同样的截断死循环。必须在恢复管线中通过动态 Schema 拆解把大列表降维为小批量流式拉取，并剥离服务端 response_format 强制校验参数改用提示词约束 + 本地 L1 自愈解析，才能在保证上层 generate_structured 调用完全透明的前提下彻底突破单次输出上限。
* **真实正反例对比**：
* ❌ **反例（Anti-Pattern）**：在 ResilientChatModel 中仅依赖 TransientGateway400RetryStrategy 对 BadRequestError("Unterminated string") 进行原样重发，或直接透传 response_format 让网关在整包生成完毕前做严格 JSON 校验。（死穴：物理输出长度超过 max_tokens 是确定性上限而非瞬态网络抖动，重发只会白白浪费长文本推理耗时并 100% 再次报 400）。
* ✅ **正例（Best Practice）**：在 ChunkedStructuredFallbackStrategy 中动态构建精简版 OutlineSchema（将 List[ProtocolSpec] 替换为 List[str]）先获取全部条目唯一标识，再按 chunk_size=3 并发通过 primary_model.astream 剥离 response_format 拉取分片，最后用 try_heal_structured_output 解析并组装回原始 Pydantic 模型。（核心收益：业务层调用方零改动，单次响应体积缩小 70% 以上，彻底规避网关校验拦截与长连接超时）。

---

### Q_NEW：为什么在上下文窗口控熵中间件中，使用 UTF-8 字节数（bytes）作为阈值标尺比 Token 计数更合理？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：在长程多智能体执行过程中，为了防上下文膨胀和 HTTP 400 报文截断，控熵阈值是应该基于模型词表的 `token` 计数，还是基于底层传输载荷的 UTF-8 `bytes`？
* **核心释义**：传输载荷字节锚定（Transport-Payload Byte Anchoring）是指在中间件网关防截断场景下，直接以序列化后的 UTF-8 字节大小作为控熵红线，而非依赖本地分词器估算逻辑 Token 数的架构决策。
* **核心答案**：在本系统的特定上下文（防网关 HTTP 400 `Unterminated string` 截断 + 中英文代码混合任务）下，UTF-8 `bytes` 是比 `token` 更精准、性能更高的选择。首先，400 截断的物理根因是反向代理或 JSON 解析器对 HTTP Request Body 字节长度的限制，字节数与传输载荷呈 1:1 线性对应，且天然覆盖 JSON 转义字符膨胀；其次，中英文混合下简易 Token 估算误差可达 2~3 倍，而引入 `tiktoken` 在多路 worker 并发时每次 `awrap_model_call` 全量分词会造成显著 CPU 阻塞，`len(s.encode("utf-8"))` 为 C 底层 O(1) 操作几乎零开销；最后，32KB 字节阈值换算约 8K~12K Tokens，远低于现代模型 128K+ 的窗口上限，天然把 Token 溢出也一并兜住了。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在每次 `awrap_model_call` 中使用简易 `len(text) // 4` 估算 Token 或同步调用 `tiktoken` 对上百条长消息全量分词。（死穴：中文/代码混合时估算严重失真导致网关字节超限触发 400 报错，或高并发下分词计算拖慢模型请求链路）。
  * ✅ **正例（Best Practice）**：在 `compaction.py` 的 `estimate_message_bytes` 中直接累加 `len(text.encode("utf-8"))` 与 `tool_calls` JSON 序列化字节数，配合 `max_context_bytes=32768` 进行控熵剪切，并仅通过提示词约束单轮 `write_file` 控制在 16KB 以内。（核心收益：O(1) 零依赖高性能计算，将 HTTP 400 报错从 5 次降至 0 次）。

---
### Q_NEW：在构建可演进的日志故障分诊系统时，如何划分“同步确定性内核”与“异步自演进闭环”的物理边界以防止领域包污染？
* **归属档案**：[[QA_01_Architecture_And_DIP]]（粗粒度）
* **核心疑惑**：日志分诊系统既需要毫秒级的确定性正则/图匹配，又需要在线 LLM 兜底和离线受控环境实战校验来自动扩充新故障大类，若把存储落盘、规划代理和沙盒执行逻辑全塞进分诊组件包中，会导致组件重度耦合主系统、丧失独立复用能力。
* **核心释义**：无状态内核与外部委托隔离（Stateless Core & External Delegation Isolation）是指将领域执行包设计为纯内存态、零外部业务依赖的确定性推理内核，并通过依赖倒置协议将存储落盘与重型离线验证任务委托给宿主系统的架构原则。
* **核心答案**：采用三层物理隔离架构：1）`components/incident_triage/` 保持彻底无状态（Stateless）与物理零耦合，不硬编码任何具体 `problem_type` 枚举，仅接收外部注入的只读词典并执行形式化校验与匹配；2）宿主数据目录 `corpora/` 实行读写物理隔离，`10_inbox/` 作为所有新故障类型的唯一演进入口，`20_wiki/` 作为聚合只读权威词典；3）通过 `TriageEvolutionBridgeProtocol` 将在线低置信提案落盘（生命周期 1）与离线问题驱动实战校验（生命周期 2）委托给宿主适配器与外部知识库引擎（`internal_knowledge`），使分诊内核零外部依赖即可闭环运行。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `components/incident_triage/` 内部直接 `import` 主系统的 `internal_knowledge` 或 `plan_solve_agent`，并在内核代码中硬编码故障类型列表与文件写入路径。（死穴：领域包与宿主系统紧耦合无法独立分发，且线上分诊主链路面临配置并发写冲突风险）。
  * ✅ **正例（Best Practice）**：在 `contracts.py` 中定义 `@runtime_checkable` 桥接协议 `TriageEvolutionBridgeProtocol`，外部未注入时插件自动 No-Op 无害跳过；离线实战校验由宿主适配器封装为 `PipelineEnvelope(problem=...)` 委托给外部知识库引擎执行。（核心收益：分诊包 100% 物理零耦合独立闭环，同时无缝复用主系统知识图谱的沉淀与晋升红利）。
* **压缩词**：
  * 问题描述：`领域包宿主耦合 (Host-Package Coupling)` 、 `在线读写状态污染 (Online Read-Write Contention)`
  * 核心答案：`无状态确定性内核 (Stateless Deterministic Core)` 、 `依赖倒置桥接协议 (DIP Bridge Protocol)` 、 `异步任务委托模式 (Async Task Delegation)`

---
