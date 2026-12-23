---
title: QA-03 细粒度：标准抽象、职责边界与设计模式
tags: [qa, design-patterns, template-method, composition, hydration]
stage: gold
---

# 细粒度：标准抽象、职责边界与设计模式

返回总纲：[[Internal_Knowledge_Architecture]]

### Q8：不可变贫血模型与模板方法模式（Template Method）的职责切分
* **核心疑惑**：数据模型应该采用贫血还是充血模型？数据实例究竟由谁生成，基类是否该提供核心业务方法的默认实现？
* **核心释义**：
  1. **贫血模型 + 不可变对象**：数据类（`ImmutableSchema`）只存数据和自校验规则，一旦创建就不能原地修改，更新只能靠生成新副本。
  2. **模板方法模式**：基类（`Base*`）把固定流程（拆信封 ➔ 调子类 ➔ 装回新信封）写死成模板，只留出核心推理步骤让子类去填空。
* **核心答案**：
  * **严格不可变贫血模型（`ImmutableSchema`）**：数据契约层只保留字段定义、结构不变式校验（`@model_validator`）、只读计算属性（`@property`）、纯函数状态跃迁（`advance_to_next_iteration()`）及无副作用渲染（`to_markdown()`），绝不包含 I/O 与策略推理。
  * **模板方法收口样板代码**：基类（`Base*`）负责信封拆箱校验、并发限流、不可变副本回写（`model_copy`）与回执封装；具体子类（如 `LLMKnowledgeApplicator`）负责核心推理并生成新实例。核心抽象方法保持 `@abstractmethod` 不写默认逻辑，遵循 **Fail-Fast（快速失败）** 原则防止静默错误。

### Q9：组合优于继承（Composition over Inheritance）与通用能力下沉
* **核心疑惑**：信息质量评估过滤（3.1 环节）是通用能力，抽离为全局工具放入根目录是否违背 DIP？组织阶段内部四步子步骤应该用基类钩子还是拆分为独立组件？
* **核心答案**：
  * **跨切面能力下沉**：在根目录 `protocols/evaluation.py` 定义逆变泛型协议 `QualityEvaluatorProtocol[ItemT_contra]`，知识库组件通过构造函数注入使用，完全不违背 DIP；具体业务子类（`InformationQualityEvaluator`）必须归属在高度相关的知识库业务组件目录下（包内聚原则）。
  * **微算子组合替代多层继承**：当组织阶段四步剥离外层模板控制后，拆分为独立的原子微算子组件（直接实现轻量级内部协议），由编排器（`KnowledgeOrganizer`）注入组合，彻底消除上帝类，支持“LLM 抽点建边 + 零延迟并查集图聚类”的混合算力装配。

### Q10：插件自动发现与多实现冲突仲裁策略
* **核心疑惑**：当统一注册中心扫描出同阶段的多个算子实现时，系统如何确定调用哪一个，还是全部调用？
* **核心答案**：在注册中心（`OrganizationPluginRegistry`）中按阶段特性实施双模式仲裁：
  * **单选激活模式（Exclusive Selection，适用于 3.1 评估 / 3.4 聚类）**：通过 `is_default=True` 指定默认胜出者，同时支持运行期传入配置名称动态切换（如测试环境切换为纯规则评估器）。
  * **并发累加模式（Fan-Out & Merge，适用于 3.2 提特征 / 3.3 建边）**：并发调度所有已启用算子，并基于确定性主键自动去重合并输出（保留高置信度结果）。

### Q11：完整契约注入与实体标识符水合（Entity Hydration）
* **核心疑惑**：检索环节仅返回知识 ID 列表，运用环节需要读取 Markdown 原文才能推理，应该传回调函数还是直接注入存储协议？
* **核心答案**：直接注入完整的 `KnowledgeStorageProtocol`（在协议中补充异步契约 `async def load_contents(artifact_ids: List[str]) -> str`）。向内依赖协议完全符合 DIP，且原生支持 `async/await` 异步非阻塞加载，语义远比零散的同步 `Callable` 回调函数清晰健壮。

### Q12：依赖倒置（DIP）落地后的“二次修改反模式”排查与开闭原则（OCP）加固
* **核心疑惑**：系统已经通过 `protocols/` 实现了依赖倒置，为什么在扩展新领域关系、新数据源或新存储能力时，依然被迫回头修改已有的核心 Schema 或基类代码？
* **核心答案**：DIP 只能保证“高层不依赖低层实现”，若要实现真正的**开闭原则（新增能力不改旧代码）**，必须消除以下四类隐性反向耦合：
  1. **核心契约反向导入具体领域枚举（`Union` 膨胀反模式）**：
     * *反模式*：在核心文件 `relating_concepts.py` 中直接导入 `CodeRelationType` 并写死 `AnyRelationType = Union[GeneralRelationType, CodeRelationType]`。每新增一个业务域（如 CI 流水线领域），都必须回来修改核心契约。
     * *加固策略*：斩断核心目录对 `domain/` 子目录的任何 `import`。核心模型保持泛型 `Generic[RelTypeT]` 或接受泛化基类，具体领域枚举仅在最外层业务算子与装配层可见。
  2. **模板基类包揽子类实例化（构造函数锁死反模式）**：
     * *反模式*：在分发基类（如 `BaseKnowledgeAcquirer.acquire`）内部硬编码 `handler_cls(gap_router=self.gap_router)`。一旦新子类需要注入 `repo_root` 或 `http_client` 等新依赖，就必须回头修改基类源码。
     * *加固策略*：将“协议路由分发器”与“具体采集器”解耦，由装配中心（`app/container.py`）完成依赖注入并将**实例字典**传入分发器，彻底消除基类对子类 `__init__` 签名的假设。
  3. **跨切面增强直接修改原实现类（而非装饰/组合）**：
     * *反模式*：为 `LocalMarkdownStorage` 增加向量检索时，直接在其内部 `if/else` 侵入修改原有分词检索代码。
     * *加固策略*：保持原实现类只读封闭，通过继承重写钩子或组合封装为新的 `HybridVectorMarkdownStorage`，仅在组合根切换接线。
  4. **过度使用聚合 `__init__.py` 全量重导出（放大重构爆炸半径）**：
     * *反模式*：每一层包目录的 `__init__.py` 均无差别 `from .xxx import Yyy` 导出所有子模块。重构期修改任意一个叶子文件的类名，都会导致全库级联 `ImportError`。
     * *加固策略*：聚合导出仅限已定型的稳定公共接口；处于快速演进期的子域内部模块直接按完整路径精确导入（`from schemas.internal_knowledge.labeling import ...`）。
* **代码正反例对比**：
  * **❌ 反例 A（核心契约反向依赖具体领域枚举）**：
    ```python
    # schemas/internal_knowledge/relating_concepts.py
    from schemas.internal_knowledge.domain.code_relation_type import CodeRelationType  # 核心层反向导入业务域！
    AnyRelationType = Union[GeneralRelationType, CodeRelationType]  # 每次加 CI 领域或新业务域，都必须回来改这行
    ```
  * **✅ 正例 A（核心契约泛型化，具体枚举留给外层注入）**：
    ```python
    # schemas/internal_knowledge/relating_concepts.py（零 domain 导入，永不因业务扩展而修改）
    RelTypeT = TypeVar("RelTypeT", bound=DocumentedEnum)
    class RelatingConcepts(ImmutableSchema, Generic[RelTypeT]):
        relationship_type: RelTypeT

    # 业务侧使用时再绑定具体枚举（核心文件零改动）：
    ci_edge = RelatingConcepts[CIRelationType](relationship_type=CIRelationType.BLOCKS, ...)
    ```
  * **❌ 反例 B（分发基类写死子类构造函数）**：
    ```python
    # components/internal_knowledge/acquisition/base_acquirer.py
    handlers_cache[uri.scheme] = handler_cls(gap_router=self.gap_router)  # 锁死子类只能接收 gap_router！
    # 一旦新写 GitRepoAcquirer(repo_root=...)，必须回头修改基类源码
    ```
  * **✅ 正例 B（装配层注入实例字典，分发器只管路由）**：
    ```python
    # 分发器只接收已装配好的实例映射（新增任何带复杂依赖的采集器，分发器零修改）
    class CompositeKnowledgeAcquirer(KnowledgeAcquisitionProtocol):
        def __init__(self, handlers: dict[SourceScheme, SingleSourceAcquirerProtocol]):
            self._handlers = handlers

        async def acquire(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
            for uri in envelope.source_locators:
                handler = self._handlers[uri.scheme]  # 直接使用外部注入的实例
                ...
    ```


### Q_13：如何消除异常标准化映射器中的 if isinstance 硬编码与业务枚举耦合，实现开闭原则？

• 归属档案：[[QA_03_Patterns_And_Contracts]]（细粒度）
• 核心疑惑：异常标准化映射器（Mapper）需要同时处理自研业务异常与各类第三方 SDK 异常（如 openai、httpx、pydantic），如何避免每次接入新 SDK 或新增错误类型时都去修改 Mapper 源码和中心化枚举？
• 核心释义：协议自省（Protocol Introspection）结合声明式规则注册表，是指利用 @runtime_checkable 协议让领域异常携带纯原语路由键自描述，同时让第三方异常通过外部只读数据规格（Spec）动态注册到零三方依赖的映射器中。
• 核心答案：核心策略是“协议自省直通 + 声明式 Spec 注册 + 删除封闭枚举”。保留纯原语契约 ClassifiableErrorProtocol（定义 error_code、user_friendly_hint 和 to_failure_metadata()），删除中心化的 FailureCategory 枚举并统一改用点分命名空间字符串（如 model.rate_limited、intent.low_confidence）。自研基类 AgentBusinessError 实现该协议后自动直通；第三方异常则通过纯标准库的 ExceptionMappingSpec 声明在 infra/default_exception_specs.py 中，由 RegistryExceptionMapper.register_specs() 无副作用注册。若不这样做，底层映射器将反向依赖所有三方库且每次扩展都必须修改核心代码。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：在 DefaultExceptionMapper._classify_and_format 中堆砌 if isinstance(curr, httpx.TimeoutException): return FailureCategory.MODEL_SERVICE_UNAVAILABLE, ...，并在装配层通过 setattr(exc, "_injected_hint", ...) 动态篡改第三方异常实例。死穴所在：违反开闭原则，映射器强耦合第三方库与中心枚举，且 setattr 遇到带 __slots__ 的异常类会直接抛出 AttributeError。
	• ✅ 正例（Best Practice）：AgentBusinessError 实现 ClassifiableErrorProtocol 返回点分错误码；RegistryExceptionMapper 仅依赖标准库与协议，通过 register_spec(ExceptionMappingSpec(...)) 将匹配结果封装为只读内部载体 _MatchResult 提取元数据与提示语。核心收益：映射器代码永久冻结且零三方库依赖，新增业务异常只需继承基类直接 raise，新增三方异常只需在 DEFAULT_EXCEPTION_SPECS 追加一条不可变配置。


### Q_14：为什么业务异常与配置规则在跨模块传递时，必须统一元数据契约键名并避免多套分类双轨制？

• 归属档案：[[QA_03_Patterns_And_Contracts]]（细粒度）
• 核心疑惑：在异常捕获（AgentBusinessError / ExceptionMappingSpec）、标准化映射（RegistryExceptionMapper）与下游降级恢复（CompositeRecoveryManager）的跨层流转中，为什么字段键名不统一（如 user_hint vs user_friendly_hint）以及保留旧枚举双轨制会导致反复修改多处代码与静默降级失效？
• 核心释义：契约单一规范化（Canonical Contract）是指跨组件传递的半结构化字典（如 FailureContext.metadata）与状态字段（如 category），必须在协议定义阶段就锁定唯一的命名与类型规范，上下游所有生产者与消费者严格对齐同一套命名。
• 核心答案：必须做到“协议字段名全链路唯一对齐”与“彻底废除旧分类体系”。在本次重构中，上游业务异常与配置表使用了 user_hint 作为字段名，映射器写入元数据字典时使用了 user_friendly_hint，而下游恢复管理器却去读取 metadata.get("user_hint")，导致业务异常自带的友好引导话术在运行时静默丢失、退化为冷冰冰的系统默认报错；同时，若不彻底清除旧的 FailureCategory 枚举（下划线命名），上游产出点分字符串 model.rate_limited 而旧节点仍访问 .category.value，就会引发运行时 AttributeError。因此，重构数据契约时必须执行全链路端到端键名核对与旧枚举全局清零。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：RegistryExceptionMapper._build_metadata 写入 meta["user_friendly_hint"] = matched.user_hint，而 CompositeRecoveryManager.handle_failure 读取 context.metadata.get("user_hint")；同时部分节点残留 failure_ctx.category.value 访问已降级为 str 的分类字段。死穴所在：字典键名错位不会在编译期报错，而是导致运行时降级话术静默失效；枚举残留属性访问则会在异常路径触发二次崩溃。
	• ✅ 正例（Best Practice）：以 ClassifiableErrorProtocol 的属性名 user_friendly_hint 为全链路唯一标准键名，统一写入与读取 context.metadata["user_friendly_hint"]；删除 FailureCategory 枚举并在全图节点统一使用纯字符串 failure_ctx.category 点分路由键。核心收益：消除跨层字典取值的静默空值隐患与双轨制来回返工，确保业务异常的定制化提示语 100% 透传至终端用户。

### Q_14：什么是装饰器洋葱模型（Onion Model），以及多切面嵌套顺序反了会引发什么架构灾难？

• 归属档案：[[QA_03_Patterns_And_Contracts]]（细粒度）
• 核心疑惑：在为大模型客户端同时挂载“本地正则清洗切面（LocalJsonHealerMiddleware）”与“异构灾备切换切面（ModelFailoverMiddleware）”时，为什么必须严格规定谁在里层、谁在外层，包反了会导致什么严重后果？
• 核心释义：洋葱模型（Onion Model / Decorator Chain）是指多个实现同一协议的中间件层层包裹核心对象；请求从最外层逐层穿透至最内层核心执行，而返回值或异常则从最内层逐层向外冒泡经过各层拦截处理，形如剥洋葱。
• 核心答案：必须遵循“低成本就地修复在最内层，高成本跨网关切换在最外层”的嵌套顺序。具体在当前架构中，必须采用 ModelFailoverMiddleware(外层) -> LocalJsonHealerMiddleware(内层) -> HybridLangChainAdapter(核心) 的嵌套结构。原因有二：其一，当主模型 GLM-V5.1 仅因输出了 <think> 标签或 Markdown 代码块报错时，内层的 LocalJsonHealerMiddleware 会在毫秒级就地清洗并返回合法对象，外层的 ModelFailoverMiddleware 根本不会感知到异常，从而避免白白浪费 Token 切换到备用模型 DeepSeek；其二，当主模型真正挂掉（如 429 限流）触发外层切换至 DeepSeek 时，如果 DeepSeek 本身也包裹了内层 LocalJsonHealerMiddleware，则备用模型的输出同样自动享有零成本本地清洗能力。若内外层包反，轻微格式污染就会直接触发昂贵的异构模型重跑。
• 真实正反例对比：
	• ❌ 反例（Anti-Pattern）：在 /app/llm_factory.py 中写成 LocalJsonHealerMiddleware(ModelFailoverMiddleware(primary=raw_intent, backup=raw_recovery))（清洗切面在外，灾备切面在内，且灾备模型未包清洗切面）。死穴所在：当主模型输出带 Markdown 代码块的合法 JSON 时，内层 HybridLangChainAdapter 抛出 StructuredOutputError 会直接被中层的 ModelFailoverMiddleware 拦截并立刻重跑备用模型，导致外层的零成本本地正则清洗形同虚设，白白浪费备用模型额度和响应时间。
	• ✅ 正例（Best Practice）：在 build_llm_adapter 中先为每个单角色基础适配器包裹内层清洗切面 LocalJsonHealerMiddleware(raw_adapter)，再在 build_adapter_pool 中用外层 ModelFailoverMiddleware(primary=intent_healed, backup=recovery_healed) 进行组合。核心收益：轻微格式污染在内层毫秒级零成本消化；真正网络/限流故障由外层透明切换备用模型，且备用模型输出同样受内层清洗保护。

### Q_15：为什么应摒弃 `ABC` 抽象基类与 `ClassVar` 全局注册表，改用“零继承组合引擎 + 实例级注册表”？

* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：在构建两级质量评估器（`BaseQualityEvaluator`）或协议采集器（`BaseKnowledgeAcquirer`）时，使用 `ABC` 抽象基类配合 `ClassVar` 类级别注册表和 `__init_subclass__` 隔离，为什么不如“组合式通用引擎 + 实例级注册”简洁健壮？
* **核心释义**：**组合式泛化引擎（Composable Generic Engine）**是指将通用执行骨架（如“前置长度过滤 -> L1 规则快筛 -> L2 语义打分 -> 边界钳制”）封装为不依赖继承的独立类，直接实现 `Protocol`，并通过构造函数接收纯函数回调（Callable）与实例级策略字典。
* **核心答案**：必须遵循**“组合优于继承（Composition over Inheritance）”**与**“消除隐式类状态”**原则。基于 `ABC` 的模板方法模式强迫业务类继承特定基类并重写多个受保护钩子（`_extract_text`、`_resolve_routing_key`），不仅增加了继承层级负担，且将策略注册表放在 `ClassVar` 上会引入模块导入顺序副作用，导致同一进程内无法实例化规则集不同的多个评估器或采集器（如“严格模式”与“宽松模式”）。改用 `TwoStageQualityEvaluator` 与 `CompositeKnowledgeAcquirer` 后，业务组件只需直接实现 `Protocol` 并组合通用引擎，规则注册完全收敛在实例的 `self._rules` 中。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：定义 `class BaseQualityEvaluator(ABC, QualityEvaluatorProtocol[ItemT])`，内部使用 `_heuristic_registry: ClassVar` 和 `__init_subclass__` 隔离字典，业务类 `InformationQualityEvaluator` 必须继承该基类并用 `@InformationQualityEvaluator.register_heuristic(...)` 挂载规则。**死穴所在**：引入不必要的继承耦合与元类/子类化魔法，无法在运行时隔离构建不同规则配置的同类型实例，且单元测试容易受全局类状态残留污染。
  * ✅ **正例（Best Practice）**：封装零继承的 `TwoStageQualityEvaluator[ItemT]`，在 `__init__` 中接收 `semantic_scorer`、`text_extractor`、`routing_key_resolver` 和实例级 `heuristic_rules` 字典；`InformationQualityEvaluator` 直接实现 `QualityEvaluatorProtocol[Information]` 并内部组合 `self._engine = TwoStageQualityEvaluator(...)`。**核心收益**：全项目彻底告别 `ABC` 继承，快筛规则退化为纯粹无状态函数，实例间 100% 隔离且极易单元测试。

### Q_16：在 Pydantic 数据契约中，何时应保留封闭枚举，何时应改用泛型枚举（`Generic[EnumT]`）或纯原语 `str`？

* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：面对系统中不同的分类字段（如状态机结果 `ResolutionOutcome`、图谱关系类型 `RelatingConcepts.relationship_type`、错误路由键 `FailureContext.category`），如何判断哪种字段该用封闭枚举，哪种该用泛型枚举或纯字符串？
* **核心释义**：**分类契约三层选型法**：根据分类集合的**变更频率**与**约束强度**，在“封闭枚举（Closed Enum）”、“泛型枚举（Generic Enum）”与“纯原语字符串（Primitive `str`）”之间做精准匹配。
* **核心答案**：遵循以下三条边界判定铁律：
  1. **系统架构拓扑或有限状态机边界（极低变更频率）→ 保留封闭枚举**：如 `TargetDomain`（`knowledge` / `execution`）和 `ResolutionOutcome`（`PENDING` / `SUCCESS` / `PARTIAL` / `FAILURE`），直接决定主控图拓扑边与闭环控制流，必须用封闭枚举实现启动期 Fail-Fast 防呆。
  2. **需要 LLM 结构化输出强约束，但不同业务域需扩展专属词表 → 使用泛型枚举 `Generic[EnumT]`**：如 `RelatingConcepts[RelTypeT]`，核心层提供通用关系枚举，特定领域通过 `RelatingConcepts[CodeRelationType]` 注入专属枚举，兼顾强类型校验、提示词自省与开闭原则。
  3. **跨层横向扩展的业务路由标签（高频新增）→ 使用纯原语 `str`**：如 `FailureContext.category`（点分命名空间 `model.rate_limited`）和 `FallbackPlan.trigger`，避免中心化枚举成为所有模块修改的瓶颈。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：将高频新增的异常分类定义为封闭枚举 `FailureCategory`，导致每次新增业务异常都要修改 `schemas/recovery.py`；或者在图谱边模型中硬编码单一枚举，导致代码库域无法扩展专属代码依赖关系类型。**死穴所在**：前者引发频繁修改中心契约文件的耦合痛苦；后者限制了领域模型的横向复用能力。
  * ✅ **正例（Best Practice）**：状态机状态（`ResolutionOutcome`）与顶层架构域（`TargetDomain`）保留 `DocumentedEnum` 封闭枚举；图谱关系（`RelatingConcepts[RelTypeT]`）使用受 `DocumentedEnum` 约束的 `TypeVar` 实现泛型扩展；错误分类（`category`）使用纯原语点分 `str`。**核心收益**：在需要严格防呆的边界享受强类型保护，在需要横向扩展的业务点享受零修改自由度。

### Q_17：为什么在存储检索（1-Hop GraphRAG 邻域扩展）和跨层物化落盘时，必须严格校验生命周期可见性与数据结构字段契约？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：为什么 `LocalMarkdownStorage` 在检索时把命中卡片底部的双链 ID 直接加入召回列表，却在加载正文时静默丢失？以及为什么 3.2 阶段提炼的 `rich_semantics` 在落盘时退化成了默认占位文本？
* **核心答案**：跨层协同必须严守**双向契约一致性**：
  1. **生命周期可见性一致**：生产环境检索通常配置 `allowed_retrieval_stages=(GOLD, RELEASE)`，当主节点已晋升至 `release/` 而其引用的原始切片仍在 `debug/` 时，1-Hop 邻域扩展必须先校验 `linked_id in accessible_ids`，否则不可见节点会挤占 `top_k` 名额且水合正文为空。
  2. **跨阶段模型字段契约一致**：生产方与消费方必须共享公开字段名（如 `Labeling.rich_semantics` 与 `Ontology.complex_id`），消费方在合并多切片同 ID 实体时（`_prepare_items`）应做集合并集聚合，而非简单丢弃后续实例的语义补充。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. 邻域扩展不校验目标节点是否在允许的生命周期目录内
    for linked_id in bottom_links.get("溯源切片", [])[:2]:
        if linked_id not in final_ids and len(final_ids) < self.top_k:
            final_ids.append(linked_id)

    # 2. LabelingArtifactWriter 读取不存在的私有属性，且去重时丢弃后续切片语义
    sem = getattr(item, "_rich_semantics", {}) or {}
    ```
    *死穴所在*：未晋升的 `debug` 切片挤占 `top_k` 召回配额却读不出内容；`_rich_semantics` 拼写失配导致大模型提炼的 `core_definition` 和 `trigger_criteria` 全部丢失。
  * ✅ **正例（Best Practice）**：
    ```python
    # 1. 仅纳入当前 allowed_retrieval_stages 扫描范围内真实存在的关联节点
    if linked_id in accessible_ids and linked_id not in final_ids and len(final_ids) < self.top_k:
        final_ids.append(linked_id)

    # 2. 兼容读取 rich_semantics 并在 _prepare_items 中聚合多切片 trigger_criteria 与 boundaries
    sem = getattr(lbl, "rich_semantics", None) or getattr(lbl, "_rich_semantics", None) or {}
    ```
    *核心收益*：杜绝检索配额浪费与上下文空洞，保证多切片同名概念的业务判据完整沉淀到 L2 知识卡片中。

### Q_18：一个高内聚业务组件的顶层 `__init__.py` 是否应该只暴露 Protocol 协议，还是同时暴露入口工厂与传输载体？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：既然对外要遵循依赖倒置（DIP），那么 `components/internal_knowledge/__init__.py` 是不是应该只暴露 `InternalKnowledgeEngineProtocol` 纯协议，或者只暴露一个纯函数？
* **核心释义**：**组件对外门面（Component Facade）**是指组件向外部调用方公开的最小可用 API 集合，外部调用方严禁绕过 `__init__.py` 深层导入组件内部子模块。
* **核心答案**：不能只暴露协议（否则调用方拿不到构造实例的入口和入参模型），也不能只暴露无状态纯函数（纯函数无法持有存储连接池、信号量与 `mtime` 缓存索引）。最标准的对外门面应通过 `__init__.py` 的 `__all__` 精准暴露**“对外三件套”**：① **类型契约**（`InternalKnowledgeEngineProtocol`）；② **组装入口函数**（`create_default_knowledge_engine`）；③ **核心交互载体与业务异常**（`PipelineEnvelope`、`ResolveProblem`、`SourceURI`、`KnowledgePipelineError`），而将内部所有具体实现类（如 `KnowledgeOrganizer`、`LocalMarkdownStorage`）隐藏在子包中。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. 上层调用方直接深层耦合内部文件物理路径
    from components.internal_knowledge.internal_knowledge_engine import InternalKnowledgeEngine
    from components.internal_knowledge.acquisition.composite_acquirer import CompositeKnowledgeAcquirer

    # 2. 或者 __init__.py 只导出 Protocol，导致调用方无法实例化引擎
    __all__ = ["InternalKnowledgeEngineProtocol"]
    ```
    *死穴所在*：一旦内部重命名 `internal_knowledge_engine.py` 为 `engine.py`，上层全线报 `ImportError`；仅导出 Protocol 则导致调用方无从下手。
  * ✅ **正例（Best Practice）**：
    ```python
    # components/internal_knowledge/__init__.py 统一门面收口
    from .factory import create_default_knowledge_engine
    from protocols.internal_knowledge import InternalKnowledgeEngineProtocol
    from schemas.internal_knowledge.pipeline_envelope import PipelineEnvelope
    from schemas.internal_knowledge.resolve_problem import ResolveProblem, ResolutionOutcome
    from schemas.internal_knowledge.source_uri import SourceURI, SourceScheme
    from infra.exceptions import KnowledgePipelineError

    __all__ = [
        "create_default_knowledge_engine",
        "InternalKnowledgeEngineProtocol",
        "PipelineEnvelope",
        "ResolveProblem",
        "ResolutionOutcome",
        "SourceURI",
        "SourceScheme",
        "KnowledgePipelineError",
    ]
    ```
    *核心收益*：外部调用方只需一行 `from components.internal_knowledge import ...` 即可完成全链路接入，内部文件结构重构对外部 100% 透明。

### Q_19：为什么组件内聚业务异常无需继承基础设施基类，以及 `RegistryExceptionMapper` 的异常链遍历机制对异常转译有何启示？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：既然底层定义了 `AgentBusinessError`，组件内部的 `KnowledgePipelineError` 是否必须继承它？在组件内部使用 `raise ... from exc` 转译异常时，又该如何避免遮蔽底层模型的恢复策略？
* **核心释义**：
  * **自描述异常直通**：`RegistryExceptionMapper` 在匹配异常链时，优先检查是否实现结构化鸭子类型协议（`error_code`、`user_friendly_hint`、`to_failure_metadata()`），不强制依赖特定继承树。
  * **异常链外向内匹配**：遍历 `__cause__` / `__context__` 时采取“自外向内”原则，**最先命中的规则直接胜出**。
* **核心答案**：
  1. **零继承解耦**：组件异常可直接继承原生 `Exception` 并实现上述鸭子类型成员，即可被 `RegistryExceptionMapper` 识别，无需反向依赖底层基类。
  2. **异常链遮蔽规避**：由于外层异常会优先短路匹配，若在组件内用 `raise ... from exc` 包装底层异常，会导致内层的限流或超时异常（如 429/504）无法触发模型恢复分支。因此，需模型自愈的底层异常严禁转译包装；仅在业务语义阻断时才允许抛出业务异常。
* **正反例总结**：
  * **反例**：强制继承跨层基类，并在单次 LLM 调用前置逻辑中使用 `raise ... from exc` 转译异常，导致外层协议直接遮蔽内层的 `RateLimitError`，使重试机制失效。
  * **正例**：组件内部异常零继承、仅靠鸭子类型实现协议；对于原生模型/网络异常直接透传占链头，仅在纯业务规则不满足时才抛出 `KnowledgePipelineError`，兼顾自包含与精准恢复。

### Q_20：为什么只读问答链路调用 `engine.fast_retrieve(envelope)` 后，下游拿到的 `rag_context` 只有干巴巴的卡片 ID 列表而没有正文？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：`storage.retrieve(envelope)` 执行成功并召回了 8 条知识 ID，但下游执行节点收到的背景资料却是 `"ont_xxx\n\n---\n\nlbl_yyy"`，完全没有知识内容。
* **核心答案**：`storage.retrieve(envelope)` 的职责边界是**“检索索引并返回排序后的知识 ID 列表填充 `resolution.resolutions`”**，它刻意不做磁盘正文水合（以支持上层做 ID 级去重或重排）。但在 `InternalKnowledgeEngine.fast_retrieve` 对外暴露的只读检索门面中，如果直接 `return await self.storage.retrieve(envelope)` 而不调用 `storage.load_contents(res.resolutions)` 水合正文写回 `resultant_situation`，出站封包器（`_pack_retrieval_to_state`）就会把字符串 ID 当成正文拼装进上下文。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    class InternalKnowledgeEngine(InternalKnowledgeEngineProtocol):
        async def fast_retrieve(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
            return await self.storage.retrieve(envelope)  # resolutions 里只有 ["ont_xxx", "lbl_yyy"]！
    ```
    *死穴所在*：下游 `executor` 看到一堆无意义的哈希 ID，根本不知道知识库里写了什么规则，导致基于知识库的问答退化为盲猜。
  * ✅ **正例（Best Practice）**：
    ```python
    class InternalKnowledgeEngine(InternalKnowledgeEngineProtocol):
        async def fast_retrieve(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
            retrieved_env = await self.storage.retrieve(envelope)
            res = retrieved_env.problem_resolution
            if res and res.resolutions and not res.resultant_situation:
                hydrated = await self.storage.load_contents(res.resolutions)
                if hydrated.strip():
                    updated_res = res.model_copy(update={"resultant_situation": hydrated})
                    return retrieved_env.model_copy(update={"problem_resolution": updated_res})
            return retrieved_env
    ```
    *核心收益*：保持 `storage.retrieve` 与 `storage.load_contents` 底层职责分离的同时，确保上层只读检索门面直接交付完整的 Markdown 知识正文。

### Q_21：为什么 L1 原始切片视图（`InformationArtifact`）不能硬编码编程语言后缀列表来加代码围栏，而应该由采集器通过元数据或协议驱动？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：在渲染 `.sh` 或 `.py` 文件切片为 Markdown 时，如果直接把 `# 注释` 输出在普通正文里，会被 Markdown 解析器误渲染成一级标题（`<h1>`）；但如果直接在 `InformationArtifact` 里写死 `_CODE_FENCE_EXTS = {"sh", "py", "ts", ...}`，又会造成什么架构问题？
* **核心释义**：**元数据驱动视图渲染（Metadata-Driven View Rendering）**是指由最懂源文件格式的“采集处理器（Producer）”在采集期声明渲染提示（如 `metadata["fence_lang"]`），而“视图层（Consumer）”只认通用结构协议，严禁反向枚举具体业务语言列表。
* **核心答案**：`InformationArtifact` 属于领域无关的核心物化视图层。一旦在其中硬编码语言后缀集合，就会导致**领域特化向核心 Schema 倒灌**——未来每新增一种文件格式（如 GLSL Shader、Dockerfile、SQL），都必须回来修改核心视图代码，违反开闭原则（OCP）。正确的做法是让视图层仅识别 `SourceScheme.REPO` 通用后缀或上游透传的渲染提示，彻底隔离语言细节与排版逻辑。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # components/internal_knowledge/schemas/artifacts/info_artifact.py
    _CODE_FENCE_EXTS = {"sh", "bash", "py", "ts", "go", "java", "sql", ...}  # 随语言扩展不断膨胀
    def _resolve_code_fence_lang(self) -> Optional[str]:
        return suffix if suffix in _CODE_FENCE_EXTS else None
    ```
    *死穴所在*：核心物化视图沦为编程语言后缀大杂烩，每支持一种新文件类型都要修改 `schemas/` 层源码。
  * ✅ **正例（Best Practice）**：
    ```python
    # 视图层保持零语言特化，仅识别通用 REPO 协议后缀或采集器传入的元数据提示
    def _resolve_code_fence_lang(self) -> Optional[str]:
        meta = getattr(self.core, "metadata", None)
        if isinstance(meta, dict) and isinstance(meta.get("fence_lang"), str):
            return meta["fence_lang"].strip().lower()
        uri = self.core.source
        if not uri or uri.scheme != SourceScheme.REPO:
            return None
        suffix = Path(uri.subpath or uri.location).suffix.lstrip(".").lower()
        return suffix if suffix.isalnum() else ""
    ```
    *核心收益*：`schemas/` 核心视图层永远冻结稳定，“谁解析、谁声明格式”，新增任意领域采集器对视图层 100% 零侵入。

---

### Q_22：为什么垂直领域子 Agent（如 `ProceduralArtAgent`）必须收敛为“上下文消费 ➔ 领域 DSL 编译 ➔ 确定性引擎执行”三段式 SOP，且严禁在顶层 `AgentProtocol` 中体现这些步骤或过早抽取通用基类？

- **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度：标准抽象基类、设计模式、数据契约边界、接口签名与职责切分）
- **核心疑惑**：当多个垂直领域子 Agent 都需要“查知识、调大模型转结构化参数、执行 Python 脚本”时，是否应该把这三步写进顶层 `AgentProtocol`、或者立刻抽取一个 `BaseDomainWorkerAgent` 基类、甚至让子 Agent 自己做多步规划与重试检视？
- **核心释义**：**垂直领域原子执行器标准作业模型（Domain Worker SOP）**是指原子执行节点（`plannable=True`）严格剥离宏观任务拆解与重规划循环，专注于将抽象自然语言请求确定性编译为强类型领域契约（DSL）并交由纯代码引擎落地执行的内部实现范式。
- **核心答案**：
  1. **宏观编排与原子执行分离**：上层 `PlanAndSolveAgent` 与 `CatalogRouter` 已承担 DAG 任务拆解、异常 `replan` 重规划与前置检索。若子 Agent 内部再内置规划与检视循环，会导致上下层职责重叠与套娃死循环。
  2. **接口隔离原则（ISP）与 YAGNI 原则**：`AgentProtocol` 是面向路由与网关的外部调度契约，`GeneralChatAgent`（纯对话）和 `PlanAndSolveAgent`（DAG 编排）根本不需要 DSL 编译与引擎执行，因此绝不能把三段式泄漏进 `AgentProtocol`；同时在仅有 1~2 个垂直 Agent 时应坚持“零继承、直接实现协议”，等积累到 3 个以上同构 Agent 出现明显样板重复时再抽可选基类。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：
    ```python
    # 反例1：把内部三段式步骤写进顶层外部协议（违背接口隔离原则）
    class AgentProtocol(Protocol):
        async def compile_dsl(self, ctx: RouteContext) -> Any: ...  # GeneralChatAgent 被迫实现无用方法
        async def execute_engine(self, dsl: Any) -> str: ...

    # 反例2：垂直子 Agent 忽略 context.rag_context 且自己内置重规划循环
    class ProceduralArtAgent(AgentProtocol):
        async def run(self, context: RouteContext, decision: RouteDecision):
            plan = await self._planner.create_plan(...)  # 与上层 PlanAndSolveAgent 职责冲突
    ```
    *死穴*：顶层协议被垂直领域细节污染，非执行类 Agent 无法干净实现；子 Agent 重复检索并自带规划循环会造成 Token 浪费与控制流冲突。
  - ✅ **正例（Best Practice）**：
    ```python
    # AgentProtocol 保持极简外部契约（agent_id / run / stream）
    # ProceduralArtAgent 零继承实现三段式 SOP：
    class ProceduralArtAgent(AgentProtocol):
        async def _execute_with_stream(self, context: RouteContext, decision: RouteDecision):
            # 1. 上下文消费优先，仅缺省时轻量兜底检索
            aesthetic_ctx = context.rag_context or await self._fallback_retrieve()
            # 2. 强类型领域 DSL 编译（私有 Schema 就近内聚在当前文件）
            recipe = await self._llm.generate_structured(messages, _ProceduralPaintingRecipe)
            # 3. 确定性引擎执行（CPU 密集型计算卸载至线程池，严禁阻塞事件循环）
            saved_path = await asyncio.to_thread(_sync_render_painting, recipe, output_path, self._canvas_size)
    ```
    *核心收益*：顶层协议纯净稳定；垂直 Agent 职责单一、零继承无包袱，CPU 渲染完全不阻塞 Uvicorn 异步主循环。

---

### Q_NEW_3：为什么要在中间件层（`AgentMiddleware`）通过环绕拦截实现推理心跳与工具遥测，而不是侵入业务 Agent 或工具实现？

- **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度：环绕增强模式与切面职责切分）
- **核心疑惑**：DeepAgent 内部包含数十轮模型推理（`ModelRequest`）与工具调用（`ToolCallRequest`），如果在每个自定义 `BaseTool` 或各个 `BaseDeepToolAgent` 子类中手写耗时统计与 SSE 状态推送，会导致日志代码散落且无法覆盖框架原生工具（如 `read_file`、`task`）。
- **核心释义**：**中间件环绕增强模式（Around-Advice Middleware Pattern）**是指在统一的执行链拦截器中包裹模型调用（`awrap_model_call`）与工具调用（`awrap_tool_call`），在不修改业务与工具代码的前提下统一织入横切关注点。
- **核心答案**：必须将“轮次心跳计数（`_round_counter`）”与“工具入参/耗时/结果预览遥测”下沉到 `DeepAgentGuardMiddleware` 的 `awrap_model_call` 和 `awrap_tool_call` 钩子中，并在 `abefore_agent` 中重置计数器。若不采用切面统一拦截，原生内置工具（`ls`、`glob`、`task`）将完全处于遥测盲区，且上下文消息膨胀（`messages=N`）无法在推理前被实时预警。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：在 `SkillExecutorAgent` 或自定义 `ToolProvider` 内部手动调用 `logger.info` 和 `emit_component_status` 记录单次工具执行。**死穴所在**：横切逻辑与业务逻辑强耦合，且对 DeepAgents 原生注入的 `task` 子智能体派发、`read_file` 等工具完全失效，造成前端遥测断档。
  - ✅ **正例（Best Practice）**：在 `DeepAgentGuardMiddleware` 中统一实现 `abefore_agent`（重置 `_round_counter = 0`）、`awrap_model_call`（打印 `LLM Round #N (messages=M)` 并推送 `phase="llm_thinking"`）以及 `awrap_tool_call`（记录 `time.perf_counter()` 毫秒级耗时并推送 `tool_running` / `tool_done`）。**核心收益**：所有原生工具、MCP 工具与自定义脚本天然获得一致的全透明可观测性，业务执行器保持零遥测代码污染。
---

### Q_NEW：外部执行框架（DeepAgents）的同步实例化、中间件洋葱链与底层异常如何无损桥接到平台现有契约？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：`app/container.py` 的插件注册是同步构造函数，传入的是包裹了多层中间件的 `HybridLangChainAdapter`（而非裸 `BaseChatModel`），且内部执行进度与异常必须复用现有 SSE 队列与 `FailureContext` 规范。
* **核心释义**：**适配器 + 桥接中间件模式（Adapter + Bridge Middleware）**——通过 `DeepAgentWorkerRunner` 延迟异步编译（Lazy Compile）适配同步构造契约，并通过实现 `AgentMiddleware` 的 `DeepAgentGuardMiddleware` 将平台切面无缝织入内部执行循环。
* **核心答案**：
  1. **同步包装 + 懒编译**：`DeepAgentWorkerRunner.__init__` 保持同步并调用 `extract_chat_models(llm_client)` 从 `ModelFailoverMiddleware -> LocalJsonHealerMiddleware -> HybridLangChainAdapter` 链条中自动解包主备 `BaseChatModel`；首次 `run()` 时再异步拉取工具并编译缓存 `CompiledStateGraph`。
  2. **四重护城河桥接（`DeepAgentGuardMiddleware`）**：
     * `abefore_agent`：调用 `InputSanitizationPipeline.asanitize` 清洗最新 `HumanMessage`；
     * `awrap_model_call`：输出轮次心跳日志，捕获 `DEFAULT_FAILOVER_EXCEPTIONS` 时通过 `request.override(model=backup_model)` 透明切换备模型；
     * `awrap_tool_call`：记录工具入参、耗时与结果摘要，同步调用 `emit_component_status` 推送至 SSE 队列（**严禁吞没 `GraphInterrupt` 审批信号**）；
     * `map_deepagent_exception`：严格调用 `RegistryExceptionMapper.__call__(exc, trace_id=..., failed_stage=...)` 生成不可变 `FailureContext` 并包装为 `DeepAgentExecutionError`。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：修改 `app/llm_factory.py` 强行返回裸 `BaseChatModel` 字典，在 `SkillExecutorAgent.__init__` 中同步阻塞调用 `asyncio.run(create_deep_agent(...))`，或在 `awrap_tool_call` 中用 `except Exception:` 捕获所有异常并统一转为 `AgentBusinessError`。
    * *死穴所在*：破坏现有结构化输出与容灾适配器；事件循环嵌套导致启动死锁；吞掉 `GraphInterrupt` 会导致高危工具的人工审批挂起机制彻底失效。
  * ✅ **正例（Best Practice）**：使用 `extract_chat_models` 无损解包主备模型，通过 `DeepAgentWorkerRunner.ensure_compiled()` 实现首次调用懒编译；在 `DeepAgentGuardMiddleware.awrap_tool_call` 中显式放行 `if type(exc).__name__ in ("GraphInterrupt", "Interrupt"): raise`，其余异常经 `map_deepagent_exception` 输出标准 `FailureContext`。
    * *核心收益*：零入侵兼容 `app/container.py` 同步依赖注入，内部每一轮思考与工具耗时全透明可视化，审批挂起与自愈恢复 100% 闭环。
---
### Q_NEW：在支持 LangGraph `interrupt()` 审批护栏的前提下，如何安全实现单轮多工具并发（`asyncio.gather`）？
归属档案：[[QA_03_Patterns_And_Contracts]]（细粒度）
核心疑惑：当大模型在同一轮回复中吐出多个 `tool_calls` 时，串行 `await ainvoke` 会导致 I/O 耗时成倍叠加；但若直接对所有 `tool_calls` 无脑执行 `asyncio.gather`，多个协程同时触发 LangGraph `interrupt()` 会在状态恢复（Resume）时引发索引错乱，该如何划分执行契约？
核心释义（可选）：**两阶段管线拆分（Validate-Then-Gather）** 指在并发执行异步 I/O 前，先通过顺序循环完成去重校验、权限检查与中断挂起，再将纯执行任务批量投递给事件循环。
核心答案：**将 `BaseToolCallingAgent._run_tool_loop` 拆分为“顺序前置校验 -> `asyncio.gather` 并发执行 -> 严格按原索引顺序回填 `ToolMessage`”三步契约。** 顺序前置阶段处理 `seen_calls` 去重与 `_check_approval_if_needed` 审批挂起，确保同一时刻最多只有一个工具触发 `interrupt()`；通过校验的无状态 I/O 任务统一收集后并发拉起，最后严格按原始 `tool_calls` 下标顺序组装 `AgentStep` 与 `ToolMessage`，保证对话历史消息序列完全确定性。
真实正反例对比：
- ❌ 反例（Anti-Pattern）：在 `BaseToolCallingAgent._run_tool_loop` 中直接写成 `results = await asyncio.gather(*[run_one(tc) for tc in tool_calls])`，将 `_check_approval_if_needed` 和 `seen_calls.add()` 混入并发协程内部。**死穴**：多高危工具并发触发 `interrupt()` 导致图状态恢复错乱，且 `seen_calls` 竞态失去同轮去重保护。
- ✅ 正例（Best Practice）：在 `BaseToolCallingAgent._run_tool_loop` 中先用 `for idx, tc in enumerate(tool_calls):` 顺序执行 `seen_calls` 拦截与 `_check_approval_if_needed`，将合法任务存入 `runnable_tasks`；再用 `await asyncio.gather(*(_invoke_single(t) for t in runnable_tasks))` 并发执行 `ainvoke`，最后按 `idx` 顺序回填 `messages.append(ToolMessage(...))`。**核心收益**：多工具 I/O 耗时从 $\sum T_i$ 降至 $\max(T_i)$，同时 100% 兼容 LangGraph 中断审批与消息顺序契约。

---

### Q_NEW：为支持 Skill 下用户自定义多语言脚本（`.py`/`.mts`/`.sh`），`ScriptToolFactory` 是否需要重构为横向注册模式？
归属档案：[[QA_03_Patterns_And_Contracts]]（细粒度）
核心疑惑：为了兼容技能目录下自定义的 `.py`、`.mts`、`.ts`、`.sh`、`.ps1` 等多种后缀脚本，是否应该将 `ScriptToolFactory` 重构为策略注册模式（Strategy Registry），以及纯适配器 `McpToolProvider` 是否需要引入 `StructuredTool`？
核心释义（可选）：**避免过度抽象（YAGNI）** 指在业务变体有限且外层已有统一插件目录（`ToolProviderCatalog`）的前提下，内部局部映射保持轻量配置，避免引入多层嵌套注册表。
核心答案：**不需要引入注册模式，保持 `ScriptToolFactory` 内部轻量扩展名白名单与命令前缀解析即可；同理，`McpToolProvider` 作为纯透传适配器不应冗余导入 `StructuredTool`。** 系统外层已经通过 `ToolProviderCatalog` 实现了插件自发现与依赖注入，脚本语言解释器映射属于有限枚举集合，在 `ScriptToolFactory._resolve_command_prefix` 中做跨平台命令解析（返回 `List[str]` 以兼容 `npx tsx`、`powershell -File` 等带子参数的解释器）即可完美闭环。
真实正反例对比：
- ❌ 反例（Anti-Pattern）：为 `.py`/`.mts`/`.sh` 单独设计一套 `ScriptRunnerRegistry` 注册中心，或仅将 `_resolve_executable` 返回单个字符串（如 `"bash"`）导致 Windows 下找不到 Git Bash 或无法传递 `powershell -NoProfile -File` 多段参数。**死穴**：架构过度设计增加维护成本，且单字符串解释器无法兼容带参数的运行时。
- ✅ 正例（Best Practice）：在 `ScriptToolFactory` 顶部集中配置 `_SUPPORTED_SCRIPT_EXTENSIONS`，通过 `_resolve_command_prefix(script_path) -> List[str]` 动态解析跨平台命令前缀（Windows 下自动回退查找 Git for Windows 自带的 `bash.exe`），并对同目录下同名不同后缀脚本（如 `foo.py` 与 `foo.sh`）自动追加后缀去重（`skill__foo_py`）。**核心收益**：结构轻量、全平台零配置兼容多语言脚本，且彻底避免同名工具覆盖冲突。
---

### Q_NEW：如何防范大模型单轮输出被截断（`finish_reason: length`）或仅输出过渡语导致 ReAct 循环“假完成”早退？
- **归属档案**：`[[QA_03_Patterns_And_Contracts]]`（细粒度）
- **核心疑惑**：主智能体在 `LLM Round #11` 准备并行派发 8 个子智能体（`task`）生成六件套时，控制台显示返回了 `HTTP/1.1 200 OK`，但回复正文只有一句“现在并行启动 8 个子 agent...”，`tool_calls` 列表为空，导致状态图误判任务已完成并直接退出了执行循环，为什么会这样？
- **核心释义**：**伪终止（Premature Termination / 假完成）**是指模型在多轮工具调用任务中，因单轮输出参数总 Token 超过网关 `max_tokens` 上限被硬截断（`finish_reason="length"`），或模型习惯性先吐出过渡开场白而未生成实际 `tool_calls`，导致框架将一条纯文本过渡语当作最终答案终止循环的致命缺陷。
- **核心答案**：不能仅靠提示词“请勿输出开场白”等软约束，必须在 `DeepAgentContextWindowMiddleware.awrap_model_call` 中实施**代码级防早退硬拦截**：在模型响应后检查 `last_ai.tool_calls`，若为空且处于多轮工具任务中（上下文已包含 `ToolMessage`），一旦命中 `finish_reason == "length"`、包含计划启动词（如“并行启动”/“分发子 agent”）、冒号结尾或输出过短（`< 600` 字符），中间件直接拒绝放行，自动追加一条 `[SYSTEM]` 纠偏指令（要求不写说明直接调工具，且单批并发控制在 3~4 个以内）并原地重调一次 `handler`。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：完全信任 `create_deep_agent` 默认循环终止条件（只要 `AIMessage.tool_calls` 为空即结束），且仅在 `AGENTS.md` 中写软约束（死穴：当模型单轮试图输出 8 个包含长路径与六件套描述的 `task(...)` 参数时，网关触发 `max_tokens` 截断丢弃了后半部分的 `tool_calls` JSON 块，只留下前面那句“现在并行启动 8 个子 agent...”，状态机瞬间以 `status=completed` 假成功退出，后续 8 个子模块全部漏生成）。
  - ✅ **正例（Best Practice）**：在 `DeepAgentContextWindowMiddleware.awrap_model_call` 中提取 `_extract_last_ai_message(resp)`，结合 `finish_reason == "length"`、`has_tool_history and len(content_str) < 600` 与 `_PREMATURE_MARKERS` 实施结构化硬拦截，命中后原地构造 `request.override(messages=[*current_msgs, last_ai, nudge])` 重发（核心收益：从代码机制上彻底封死半途假完成早退，强迫模型拆分批次立刻发出真实 `tool_calls`，实现全自动零人工干预贯通）。

---

### Q_NEW：当核心中间件或运行时工厂类膨胀超过 300~500 行时，如何按“正交关注点”拆分而不破坏包门面与调用方兼容性？
- **归属档案**：`[[QA_03_Patterns_And_Contracts]]`（细粒度）
- **核心疑惑**：`deepagent_bridge.py` 膨胀到 400+ 行、`deepagent_runtime.py` 接近 500 行，同时混杂了模型提取、配置定义、遥测预览、路径归一化、上下文折叠与异常映射，如何拆分才能保持高内聚且不破坏现有导入？
- **核心答案**：遵循**微内核正交拆分 + 门面收口（Facade）+ 兼容垫片（Shim）**三原则：① 按单一职责将大文件拆分为 100~160 行的独立子模块（如 `middlewares/` 下拆出 `deepagent_bridge.py`、`deepagent_telemetry.py`、`deepagent_context_window.py`、`deepagent_tool_sanitizer.py`；`deepagent/` 子包拆出 `spec.py`、`subagents.py`、`factory.py`、`runner.py`）；② 统一在 `infra/__init__.py` 和子包 `__init__.py` 维护公开符号导出契约；③ 对重命名的旧文件（`infra/deepagent_runtime.py`）保留 10 行向后兼容重导出垫片。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：把所有横切逻辑继续往 `DeepAgentGuardMiddleware` 一个类里塞，或拆分子包后直接删除旧文件路径并让上层业务代码（`components/`、`graphs/`）跨包深层导入 `infra.middlewares.xxx` 内部实现（死穴：巨型文件难以单测与排错，且任何内部结构调整都会导致上层业务大面积 `ImportError`）。
  - ✅ **正例（Best Practice）**：将每个中间件严格控制在 150 行以内，通过 `create_deep_agent(middleware=[...])` 按洋葱顺序组合，同时在 `DeepWorkerSpec` 中通过追加带安全默认值的可选字段（如 `enable_in_task_compaction: bool = True`）实现纵向增量演进（核心收益：所有核心文件控制在 70~160 行黄金区间，存量调用方与单元测试零修改平滑过渡）。

---
### Q_NEW：为什么恢复策略不能依赖“已经绑定好目标 Schema 的 Runnable 回调”，而必须在 ModelRecoveryContext 中透传原始 BaseChatModel 与 schema 类？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：原有的 ModelRecoveryContext 仅提供 primary_call(messages, kwargs) 闭包，导致策略层在发生长度截断时无法动态替换输出结构（Schema）或切换为底层流式拉取接口。
* **核心释义**：可重构恢复上下文（Reconstructible Recovery Context）是指在异常恢复契约中不仅传递执行闭包与历史消息，还保留底层裸模型引用与元数据类型（Schema），赋予策略层动态派生子执行链的能力。
* **核心答案**：当恢复动作从“原样重发”升级为“结构拆解与模式降级”时，已编译的 with_structured_output(FullSchema) Runnable 已经成为固化死输出格式的黑盒，无法用于生成大纲或单个分片。在 ModelRecoveryContext 中显式声明 schema、primary_model 与 structured_kwargs 字段，并在 _ResilientRunnable 中透明注入，既保持了 ModelRecoveryStrategyProtocol 接口签名的统一，又让高级降级策略能够按需派生轻量子 Schema 链。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 ChunkedStructuredFallbackStrategy 内部尝试通过反射或私有属性从 ctx.primary_call 闭包中强行提取被 LangChain 层层包装的 BaseChatModel 与 schema。（死穴：强耦合 _ResilientRunnable 与 RunnableLambda 的内部实现细节，一旦外层装饰器顺序调整就会引发 AttributeError）。
  * ✅ **正例（Best Practice）**：在 infra/llm/protocols.py 的 ModelRecoveryContext 中定义显式可选契约字段 schema、primary_model 与 structured_kwargs，由 ResilientChatModel.with_structured_output 在构建 _ResilientRunnable 时规范传入。（核心收益：契约边界清晰类型安全，非结构化场景保持 None 零开销，结构化降级策略可直接基于 ctx.primary_model 与 ctx.schema 合法构建子链路）。
	
---
### Q_NEW：在修补调度层边界缺陷时，如何在“保持核心文件零膨胀”、“贫血模型”与“异常内聚”原则下重构代码？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：面对重规划 ID 冲突、接力交接单缺失等调度层缺陷，如果直接在 `dispatcher.py`、`dag_planner.py`、`relay_handler.py` 中堆积补丁函数或引入新的充血模型方法，会导致核心编排文件急剧膨胀且破坏既有契约边界，应如何克制地设计重构方案？
* **核心释义**：零膨胀原位收敛与模板剥离（Zero-Bloat In-Place Convergence & Template Extraction）是指在维护贫血数据契约与局部异常边界的前提下，通过“源头参数约束替代图重映射算法”、“长提示词文案下沉至 `prompts.py`”以及“卫语句原位替换”来消化变更的设计模式。
* **核心答案**：首先，`schemas/plan.py` 严格保持纯贫血数据契约，局部异常 `PlanPendingEmptyError` 直接内聚在 `components/planning/dispatcher.py` 顶部而不污染全局 `infra/exceptions.py`；其次，不编写事后图重映射算法，而是通过 `build_replan_user_prompt(..., next_step_id=max_prev_id + 1)` 从源头约束模型分配单调递增的 `step_id`；最后，将 `relay_handler.py` 中原本臃肿的提示词拼装逻辑剥离至 `components/planning/prompts.py` 的 `build_relay_handover_prompt` 纯模板函数中，使 `relay_handler.py` 仅保留时效校验与状态流转，实现代码行数净减。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `ExecutionPlan` Schema 中添加业务方法变成充血模型、把局部调度异常丢进全局 `infra/exceptions.py`、在 `dag_planner.py` 里写几十行图节点 ID 偏移算法，或在 `relay_handler.py` 中堆砌大段 f-string 拼装交接单。（死穴：契约边界混杂、全局异常空间污染、核心调度类膨胀为大泥球）。
  * ✅ **正例（Best Practice）**：局部异常就地内聚、Prompt 模板统一收口 `prompts.py`、重规划 ID 通过提示词参数源头约束，调度文件仅增加 3~8 行原位卫语句。（核心收益：核心文件零膨胀，完整保留单文件 200 行以内的高内聚架构美感）。

---
### Q_NEW：在线演进缓冲区（`10_inbox`）与正式权威词典库（`20_wiki`）之间，为何不能要求文件数量与文件名完全一致？应如何设计零胶水合并契约？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：在构建 `10_inbox/{debug, release}` 到 `20_wiki/` 的知识演进通道时，若强求两者保持相同的文件数量和文件名，会导致多个并发新规则提案互相覆盖，或使正式词典库碎裂成大量零散小文件。
* **核心释义**：拓扑同构与多对一归并契约（Topological Isomorphism & N-to-1 Merge Contract）是指演进缓冲区与正式库保持目录层级及内部 Schema 100% 对齐，但以“独立增量补丁包（N）→ 聚合单一事实来源（1）”形态流转，并通过双下划线命名实现确定性寻址的契约设计。
* **核心答案**：`10_inbox/debug` 与 `10_inbox/release` 之间保持严格 1:1 文件级一致（晋升即元数据刷新 + 原子移动 `mv`）；而 `10_inbox` 与 `20_wiki` 之间是**增量补丁（Delta Patches）与聚合权威表（Aggregated Master State）**的关系，呈多对一（N → 1）归并：1）每条 AI 提案以 `<target_stem>__<6位哈希>.yaml` 独立落盘，支持单条独立审核或驳回；2）文件内部去除 `evolution_meta` 后的业务字段与 `20_wiki` 目标文件保持 1:1 Schema 同构；3）合入工具直接解析双下划线 `__` 前缀定位目标文件，执行按唯一键去重追加，并在执行 C1–C12 全量形式化校验失败时自动回滚。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在线生成规则草案时直接以正式文件名（如 `compile_error.yaml`）写入 `10_inbox/debug/`，或在 `20_wiki/` 中直接平铺存放几百个带随机哈希的提案碎片文件。（死穴：并发提案相互覆盖丢失，或正式词典目录碎片化难以人工维护）。
  * ✅ **正例（Best Practice）**：采用 `<target_stem>__<sig>.yaml` 双下划线确定性寻址，伴随存证 `evidence/*.json` 仅流转于 `10_inbox` 内部不进入 `20_wiki`；合入时按唯一键去重追加并执行事务级校验回滚。（核心收益：支持并发提案隔离审核、零格式转换胶水与事务级安全合入）。
* **压缩词**：
  * 问题描述：`增量提案覆盖冲突 (Delta Proposal Overwrite)` 、 `正式词典碎片化 (Master Taxonomy Fragmentation)`
  * 核心答案：`多对一增量归并契约 (N-to-1 Delta Merge Contract)` 、 `双下划线确定性寻址 (Double-Underscore Prefix Routing)` 、 `事务级校验回滚 (Transactional Lint Rollback)`

---

### Q_NEW：在多智能体（Plan-Solve + Worker）分层存储架构中，如何消除“工作记忆落盘”与“物理文件系统落盘”之间的语义契约歧义？
* **归属档案**：[[QA_03_Patterns_And_Contracts]]（细粒度）
* **核心疑惑**：执行器调用 `memory__store_note` 将中间数据写入运行时记忆库（生成 `MemoryRef`）后，常误判为已完成目标文件的“物理落盘”，导致终检阶段发现目标路径下文件物理不存在而返回 `BLOCKED / FAIL`。
* **核心释义**：存储介质契约显式隔离（Storage-Medium Contract Disambiguation）是指在任务指令与步骤数据契约中严格区分运行时内存引用（Runtime Memory Reference）与持久化文件系统写入（Filesystem Write），并强制执行写后回读校验的契约规范。
* **核心答案**：在编排提示词与步骤描述契约中必须明确两项隔离约束：(1) 禁止将 `memory__store_note`（工作记忆暂存）等效为交付产物落盘，涉及目标文件的生成必须显式调用文件系统写入工具（如 `write_file` / `create_file`）；(2) 写入动作必须绑定原子回读断言（Read-After-Write Verification），要求在同一执行器或终检步骤中调用 `read_file` 校验目标路径物理存在、字节非空且满足目标 Schema（如顶层字段顺序与数组类型约束），否则判定步骤未完成。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：步骤描述仅写“完成数据组装并落盘”，执行器调用 `memory__store_note` 获得 `[MemoryRef: info_xxx]` 后即宣告 `TARGET_ACHIEVED`。（死穴：数据仅停留在 `10_inbox/runtime_memory` 笔记中，工作区根目录的 `/taxonomy_v2.json` 物理缺失）。
  * ✅ **正例（Best Practice）**：在步骤契约中显式声明介质边界（“严禁仅写入工作记忆，必须调用 `write_file` 写入磁盘路径”），并串联写后回读与逐字段 Diff 终检节点。（核心收益：彻底消除中间态记忆与最终交付物的介质混淆，保证落盘结果可验证、可收敛）。
* **压缩词**：
  * 问题描述：`存储介质语义混淆 (Storage-Medium Ambiguity)` 、 `虚假完成契约漂移 (Premature Completion Drift)`
  * 核心答案：`存储边界显式契约 (Explicit Storage-Boundary Contract)` 、 `写后回读完整性断言 (Read-After-Write Assertion)`
---
