---
title: QA-02 中观粒度：插件注册与路由分发
tags: [qa, registry-pattern, routing, dispatch, agent]
stage: gold
---

# 中观粒度：插件注册与路由分发

返回总纲：[[Internal_Knowledge_Architecture]]

### Q5：注册表模式（Registry Pattern）与数据驱动分发（Data-Driven Dispatch）
* **核心疑惑**：`BaseKnowledgeAcquirer` 用“类装饰器 + 类属性字典”做协议路由，而 `BaseGapRouter` 却是纯模板方法，为什么两者不一致？
* **核心释义**：
  1. **注册表模式（Registry Pattern）**：维护一张“键 ➔ 实现类”的全局表，运行时按键查表得到具体实现，新增实现只需加一行装饰器，无需改动分发方代码。
  2. **数据驱动分发（Data-Driven Dispatch）**：分发依据来自**数据本身携带的字段**（如 `uri.scheme`），而不是代码里写死的 `if/elif` 分支。
* **核心答案**：这不是风格不统一，而是**分发键（dispatch key）是否存在**所决定的必然差异。注册表模式成立需要同时满足三个前提：

| 前提 | `BaseKnowledgeAcquirer` | `BaseGapRouter` |
| :--- | :--- | :--- |
| ① 存在来自数据的离散键 | ✅ `uri.scheme`（封闭枚举，固定取值） | ❌ 入参是自然语言 `gap_description`，无枚举键 |
| ② 单次调用内按键多次异构分发 | ✅ 一次 `acquire` 遍历多个不同协议 URI | ❌ 每轮只调一次 `_infer_target_uris` |
| ③ 多种实现按键共存 | ✅ 需同时支持 repo / file / http / s3 / db / chat | ❌ 通常只有一个活跃策略 |

  结论：**采集环节用注册表（按数据分发），路由环节用模板方法 + 构造注入（按装配选择）**。二者解决的是不同问题——**注册表负责选“实现”，依赖注入负责选“策略”**，不可互换。
* **若强行给 Router 套注册表会怎样**：`register(scheme)` 的 key 无从填写（系统里没有“缺口类型”枚举，而“把自然语言缺口分类成 key”这一动作本身就是 Router 的职责，形成自指循环）；且没有任何调用方会拿 key 去查这张表，最终得到一张“没人查的表”——属于伪抽象，违反 YAGNI。
* **Router 真正的多策略扩展姿势是组合（Composite / Chain），而非注册表**：
  ```text
  route(gap, ctx)
     ├─ ① IndexRouter（本地目录索引，快 / 准 / 零成本） ── 命中即返回，短路后续
     └─ ② LlmRouter（语义推断，慢 / 贵 / 覆盖长尾）      ── 兜底
          └─ 合并结果 → 仍复用 BaseGapRouter.route() 的统一去重保序
  ```
  组合方式持有 `List[BaseGapRouter]`，可天然表达**优先级顺序**（dict 的 key 无序，还需自行发明 key 名）；新增策略 = 往列表追加一个元素，同样满足开闭原则。

### Q6：注册表模式的三条落地约束（导入时机 / 静默覆盖 / 启动校验）
* **核心疑惑**：装饰器注册看起来一行就搞定，工程落地时最容易踩什么坑？
* **核心释义**：注册表把“登记”这个副作用藏进了装饰器，隐藏了调用顺序依赖——**表什么时候被填充，取决于模块什么时候被导入**。
* **核心答案**：必须显式管理以下四类风险：
  1. **导入期副作用（最容易翻车）**：`register()` 在模块被 `import` 的那一刻才写入 `_registry`。若具体采集器模块从未被导入，`_registry` 为空，`acquire` 必然抛出“尚未注册”错误。→ 由引导层（聚合 `__init__.py` 或插件自动发现机制）**显式导入全部实现模块**，并在应用启动时做一次注册表完整性断言。
  2. **静默覆盖**：`cls._registry[scheme] = sub_cls` 无判重，两个模块注册同一 `scheme` 时**后注册者无声覆盖前者**，行为随 import 顺序漂移、极难复现。→ 注册时判重并抛错。
  3. **继承分叉**：`_registry` 是可变类属性，若某子类无意写了 `_registry = {}`，会“另开一张表”——装饰器写进 A 表、`acquire` 查 B 表，路由全部失效。→ 读取侧统一写 `type(self)._registry`，且禁止子类重新赋值。
  4. **错误语义**：注册缺失属于“装配/配置错误”，应抛领域异常（如 `UnregisteredSchemeError`）；`NotImplementedError` 按 Python 约定专指“抽象方法未被子类实现”，误用会把排查方向从“漏导入模块”误导到“漏写子类方法”。
* **补充说明**：表里存“类”而非“实例”是刻意设计。延迟实例化使 `gap_router` 等依赖可按调用方注入；`handlers_cache` 仅在单次 `acquire` 内复用同协议实例。若某实现持有昂贵跨轮资源（连接池、已 clone 的仓库），需提升到实例级或依赖注入，而非依赖这个单轮缓存。

### Q7：注册模式向 Agent 问题定位的泛化（Router + Registry + LLM Fallback）
* **核心疑惑**：这套“注册 + 路由 + 分发”的思路能否迁移到 Agent 的问题定位？把兜底换成 LLM 是否成立？
* **核心释义**：
  1. **概率标签（Probabilistic Label）**：由语义识别推断出的分类标签，附带置信度，可能未命中、可能多标签，与枚举式的“确定键”本质不同。
  2. **弃权通道（Abstention Channel）**：识别不出高置信标签时，不报错，而是显式路由到一个 `UNKNOWN` 处理器。
* **核心答案**：思路成立，属于主流的 **Router + Registry + Fallback** 三层架构；且本系统 `remaining_gap ➔ gap_router.route ➔ acquire ➔ 新 envelope` 已经就是 Agent 循环的骨架。但照搬前必须修正三点：
  1. **路由键从“确定枚举”降级为“概率标签”**：必须引入置信度与弃权通道，用分层漏斗替代单次精确匹配：
     ```text
     问题描述 ──▶ 语义识别
        ├─ ① label ∈ registry 且 score ≥ 0.9 ──▶ 确定性 Handler（幂等 / 可复现 / 低成本）
        ├─ ② label ∈ registry 且 0.5 ≤ score < 0.9 ──▶ 确定性 Handler + 结果打 low_conf 标记
        └─ ③ label ∉ registry 或 score < 0.5 ──▶ @register(UNKNOWN) 的 LLM Handler
                                                      └─▶ 产出 suggested_label，写入未命中日志
                                                            └─▶ 同模式复现 N 次后晋升为确定性 Handler
     ```
  2. **兜底不要写进 `except` 分支**：应把 LLM 兜底**注册成一个 `UNKNOWN` 处理器**。否则统一循环、实例缓存、信封不可变回写这些不变式全部被绕过，代码分叉成两套路径，且无法统计兜底率。注册成处理器后，安全边界仍是**白名单**——LLM 只能选择注册表中允许的执行器，不会退化为开放式任意执行。
  3. **兜底产出必须携带审计字段**：`produced_by` / `deterministic: bool` / `confidence`。确定性结论与 LLM 推断结论可信度不同，下游（证据链、置信度打分）必须可区分、可追溯。
* **进阶技巧**：用注册表驱动约束解码。把注册表的 key 集合注入 LLM 输出 schema（如 `Literal[(*registry.keys(), "UNKNOWN")]`），使模型在结构层面不可能输出未注册标签，从源头消灭“路由键幻觉”，比“事后校验 + 重试”更可靠。
* **Agent 场景必须补的三道保险**：① 循环保护（`max_depth` / `visited` 集合，防止路径震荡）；② 成本分层（确定性热路径优先，记录 `fallback_rate` 作为“下一个该补哪个处理器”的数据依据）；③ 白名单即安全边界（定位动作常涉及查库 / 跑脚本 / 调接口，绝不允许 LLM 自行拼接命令）。
* **一句话总结**：`register` = 给「路由键」和「实现类」牵线的注册表；`_registry` = 导入期自动填充的登记簿；分发入口 = 拿数据里的键去查表。**有数据键则用注册表，无数据键则用模板方法 + 依赖注入，二者正交、不可互换。**

### Q8：如何判定新功能应该放入 `components/agents/`，还是新建独立 `components/<domain>/`？面对异构扩展如何避免 `bootstrap.py` 膨胀？
* **核心疑惑**：后续新增持久化、人工审核或新业务能力时，放在哪里？多租户或多后端异构时怎么装配？
* **核心答案**：
  1. **Worker vs Middleware 判别铁律**：
     * **放入 `components/agents/`**：由 `CatalogRouter` 根据意图**互斥挑选**、直接产出业务答案（`AgentResponse`）且可被 `PlanAndSolveAgent` 规划调用的业务执行单元。
     * **新建独立 `components/<domain>/`**：每次请求必经的**横切治理流水线**（如 `context_guard`、`approval_gate`、`memory_commit`、`recovery`），必须在 `protocols/` 建协议、在 `graphs/` 建独立节点，严禁混入 `agents/`。
  2. **异构系统组合根（`bootstrap.py`）三策**：
     * **按域拆分“子装配工厂（Sub-Factories）”**：各复杂子系统在内部提供 `factory.py`（如 `components/internal_knowledge/factory.py`），由配置文件的 `provider` 字段驱动多态实例化，`bootstrap.py` 仅做顶层总装。
     * **多图实例池解决拓扑异构**：面对不同租户或安全等级需要不同节点组合时，启动期调用同一个 `build_master_agent_graph(...)` 编译并缓存多张图实例，请求入口按上下文路由至对应图实例，不在主图内部写业务 `if/else`。


### Q_9：配置驱动装配时，如何划分 `.json` 运维参数与 `.py` 架构拓扑的边界，避免装配容器膨胀？

* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：当系统同时包含系统参数（超时、阈值）、业务目录（意图与正则规则）以及多插件责任链装配（异常映射规则、恢复插件执行顺序）时，应该全部塞进 JSON 配置文件，还是全部写在装配容器代码中？
* **核心答案**：必须执行**“动静分离与依赖单向化”**：将运维数值/文案开关放入 `config/*.json`（由 `AgentSystemConfig` 校验）；将业务规则数据（如斜杠指令、正则、意图示例）拆分为独立的 `config/intent_catalog.json`；将与代码类强绑定、存在严格先后依赖的控制流拓扑（如 `RECOVERY_PIPELINE_ORDER` 责任链顺序和 `ACTIVE_EXCEPTION_SPECS` 异常类映射）放入应用装配层的纯 `.py` 声明文件中（`/app/resilience_pipeline.py`）。若把责任链顺序放进 JSON，运维误调顺序会导致兜底插件提前截断修复插件，且失去 IDE 类型检查；若全硬编码进 `container.py`，则每次增删插件都要改动核心装配代码。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `/app/container.py` 中硬编码 `CompositeRecoveryManager(handlers=[JsonHealRecoveryManager(...), ...])` 并手动传参，或者将 `["llm_json_repair", "model_degrade"]` 的执行拓扑暴露到运维 `agent_settings.json` 中。**死穴所在**：前者导致 `container.py` 随插件增多不断膨胀；后者让纯字符串配置承载强逻辑顺序依赖，极易因配置误改引发责任链短路失效。
  * ✅ **正例（Best Practice）**：在 `config/agent_settings.json` 中仅保留 `max_error_length`、`fallback_intent` 等运维参数；在 `/app/resilience_pipeline.py` 中用元组声明 `RECOVERY_PIPELINE_ORDER`；在 `container.py` 中调用 `RecoveryPluginRegistry.build_handlers(enabled_names=RECOVERY_PIPELINE_ORDER, shared_deps=...)` 利用 `inspect.signature` 自动匹配构造函数参数完成依赖注入。**核心收益**：`config/` 保持零代码依赖，`container.py` 代码行数永久冻结，新增插件只需加装饰器并在 `.py` 清单中注册名称。


### Q_10：在 LangGraph 状态机中，恢复节点（`recovery_node`）成功自愈后应如何设计出口路由与防死循环计数？

* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：当 `recovery_node` 已经直接还原出当前阶段的合法业务对象（如 `IntentResult`）后，出口条件边如果统一重放原故障节点（如退回 `intent_recognition`），为什么会引发死循环与数据覆盖？
* **核心答案**：必须区分**“产物已直接还原（前向推进）”**与**“仅环境恢复（重放原阶段）”**两条路由语义，并在编排层设置状态防火墙统一维护全局熔断计数。当 `outcome.is_recovered == True` 且 `outcome.recovered_data is not None` 时，说明目标产物已回填至状态机，`_route_after_recovery` 必须直接将流程推进到原故障节点的**下一站**（如 `intent_recognition` 直接推进至 `routing`）；同时由外层防火墙 `_wrap_recovery_node` 统一递增 `_recovery_attempts` 并记录 `_last_failed_node`（支持 `agent_execution:*` 等动态子阶段前缀归一化），各业务节点捕获异常时统一读取全局 `_recovery_attempts` 传入 `FailureContext.retry_count`。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：`_route_after_recovery` 只要看到 `is_recovered=True` 就无条件 `return last_node`（退回 `INTENT_NODE`），且各节点在 `except` 块中通过 `prev_failure.retry_count` 读取重试次数。**死穴所在**：退回原节点会用故障主模型重新执行并覆盖掉已自愈的 `intent_result`，同时自愈成功清空 `failure_context` 后会导致 `prev_failure` 为 `None`，使累计重试计数归零并触发无限死循环。
  * ✅ **正例（Best Practice）**：`recovery_node` 查表将 `outcome.recovered_data` 写入 `state["intent_result"]` 并清空 `failure_context`；`_route_after_recovery` 检测到 `recovered_data is not None` 且 `last_node == INTENT_NODE` 时直接返回 `ROUTING_NODE` 前向推进；所有节点异常捕获时统一读取 `state.get("_recovery_attempts", 0)`。**核心收益**：自愈产物零覆盖、不走回头路，且跨阶段全局恢复次数受编排层防火墙严格熔断保护。


### Q_11：为什么传统静态工厂函数在参数或插件扩展时会导致“散弹式修改”，如何通过“装饰器自发现 + 自动签名依赖注入”彻底冻结工厂代码？

* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：在使用传统工厂模式（如 `create_default_knowledge_engine`、`assemble_master_graph`）装配多插件系统时，为什么每次新增一个组件或调整某个子插件的构造函数参数，都要被迫在工厂文件、调用链和配置层之间来回修改，极其痛苦？
* **核心释义**：**自发现注册表 + 签名自动依赖注入（Auto-DI via Signature Introspection）**，是指通过装饰器在类定义处声明元信息，启动期自动扫描包路径完成注册，并利用 `inspect.signature` 反射读取目标类的 `__init__` 形参名，从共享依赖池（`shared_deps`）中按需自动匹配喂参，彻底消除工厂里的显式实例化与参数分发字典。
* **核心答案**：传统工厂模式把**“组件发现”、“参数透传”**与**“业务组装”**混在了一起，导致工厂成了所有子组件构造函数的参数中转站（Parameter Trampoline）——底层插件加一个 `workspace_root` 参数，外层三层工厂就得跟着改三遍签名与字典映射。正确的演进路径是**“保留极薄的外观工厂门面（Facade Factory） + 内部全权委托注册表 Auto-DI”**：工厂只负责构建基础共享依赖池（`shared_deps = {"llm_client": ..., "storage": ..., "workspace_root": ...}`），随后调用 `Registry.build_handlers(shared_deps=shared_deps)` 自动扫描并实例化所有注册插件。若不这样改造，工厂文件将随系统演进无限膨胀，且每次参数变动都会引发跨文件联动报错。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `/components/internal_knowledge/factory.py` 中手动 `from ... import ShellRepoAcquirer` 触发装饰器注册，并在 `build_knowledge_organizer` 中硬编码字典分发参数：
    ```python
    organizer = build_knowledge_organizer(
        plugin_kwargs={
            "llm_hybrid": {"llm_client": llm_client},
            "llm_label": {"llm_client": llm_client},
            "llm_relation": {"llm_client": llm_client},
        }
    )
    ```
    **死穴所在**：每新增一个插件或给某个插件多传一个 `storage` 参数，就必须回头修改工厂代码与 `plugin_kwargs` 硬编码映射，严重违反开闭原则（OCP）。
  * ✅ **正例（Best Practice）**：使用 `@AcquisitionPluginRegistry.register(...)` 与 `@RecoveryPluginRegistry.register(...)` 声明插件；工厂层仅组装无状态的共享依赖池 `shared_deps`，由注册表内部反射参数签名自动注入：
    ```python
    sig = inspect.signature(target_cls.__init__)
    init_kwargs = {
        param: shared_deps[param]
        for param in sig.parameters
        if param != "self" and param in shared_deps
    }
    instance = target_cls(**init_kwargs)
    ```

### Q_12：当数据路由同时依赖“协议类型”与“资源细粒度特征”时，如何避免单一路由键导致的分发错乱？

* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：在知识采集分发场景中，为什么仅按采集协议（`SourceScheme.FILE`）作为路由键注册采集器，会导致 `.md`、`.py` 等普通文件被错误分发给专门解析 `.sh` 脚本的 `ShellRepoAcquirer`？
* **核心释义**：**复合路由键（Composite Routing Key）与通配符降级（Wildcard Fallback）**，是指使用多维元组（如 `(scheme, suffix)`）精确标识路由匹配条件，并在查表时执行“精确键 `(scheme, suffix)` 优先 -> 协议通配符 `(scheme, "*")` 兜底”的两级匹配策略。
* **核心答案**：当业务分发逻辑存在正交的多维特征（例如外层是传输/存储协议 `SourceScheme`，内层是文件扩展名 `.sh`/`.py`/`.md`）时，强行压扁为单维枚举键必然引发路由冲突。调度器（`CompositeKnowledgeAcquirer`）必须支持以 `(SourceScheme, str)` 元组作为注册键，同时在调度查找时自动按 `(uri.scheme, ext) -> (uri.scheme, "*")` 顺序回退，并将通用切片工具（如 `generate_info_id`、`apply_window_bounds`）抽离为无状态工具函数供各处理器复用。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `ShellRepoAcquirer` 上标注 `@BaseKnowledgeAcquirer.register(SourceScheme.FILE)`，独占整个本地文件协议，同时在类里定义未生效的 `supported_extensions = {".sh"}` 属性。**死穴所在**：`WorkspaceFileGapRouter` 扫出的所有本地 `.md`/`.py` 文件均带有 `SourceScheme.FILE`，全被误路由进 Shell 语法解析器导致切片错乱或丢失。
  * ✅ **正例（Best Practice）**：在 `CompositeKnowledgeAcquirer` 中按复合键注册：`register(SourceScheme.FILE, ".sh", ShellScriptHandler())` 与 `register(SourceScheme.FILE, "*", GenericTextFileHandler())`，查表时优先精确匹配后缀、未命中时自动降级到 `"*"` 通用处理器。**核心收益**：实现协议与文件类型的正交精准路由，新增专有解析器（如 `.py` AST 解析器）只需注册 `(SourceScheme.FILE, ".py")` 即可平滑接管，绝不影响其他文件类型。

### Q_13：为什么基于 `@Registry.register` 装饰器的插件体系必须配套 `__init__.py` 自动扫描，否则会导致静默路由丢失？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：已经在 `ShellScriptHandler`、`GenericTextFileHandler` 和各组织插件类上添加了 `@register` 装饰器，为什么工厂装配时注册中心里的路由表依然是空的？
* **核心释义**：**导入期副作用注册（Import-Time Decorator Registration）**是指装饰器代码仅在 Python 解释器实际执行 `import` 该模块文件时才运行，未导入的 `.py` 文件对解释器而言形同虚设。
* **核心答案**：Python 不会因为 `import pkg` 就自动加载包目录内的子模块。如果 `acquisition/handlers/__init__.py` 和 `organization/plugins/__init__.py` 缺失或留空，运行时 `AcquisitionPluginRegistry.build_route_table()` 拿到的就是空字典，导致所有数据源因找不到处理器而失败。必须在插件包目录的 `__init__.py` 中使用 `pkgutil.iter_modules` + `importlib.import_module` 实现动态自动扫描，并在工厂入口处显式导入该包，才能实现“新增插件文件即自动注册、零手动配置”的真正开闭原则（OCP）。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # handlers/ 目录下没有 __init__.py，工厂里只导入了注册中心本身
    from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
    route_table = AcquisitionPluginRegistry.build_route_table(shared_deps=shared_deps)
    ```
    *死穴所在*：`shell_script_handler.py` 从未被导入，装饰器从未执行，`route_table` 为 `{}`，运行时全量报错“暂不支持 'file' 协议的数据源”。
  * ✅ **正例（Best Practice）**：
    ```python
    # components/internal_knowledge/acquisition/handlers/__init__.py
    import importlib, pkgutil
    from pathlib import Path

    for _mod in pkgutil.iter_modules([str(Path(__file__).resolve().parent)]):
        if not _mod.name.startswith("_"):
            importlib.import_module(f"{__name__}.{_mod.name}")
    ```
    *核心收益*：工厂只需 `import components.internal_knowledge.acquisition.handlers` 即可自动激活目录下全部处理器；未来新增 `python_ast_handler.py` 无需修改任何注册表或初始化文件。

### Q_14：在 `KnowledgeOrganizer` 进行背压规模采样与 `LLMRelationBuilder` 关系推理之间，如何避免跨文档上下文丢失？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：在 `KnowledgeOrganizer` 中对去重后的 `unique_labels` 按频次采样 Top-K 传给 `relation_builder.build()`，为什么会导致 `LLMRelationBuilder` 的跨文档高频节点补全（Hub Window）和上下文聚合全部失效？
* **核心释义**：**引用降维丢失**是指多对一去重（`setdefault(lbl.label_id, lbl)`）时只保留了实体首次出现的单条外键（`info_id`），丢弃了该实体在其余文档切片中的共现引用关系。
* **核心答案**：一个高频核心概念往往跨越多个文档切片（`Information`）出现，这是推导出跨章节语义关系的关键桥梁。如果 `KnowledgeOrganizer` 直接把去重后的 `sampled_labels`（每个 `Labeling` 仅携带首个 `info_id`）传给 `LLMRelationBuilder`，下游就无法知道该概念还在哪些片段中出现，导致每个概念的文档频次永远退化为 1。正确的做法是：**用去重后的 `unique_labels` 统计跨切片频次选出 Top-K `label_id` 集合，然后从全量未去重的 `all_extracted_labels` 中筛选出命中这些 ID 的全部 `Labeling` 记录传给 `relation_builder.build()`**。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # KnowledgeOrganizer.organize() 直接传去重后的子集
    sampled_labels = sorted(unique_labels, key=lambda x: freq_counter[x.label_id], reverse=True)[:50]
    raw_relations = await self.relation_builder.build(sampled_labels, valid_infos)
    ```
    *死穴所在*：`sampled_labels` 中每个 `label_id` 只有 1 条记录，`LLMRelationBuilder` 统计的 `label_to_info_ids` 长度全为 1，Hub Window 永远不会触发，跨文件证据也被截断。
  * ✅ **正例（Best Practice）**：
    ```python
    # 采样确定 ID 集合后，回溯全量标注保留所有切片归属记录
    sampled_id_set: Set[str] = {lbl.label_id for lbl in sampled_labels}
    candidate_labels_with_all_refs: List[Labeling] = [
        lbl for lbl in all_extracted_labels if lbl.label_id in sampled_id_set
    ]
    raw_relations = await self.relation_builder.build(candidate_labels_with_all_refs, valid_infos)
    ```
    *核心收益*：`LLMRelationBuilder` 得以聚合同一概念在所有关联文档中的上下文，围绕概念词居中截取证据，并准确识别跨章节 Hub 核心节点建立全局语义边。

### Q_15：为什么领域快筛规则（如代码/对话/网页正则）不能直接写在评估器插件类里，而必须拆分为独立的 `heuristics/` 规则包？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：在为 `InformationQualityEvaluator` 增加代码正向快筛规则时，如果直接把正则和判断函数写在 `plugins/info_evaluator.py` 里，会有什么隐患？
* **核心释义**：**策略外置与装配注入（Externalized Strategy Injection）**是指将“调度执行骨架（插件主类）”与“领域规则集合（纯函数字典）”物理分离，插件只负责执行调度，规则包随业务领域横向增删。
* **核心答案**：评估器插件（`InformationQualityEvaluator`）的职责是**连接通用两级评估引擎（`TwoStageQualityEvaluator`）与大模型语义打分（`_semantic_score`）**。如果把代码、Chat、Web 甚至未来图像作画的启发式规则全塞进同一个插件文件里，插件就会沦为不断膨胀的“上帝文件”，违反单一职责（SRP）与开闭原则（OCP）。正确的做法是将纯无状态规则按领域外置到独立的 `heuristics/` 目录（如 `code_rules.py`、`general_rules.py`），通过字典路由表导入注入插件，实现**新增领域规则零修改插件源码**。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # components/internal_knowledge/organization/plugins/info_evaluator.py
    def _heuristic_code_and_file(info: Information) -> Optional[float]: ...
    def _heuristic_chat(info: Information) -> Optional[float]: ...
    def _heuristic_web(info: Information) -> Optional[float]: ...
    # 以后每加一种新领域（如 Markdown、图像作画），都要打开修改 info_evaluator.py！
    ```
    *死穴所在*：插件主类随业务领域横向扩展而持续膨胀，规则与 LLM 调用逻辑混杂，单测和复用成本急剧上升。
  * ✅ **正例（Best Practice）**：
    ```python
    # 1. 领域规则独立归档：organization/heuristics/code_rules.py & general_rules.py
    # 2. 插件主类仅组合导入规则路由表，保持极简纯净：
    from components.internal_knowledge.organization.heuristics import DEFAULT_INFO_HEURISTIC_RULES

    class InformationQualityEvaluator(QualityEvaluatorProtocol[Information]):
        def __init__(self, llm_client: StructuredLLMProtocol, extra_rules: Optional[Dict[Hashable, HeuristicRuleFn[Information]]] = None) -> None:
            merged_rules = {**DEFAULT_INFO_HEURISTIC_RULES, **(extra_rules or {})}
            self._engine = TwoStageQualityEvaluator[Information](..., heuristic_rules=merged_rules)
    ```
    *核心收益*：插件主类永远冻结在极简状态，新增任何领域的快筛规则只需在 `heuristics/` 下新增纯函数模块并注册进默认字典即可，彻底杜绝类膨胀。

### Q_16：为什么内网慢推理模型下运行多切片知识组织时，经常只落盘了 L1（`information`）却丢失了 L2/L3/L4，且如何用双向快筛避免无谓超时？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：10 条代码切片进入 `KnowledgeOrganizer` 后，所有请求都返回了 `200 OK`，但最终存储目录里只有 `debug/information/` 有文件，而 `labeling`、`relating`、`ontology` 全为空。
* **核心释义**：
  * **双向启发式快筛（Two-Way Heuristic Fast-Path）**：第一级规则引擎不仅要做“负向拦截噪声（0.0~0.1）”，还必须对结构化切片器产出的高确定性实体做“正向直通高分（0.85）”，跳过昂贵的第二级 LLM 语义打分。
  * **`P1-2` 阶段超时部分持久化**：当总组织超时（`asyncio.TimeoutError`）触发时，外层引擎捕获异常并保底将已采集的 `raw_infos` 落盘，避免前置采集白费（注意 `str(TimeoutError)` 为空，日志需打印 `type(exc).__name__`）。
* **核心答案**：内网部署的思考/大模型单次结构化输出常需 15~50 秒。当 3.1 评估阶段只有负向拦截规则时，10 条代码切片会全部排队调用 LLM 打分（耗尽 60+ 秒），导致后续 3.2 概念抽取跑到一半就触碰 `organize_timeout_seconds` 被整体取消，从而触发 `P1-2` 降级仅落盘 L1 切片。必须同时做两项治理：① 在 `heuristics/code_rules.py` 中增加正向结构化代码直通规则（把 3.1 评估耗时从 60 秒降至 0.001 秒）；② 在 `config/agent_settings.json` 中显式配置 `organize_timeout_seconds`（如 `480.0`）匹配慢模型吞吐窗口。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # _heuristic_code_and_file 仅做负向拦截，正常代码全部返回 None 走 LLM 打分
    if len(meaningful_tokens) < 4:
        return 0.1
    return None  # 10 条函数切片全部排长队调 LLM，耗尽阶段超时预算！
    ```
    *死穴所在*：已经被 `ShellScriptHandler` 精确切出的函数体还要花 60 秒让 LLM 评估“是否有价值”，挤占了后面概念抽取与建边的存活时间。
  * ✅ **正例（Best Practice）**：
    ```python
    # 规则外置至 organization/heuristics/code_rules.py，实现双向快筛（负向拦截 + 正向直通）
    has_code_logic = bool(_CODE_STRUCTURE_RE.search(joined))
    if (has_code_logic and len(meaningful_tokens) >= 12) or has_rich_docs:
        return 0.85  # 确定性高分直通，0 LLM 调用
    ```
    *核心收益*：3.1 评估阶段秒级完成且不膨胀插件主类，把 100% 的大模型算力预算留给高价值的 3.2 概念抽取与 3.3 关系建边。

### Q_17：当用户问题中已经包含明确本地文件路径，或单文件切片数超过 `top_k` 时，如何防止缺口路由器全盘扫描和引擎反复重采死循环？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：用户输入 `"学习 D:/code-repo/ds-build/llm-wiki/cmc.sh"` 时，系统依然扫描了工作区 120 个文件并调用 LLM 路由（耗时 13 秒）；且当文件被切为 10 条而检索 `top_k=8` 时，第二轮迭代又会重复采集一模一样的 10 条切片。
* **核心答案**：
  1. **缺口路由显式路径快筛**：在 `WorkspaceFileGapRouter.route` 调用 `_infer_target_uris`（LLM 推理）前，先用正则提取文本中已存在的本地文件路径直接构造 `SourceURI`，0.001 秒直通（跳过全盘扫描与 LLM 路由）；同时 `workspace_root` 必须配置为目标知识仓库而非后端服务运行目录 `"."`。
  2. **引擎防空转短路（`seen_info_ids`）**：在 `InternalKnowledgeEngine.execute` 循环中记录已处理的 `info_id` 集合；若新一轮 `acquisition.acquire` 产出的切片无任何新增 `info_id`（`not fresh_ids`），说明数据源已穷尽，立即跳出组织与落盘进入 `_semantic_fallback` 收敛。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. route() 每次无脑全盘 rglob("*") 扫描 120 个文件再发给 LLM 猜路径
    # 2. Engine.execute() 不检查新增切片差集，因为 top_k=8 漏掉 2 条而反复重采同一个文件
    current_env = await self.acquisition.acquire(current_env)
    current_env = await self.organization.organize(current_env)
    ```
    *死穴所在*：白白浪费 10+ 秒扫描无关代码库；遇到长文件（切片数 > `top_k`）时陷入“召回 8 条 ➔ 判定缺 2 条 ➔ 全量重采 10 条”的无限空转。
  * ✅ **正例（Best Practice）**：
    ```python
    # 1. WorkspaceFileGapRouter.route() 前置正则快筛真实存在的文件路径
    raw_uris = self._extract_explicit_local_uris(f"{clean_gap}\n{clean_context}")
    if not raw_uris:
        raw_uris = await self._infer_target_uris(gap_description=clean_gap, problem_context=clean_context)

    # 2. InternalKnowledgeEngine.execute() 检测无新增切片直接语义汇总收敛
    fresh_ids = {info.info_id for info in current_env.raw_infos} - seen_info_ids
    if not fresh_ids:
        return await self._semantic_fallback(current_env, reason="数据源已全量采集，无新增切片")
    ```
    *核心收益*：显式路径学习跳过全盘扫描直接秒级采集，多轮探索遇到已穷尽数据源时立即优雅收敛。


### Q_18：如何在不增加额外 LLM 调用的前提下，消除 L1 切片的占位废话摘要，并防止大模型把 `set -ex` 等通用编程语法当成业务概念沉淀？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：L1 切片默认生成的 `"[shell_script] 来自 file://... 的原始符号切片"` 毫无信息量，且 3.2 概念抽取器经常把 Bash 的 `set -ex`、`getopts` 等通用语言特性当成核心概念落盘，污染业务知识库。
* **核心释义**：**单次推理附带摘要（Piggybacked Summarization）**是指利用 `LLMLabelExtractor` 本身已阅读全文的推理窗口，在结构化输出模型中顺带增加 `slice_summary` 字段，实现 **0 次额外 API 调用、0 秒额外延迟**的高密业务摘要提取。
* **核心答案**：
  1. **零成本顺带摘要**：绝不能为了生成切片摘要再单独加一轮 LLM 请求（在慢模型下会额外增加 30+ 秒延迟）。直接在 `LLMLabelExtractor` 的动态结构化输出 Schema 中增加 `slice_summary` 字段，通过 `Labeling.rich_semantics["slice_summary"]` 经由 `GraphBatchContext.info_summaries` 回填至 L1 卡片；同时在 `InformationArtifact._render_body` 中规定“仅当摘要非空时才渲染摘要区块”，彻底消灭机械拼接废话。
  2. **业务特异性负向过滤铁律**：在 `LLMLabelExtractor` 的 System Prompt 中明确禁止提取任何编程语言或工具的通用语法特性（如 `set -ex`、`try-except`、常规参数解析），要求所有概念必须锚定具体业务组件、路径规范、状态流转和异常降级策略，否则返回空列表 `[]`。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. 视图层机械拼接无意义占位摘要
    return f"[{self.core.topic}] 来自 `{src_desc}` 的原始符号切片。"
    # 2. Prompt 未限制通用语法，导致沉淀出大量 `lbl_strict_execution_mode` (set -ex) 等通用编程常识
    ```
    *死穴所在*：L1 卡片充斥模板废话，L2 概念库被通用编程语言语法稀释，下游检索时真正有价值的业务规则被噪声淹没。
  * ✅ **正例（Best Practice）**：
    ```python
    # LLMLabelExtractor 动态模型顺带输出 slice_summary，Prompt 严禁通用语法噪音
    self._output_schema = create_model(
        schema_name,
        __base__=LLMOutputSchema,
        slice_summary=(str, Field(default="", description="30~60字精准概括当前片段的核心业务逻辑")),
        concepts=(List[_ExtractedConceptItem], Field(default_factory=list, max_length=self.max_concepts)),
    )
    ```
    *核心收益*：零额外 Token 与耗时成本获得高密度业务摘要，沉淀的知识卡片 100% 聚焦私有业务规则与长尾避坑细节。

### Q_19：为什么知识库经常沉淀出 `set -ex`、`getopts` 等通用编程常识，以及如何从“采集源头 + 评分准入 + 抽取 Prompt”三端联动提纯高价值业务知识？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：对 Shell/Python 代码进行知识提取时，模型经常抽出 `lbl_strict_execution_mode`（`set -ex` 严格执行模式）或 `lbl_argument_parsing`（参数解析）这类通用语言语法概念，不仅对业务毫无帮助，反而稀释了真正核心的业务分支与长尾避坑知识。
* **核心释义**：**通用常识污染（General Knowledge Pollution）**是指大模型受预训练分布惯性驱动，倾向于提炼教科书式的通用技术术语，而非锚定当前具体业务系统、私有组件契约和特殊环境变量分支的领域知识。
* **核心答案**：要让知识库只沉淀“脱离了当前业务代码就查不到”的硬核领域知识，必须实行**端到端三层提纯治理**：
  1. **采集源头去噪（`ShellScriptHandler`）**：避免将文件顶部通用头文件（如 `set -ex`、版权注释、空变量默认初始化）无差别重复拼接到每一个函数切片前面，消除高频重复诱导。
  2. **评估准入拦截（`heuristics/code_rules.py`）**：对于仅包含变量空值初始化（`sftp_base_dir=""`）和基础声明、缺乏具体业务常量或分支逻辑的文件头样板切片，拦截或交由低分过滤，不进入概念抽取。
  3. **抽取 Prompt 业务特异性铁律（`LLMLabelExtractor`）**：在 System Prompt 中明确设立负向红线——**严禁提取任何编程语言或工具的通用语法特性**，强制要求概念命名与定义必须锚定具体业务组件名、目录路径规范、状态流转条件和降级策略；若切片仅含通用样板代码，强制返回空列表 `[]`。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：
    ```python
    # 1. 每个函数切片前都强行拼接顶部 `set -ex`，诱导模型反复看到并提取它
    # 2. LLMLabelExtractor Prompt 只写“请提取核心概念”，结果产出：
    #    canonical_name="严格执行模式", semantic_slug="strict_execution_mode"
    ```
    *死穴所在*：知识库里堆满“Bash 遇到非零返回码会退出”之类的通用编程常识，真正关键的 `uvp 组件强制设 platform=noarch`、`smoke 流水线三级取包回退顺序` 等业务规则反而被淹没。
  * ✅ **正例（Best Practice）**：
    ```python
    # LLMLabelExtractor System Prompt 增加严格业务锚定与负向排除规则：
    "2. **严禁通用语法噪音**：绝对禁止提取编程语言或工具的通用语法特性（如 Bash 的 `set -ex`、`getopts` 参数解析、"
    "常规条件判断、标准库用法等），只提取与具体业务系统、专用组件、路径规范、状态流转和降级策略强绑定的领域知识。"
    "若片段仅为通用样板代码或无业务规则，concepts 直接返回空列表 `[]`。"
    ```
    *核心收益*：大幅削减无用概念节点数量与建边计算量，确保知识库沉淀的每一张卡片都是高含金量的私有业务资产与长尾避坑指南。
---

### Q_20：为什么核心组件（如 `agents`、`acquisition`、`intent`）要采用“顶层 `registry.py`（横向）+ 专属子包 `__init__.py`（纵向）”的双层注册架构，而不统一塞进单层注册表或顶层 `__init__.py`？

- **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度：插件注册机制、路由与分发策略、多策略组合）
- **核心疑惑**：在组件需要扩展多种业务单元以及单一单元内部又包含多种细分策略时，注册器究竟该放在独立 `registry.py` 还是 `__init__.py` 中，以及如何避免多层算法裂变污染顶层全局路由空间？
- **核心释义**：**横纵双层注册架构（Horizontal-Vertical Dual-Layer Registry）**是指将顶层平级业务组件的注册表独立隔离在 `<component>/registry.py`（横向扩展），而将单一复杂组件内部的细分策略/算法收敛到 `<component>/<sub_pkg>/__init__.py`（纵向扩展）的对称组织范式。
- **核心答案**：
  1. **防循环导入与路由隔离**：顶层核心组件（如 `ProceduralArtAgent`、`PlanAndSolveAgent`）依赖较多外部协议与服务，将顶层注册器 `AgentPluginCatalog` 独立存放在 `components/agents/registry.py` 而非 `__init__.py`，可彻底避免模块初始化时的循环导入（`ImportError`）；同时顶层目录仅暴露高层次领域节点，防止内部细粒度算法裂变污染 `CatalogRouter` 和 `LLMPlanner` 的全局路由决策空间。
  2. **子策略轻量化闭环**：末端叶子子包（如 `py_slice_strategies/`、未来的 `art_strategies/` 或 `intent/tiers/`）仅包含纯函数或轻量算法策略，无外部重型依赖，将其私有注册器（如 `PySliceStrategyRegistry`）直接写入子包 `__init__.py` 并配合 `pkgutil.iter_modules` 自发现，可实现单层外壳（如 `PythonSourceHandler`、`ProceduralArtAgent`）对内部策略裂变的完全屏蔽，同时保持全项目心智模型 100% 同构。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：
    ```python
    # 反例1：将注册器写在顶层 components/agents/__init__.py 且提前导入具体 Agent（循环导入死锁）
    # components/agents/__init__.py
    class AgentPluginCatalog: ...
    from components.agents.procedural_art_agent import ProceduralArtAgent  # 触发 ImportError

    # 反例2：把同一领域内部的多种细粒度风格全注册成平级顶层 Agent（污染全局路由与规划空间）
    @AgentPluginCatalog.register_plugin(agent_id="oil_art_agent", ...)
    class OilArtAgent: ...
    @AgentPluginCatalog.register_plugin(agent_id="ink_art_agent", ...)
    class InkArtAgent: ...
    ```
    *死穴*：顶层 `__init__.py` 提前导入具体 Agent 会与 `agent.py -> from components.agents.registry import AgentPluginCatalog` 形成循环引用；同时平级暴露过多细分算法会导致 `LLMPlanner` 候选工具列表膨胀，降低路由准确率。
  - ✅ **正例（Best Practice）**：
    ```python
    # 1. 横向扩展：顶层组件注册在独立 components/agents/registry.py
    @AgentPluginCatalog.register_plugin(agent_id="procedural_art_agent", plannable=True, ...)
    class ProceduralArtAgent(AgentProtocol): ...

    # 2. 纵向扩展：单领域内多策略收敛在专属子包 __init__.py（如 py_slice_strategies/__init__.py）
    @PySliceStrategyRegistry.register("data_model")
    def extract_data_model(tree: ast.Module, lines: List[str], rel_path: str) -> List[RawChunk]: ...
    ```
    *核心收益*：依赖方向严格单向向下，零循环导入风险；全局路由空间始终精简高内聚，新增内部子策略只需往子包丢入新文件即可自动生效，上层编排器与装配容器（`app/container.py`）零修改。

---

### Q_NEW_2：如何安全地为内部并行子智能体（Subagent）继承增强工具，同时防止其越权修改工作区？

- **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度：子智能体职责分发与工具权限隔离）
- **核心疑惑**：主智能体（如 `SkillExecutorAgent`、`LocalSandboxAgent`）拥有全量读写与 Shell 工具，若直接将主智能体的 `safe_tools` 全量透传给并行派发的 `code_explorer` 子智能体，会引发并发写文件冲突和权限失控；若完全不传，子智能体又无法使用批量检索提速工具。
- **核心答案**：必须在运行时构建工厂（`DeepAgentRuntimeFactory._prepare_subagents`）中设置只读安全工具白名单 `_SUBAGENT_INHERITED_READONLY_TOOLS`（仅包含 `builtin__read_multiple_files`、`builtin__grep_search`、`git__log`、`git__show_batch`、`git__status_diff`、`skill__read_doc`），当子智能体未显式声明 `tools` 时自动过滤注入该只读子集。若不进行白名单收敛，多个并行 `code_explorer` 子智能体在单轮并发执行时可能同时触发 `write_file` 或 `execute` 造成磁盘竞态损坏与死锁。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：在 `DeepAgentRuntimeFactory.build_worker` 中直接把主智能体的 `safe_tools`（含 `write_file`、`edit_file`、`execute`）原封不动赋给 `subagent["tools"]`，或在业务 Agent 中硬编码传入 `ToolRegistry` 内部私有工具实例。**死穴所在**：既破坏了并行调研子智能体的“纯只读”安全边界，又让上层 Agent 反向耦合了底层工具注册细节。
  - ✅ **正例（Best Practice）**：上层 Agent（如 `SkillExecutorAgent`）仅声明纯配置字典 `_CODE_EXPLORER_SUBAGENT`（省略 `tools` 字段），由 `DeepAgentRuntimeFactory._prepare_subagents` 统一按 `_SUBAGENT_INHERITED_READONLY_TOOLS` 白名单自动筛选注入。**核心收益**：实现“声明式配置 + 运行时最小权限自动继承”，多子智能体可安全地高并发读取源码，主智能体独占最终落盘写权限。

---
### Q_NEW：如何消除大型多模块仓库分析中的“单线程串行步数爆炸（GraphRecursionError）”与工具重名冲突？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：`SkillExecutorAgent` 在分析大型代码库并批量生成知识文档时，单靠主循环串联调用工具容易打满 `recursion_limit`（耗时长达 14 分钟），同时外部工具注册中心与 DeepAgents 原生工具存在命名重叠风险。
* **核心释义**：**隔离上下文并行外包（Isolated Subagent Delegation）**——主执行器通过原生 `task()` 工具将多个独立模块的只读调研并发派发给子智能体（`code_explorer`），子智能体拥有独立的步数预算与上下文窗口，主执行器仅接收提炼后的结构化摘要。
* **核心答案**：
  1. **工具注册去重与增强保留**：`DeepAgentRuntimeFactory` 接入 `AggregatedToolRegistry` 时，必须主动过滤 `_DEEPAGENTS_RESERVED_TOOL_NAMES`（`ls`、`read_file`、`write_file`、`edit_file`、`glob`、`grep`、`execute`、`task`、`write_todos`），同时完整保留 `BatchFileToolProvider`（`builtin__read_multiple_files`）与 `GitToolProvider`（`git__show_batch`）等高吞吐增强工具。
  2. **并行分治与异常映射闭环**：为 `SkillExecutorAgent` 挂载只读型 `code_explorer` 子智能体并将 `recursion_limit` 提升至 `300`；同时在 `default_exception_specs.py` 中将 `GraphRecursionError` 映射为 `agent.recursion_limit_exceeded`，一旦触顶可引导 `LLMPlanner.replan` 自动拆分为更细粒度的并行步骤。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：保留旧版 `BuiltInToolProvider`（注册 `builtin__read_file` / `builtin__run_shell`），且不配置 `internal_subagents`，让主 `SkillExecutorAgent` 串行逐个 `read_file` 扫描 20 个子模块（`recursion_limit=120`）。
    * *死穴所在*：原生 `read_file` 与 `builtin__read_file` 功能重复导致模型选择犹豫；单线程串行读满 40~50 轮直接触发 `GraphRecursionError` 且被归类为 `system.unknown_error`，`LLMPlanner.replan` 无法针对性拆分任务。
  * ✅ **正例（Best Practice）**：删除 `builtin_tools.py`，由 `BackendFactory` 提供原生单文件/沙箱工具，`BatchFileToolProvider` 提供批量读写工具；为 `SkillExecutorAgent` 配置 `internal_subagents=(code_explorer_subagent,)` 并发调研，并注册 `GraphRecursionError -> agent.recursion_limit_exceeded` 映射规则。
    * *核心收益*：多模块分析通过并发 `task()` 分摊步数与耗时（压缩 60%+ 执行时间），主上下文零源码噪音污染，极端超限也能触发 `LLMPlanner.replan` 精准细化粒度。
---
### Q_NEW：外层工作流尚未实现 `resume` 恢复链路时，工具层的动态审批（`interrupt()`）该如何设计？
归属档案：[[QA_02_Registry_And_Routing]]（中观粒度）
核心疑惑：对于 `using-okl__okl` 这类兼具只读（`resolve`）与写入（`scaffold`）的多子命令 CLI 工具，静态文件名检测无法识别写入动作；但若直接在工具内部无条件调用 LangGraph `interrupt()`，在未实现 `Command(resume=...)` 的系统中会导致任务永久挂死，该如何兼顾安全性与平滑演进？
核心释义（可选）：**渐进式状态流转控制（Progressive State Gating）** 指通过配置开关隔离“人工审批挂起”与“自动直通”两种状态流转模式，确保执行引擎在缺少外层恢复机制时不会陷入死锁。
核心答案：**将工具按“纯粹写入型”与“多子命令混合型”区分处理，并由统一的 `requires_approval` 开关控制是否触发 `interrupt()`。** 纯写入工具（如 `builtin__write_multiple_files`、`git__push`）在注册时静态挂载 `metadata={"requires_approval": self._require_approval}`，由基类执行前统一拦截；混合型 CLI 工具（如 `ScriptToolFactory` 封装的 `okl.mjs`）在运行时异步回调内部增加二次子命令检测，且仅当 `self.requires_approval=True` 且静态检查未命中时才触发 `interrupt()`。
真实正反例对比：
- ❌ 反例（Anti-Pattern）：在 `ScriptToolFactory._run_script_async` 中无条件调用 `interrupt(...)`，或在静态已标记 `requires_approval=True` 后仍在函数内部再次调用 `interrupt(...)`。**死穴**：未接通 `resume` 链路时进程永久卡死在断点；接通后会导致同一高危操作触发两次重复审批弹窗。
- ✅ 正例（Best Practice）：`ScriptToolFactory.__init__` 默认设置 `requires_approval: bool = False`（关闭挂起），待外层接通 `resume` 后全局开启为 `True`；内部动态拦截严格限定条件 `if factory_self.requires_approval and not static_requires_approval and factory_self._detect_requires_approval(script_path, script_name, args=args): decision = interrupt(...)`。**核心收益**：未实现 `resume` 前零挂起阻塞，接通后实现“静态文件名 + 动态子命令”双重精准审批且绝不重复弹窗。

---

### Q_NEW：在多层异常自愈体系中（IO 容错、网关重试、编排器 Replan、主图 RecoveryNode），各层恢复策略的职责边界如何划分？
- **归属档案**：`[[QA_02_Registry_And_Routing]]`（中观粒度）
- **核心疑惑**：当底层工具读取、模型调用或路径校验发生异常时，哪些应该就地消化、哪些应该触发重规划、哪些才应该走到主图 `recovery_node`？是否需要单独新建“恢复策略文件”？
- **核心答案**：恢复策略严禁脱离宿主模块单独建文件，必须按契约层级内聚在各自子包中，形成三级减震器：**L1 基础设施层就地消化**（存储编码容错、路径归一化、网关瞬态抽风原地重发，绝不上报）；**L2 编排层动态重规划**（仅在业务执行路径受阻需要调整子任务拆解时触发 `LLMPlanner.replan`）；**L3 主图 `recovery_node` 终态安全网**（承接可回填的结构化输出损坏 `LLMJsonRepairRecovery` 或彻底无法恢复的越权/双模型全挂降级 `UserHintFallbackRecovery`）。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：`GuardedFilesystemBackend` 遇到 Windows `GBK` 编码文件或 `outside root directory` 路径越权时直接抛出未捕获异常，一路炸穿 `tools` 节点和 `DeepAgentWorkerRunner`，迫使外层 `PlanAndSolveAgent` 耗费 6~8 分钟重新扫描全仓触发 `replan`（死穴：将底层环境杂音与可纠偏参数失误升级为全局任务重跑，造成严重时间空转）。
  - ✅ **正例（Best Practice）**：将环境与编码容错内聚在 `infra/backends/filesystem.py` 与 `encoding_fallback.py` 中（返回 `ReadResult(error=...)` 让 LLM 自主纠偏）；仅当 L1 重试耗尽或发生硬性权限阻断时，经 `default_exception_specs.py` 映射为 `model.bad_request` / `integration.path_access_denied`，交由 `recovery_node` 责任链输出友好提示并设置 `is_terminal=True` 安全终止（核心收益：95% 瞬态异常在底层 0 秒内消化，主图状态机保持极简纯净）。

---

### Q_NEW：为什么 DeepAgents 主智能体挂载的中间件默认对并发子智能体（Subagent）无效，如何实现主/子智能体运行时平权？
- **归属档案**：`[[QA_02_Registry_And_Routing]]`（中观粒度）
- **核心疑惑**：主 Agent 已经挂载了遥测、滑动窗口与路径归一化中间件，但派发 `_explorer_subagent` 或 `general-purpose` 子智能体后，控制台长达数分钟没有任何工具日志输出，且子智能体仍会触发物理路径越权或早退，原因是什么？
- **核心答案**：在 `deepagents` 框架中，传入顶层 `create_deep_agent(middleware=...)` 的中间件列表仅包裹主智能体图，不会自动透传给内部子智能体（Subagent 处于无中间件“裸跑”状态）。必须在编译装配阶段（`infra/deepagent/subagents.py`）为每个子智能体显式构建独立的洋葱中间件链，且对有状态中间件（如维护 `_round_counter` 的 `DeepAgentTelemetryMiddleware`）按 `worker_name/subagent_name` 命名空间隔离实例化。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：仅在 `create_deep_agent(middleware=middlewares)` 挂载中间件，或直接把主智能体的同一个 `DeepAgentTelemetryMiddleware` 实例引用复用到 4 个并发子智能体字典中（死穴：前者导致子智能体黑盒运行、无法享受窗口折叠与路径清洗；后者导致并发子智能体间 `_round_counter` 竞态混乱且日志无法区分归属）。
  - ✅ **正例（Best Practice）**：在 `infra/deepagent/subagents.py` 中抽出统一的 `build_worker_middlewares(scoped_name=...)` 工厂函数，为每个子智能体注入专属作用域名称（如 `local_sandbox_agent/_explorer_subagent`）的独立遥测实例 + 共享无状态窗口压缩与路径清洗中间件 + `AGENTS.md` 契约（核心收益：子智能体执行轨迹实时可见，首次仓库探索耗时从 462s 降至 287s，提速 ~38%）。
---

### Q_NEW：为什么解决文件编码崩溃与上下文窗口膨胀后，Subagent 反而出现“无限探索强迫症”（跑满 48 轮、236 条消息），如何实施代码级轮次预算硬熔断？
- **归属档案**：`[[QA_02_Registry_And_Routing]]`（中观粒度）
- **核心疑惑**：在修复了 Windows `GBK` 解码崩溃并接入 `DeepAgentContextWindowMiddleware` 滑动窗口折叠后，为什么 `_explorer_subagent` 反而连续运行了 48 轮（累积 236 条消息）仍不收手交卷？
- **核心释义**：**预算熔断与工具剥离（Budget Circuit Breaker & Tool Stripping）**是指在自主智能体达到预设推理轮次上限（`max_rounds`）的最后一轮，通过中间件动态清空 `ModelRequest.tools` 列表并注入最高优先级收尾指令，从物理层面上强制模型停止调用工具并立刻输出最终汇总报告的硬控制机制。
- **核心答案**：这是典型的“解除底层异常与上下文容量瓶颈后，必须同步补齐执行预算天花板”的架构规律。此前因为 `GBK` 报错或上下文撑爆，子智能体在半路就崩溃或截断早退了；当底层 IO 零报错且滑动窗口持续释放上下文空间后，若仅靠提示词“最多执行 5 轮”等软约束，模型在面对大量源码文件时会陷入“读完一个引用又发现下一个文件”的穷尽式强迫症，直到耗尽 LangGraph 默认递归限制（80~100 步）。必须在 `DeepAgentContextWindowMiddleware` 中增加 `max_rounds` 硬熔断（子智能体 `8` 轮、主智能体 `35` 轮），在到达阈值时通过 `request.override(tools=[], ...)` 物理剥离工具权限，强制其当轮交卷。
- **真实正反例对比**：
  - ❌ **反例（Anti-Pattern）**：仅在 `_explorer_subagent` 的 `system_prompt` 中写“最多 5 轮工具调用预算”软提示词，且依赖外层 `DeepWorkerSpec.recursion_limit=80` 作为唯一兜底（死穴：递归限制高达 80~100 步且触发时直接抛出 `GraphRecursionError` 导致前功尽弃；单兵子智能体跑满 48 轮消耗 15+ 分钟，完全丧失多路并发分治意义）。
  - ✅ **正例（Best Practice）**：在 `DeepAgentContextWindowMiddleware` 中引入 `max_rounds` 硬熔断（`subagents.py` 为主智能体配置 `max_rounds=35`、子智能体配置 `max_rounds=8`），当 `_round_count >= max_rounds` 时自动清空 `tools=[]` 并注入 `[SYSTEM HARD STOP]` 交卷指令，同时在子智能体 `description` 中引导主智能体按目录并发派发多个实例（核心收益：单兵子智能体探索被严格锁死在 8 轮 / ~2 分钟内并保证完整输出结构化报告，零 `GraphRecursionError` 崩溃）。
---


### Q_NEW：同为捕获网关 400 截断异常的多个恢复策略（分片生成、ToolCall 精简重发、瞬态 400 重试），如何在责任链管线中避免冲突与无效重试？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：ChunkedStructuredFallbackStrategy、ToolCallChunkingNudgeStrategy 与 TransientGateway400RetryStrategy 都监听 400 BadRequestError 及 "Unterminated string" 特征，若路由顺序或边界条件不当，会导致策略互相抢占或降级失败后退回无效的全量重发。
* **核心释义**：职责细分责任链（Specialized Chain of Responsibility）是指在策略管线中按“专有场景优先、通用兜底在后”排列策略，并通过上下文状态守卫（如 ctx.scene 与 ctx.attempt）严格隔离各策略的接管边界。
* **核心答案**：多策略共存时绝不能仅靠异常类型做宽泛匹配，必须遵循“场景维度（ctx.scene）+ 结构特征 + 重试阶段（ctx.attempt）”三重正交路由原则。将高确定性的载荷改写/拆解策略排在 DEFAULT_MODEL_RECOVERY_ORDER 最前端，并限制通用重试策略仅在首轮原始请求失败（ctx.attempt == 0）时生效，从而防止前置分片降级失败后控制权顺延给通用重试策略再次重发超长全量请求。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 DEFAULT_MODEL_RECOVERY_ORDER 中将 transient_gateway_400_retry 排在最前面，且 TransientGateway400RetryStrategy.can_handle 未检查 ctx.attempt > 0。（死穴：大型结构化输出与子代理并发多文件 write_file 每次失败都会先被通用 400 策略拦截并原样重发一次，且当后续降级策略因网络波动失败时还会退回全量请求再次死循环）。
	* ✅ **正例（Best Practice）**：在 infra/llm/registry.py 中严格按 chunked_structured_fallback（限定 scene == "structured_output" 且含 List[BaseModel]）-> tool_call_chunking_nudge（限定 scene == "bind_tools"）-> transient_gateway_400_retry（限定 ctx.attempt == 0）-> backup_model_failover 的顺序装配管线。（核心收益：各策略职责互斥且按精准度递减接力，零冗余重试）。
 
---
### Q_NEW：四级层级键预算解析器（Level 0 ~ Level 3）的回退逻辑是什么？为什么规划期（相位 1）容易发生预算退化？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：`BudgetResolver` 是如何按 `level_0` 到 `level_3` 逐层解析任务预算的？为什么规划期（相位 1）在无历史经验卡时没有命中 `level_2` 种子，反而退化落入了最宽松的 `level_3` 静态兜底表？
* **核心释义**：四级层级键责任链（Four-Tier Hierarchical Budget Chain）是指按照“细键经验卡（Level 0）→ 粗键经验卡（Level 1）→ 人工策略种子（Level 2）→ 静态全局兜底（Level 3）”优先级升序查找，并结合置信度/样本量门禁进行降级回退的路由分发机制。
* **核心答案**：`BudgetResolver._resolve` 按 `level` 升序遍历已注册的 `BudgetCardSource`：相位 1（规划前，无计划结构）跳过 `level_0`，从 `level_1` 开始查询；若查到的动态卡片未过门禁（`confidence < 0.7` 或 `sample_size < 20`）则丢弃并继续回退至 `level_2`（无需门禁的冷启动策略种子），全未命中则落入 `level_3` 静态兜底。相位 1 退化落入 `level_3` 的根因在于：无计划结构时 `effective_complexity(None, None)` 默认返回 `"medium"`，当 `PolicySeedSource`（`level_2`）中仅配置了 `("complex_plan", "high")` 而缺少 `"medium"` 条目时，查空穿底跌入了 `level_3`。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：规划期 `resolve_for_intent` 拿着默认 `"medium"` 去查 `PolicySeedSource`，未命中时直接放弃并穿底落入 `level_3`（24 轮 / 8 接力）；或者为了修补去修改 `BudgetResolver` 核心状态机。（死穴：破坏解析器开闭原则，且导致规划期预算过于宽松、首棒熔断偏晚）。
  * ✅ **正例（Best Practice）**：保持 `BudgetResolver` 零改动，在 `PolicySeedSource.lookup` 责任链节点内部自治实现粗键复杂度降级（当 `(intent, complexity)` 未命中且 `task_type == intent` 时，按 `("high", "medium", "low")` 顺序回退匹配该意图已有的种子卡）。（核心收益：符合责任链自治原则，规划期即可精准命中 `level_2` 策略参数）。

---
### Q_NEW：当日志同时命中多个故障大类（级联报错）或仅命中通用噪声词时，如何设计兼顾确定性与容错性的多级路由消歧策略？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：单条构建日志常同时包含上游根因（如 OOM 强杀、依赖缺失）与下游派生报错（如编译/链接失败），纯靠 LLM 猜测跨模块因果链极易产生幻觉；而遇到 `Timeout`、`exit 137` 等多义噪声时直接走 LLM 又会导致高昂的延迟与成本。
* **核心释义**：双路正则激活与 DAG 拓扑剪枝路由（Dual-Track Regex Activation & DAG Topology Pruning）是指通过“高区分度指纹单射直达 → 有向无环图上游根因剪枝 → 局部滑窗共现降级 → 未知切片在线兜底”的四级确定性路由链机制。
* **核心答案**：将轻量 FrameNet 思想落地为四级路由状态机：1）双路扫描错误切片，若仅命中单一 `problem_type` 的高区分度指纹，直接 `DIRECT_LOCKED`；2）若命中复数 `problem_type`，优先查询 `relations` 有向无环图（DAG），裁剪存在上游 `Causative`/`Precedes` 路径的下游派生类；剪枝后剩唯一根因则升级锁定，若仍剩多个无因果关联大类则放弃猜测，按首现行号升序输出扁平 `CASCADE_CANDIDATES` 待审卡；3）若无强指纹命中，在 `window_lines` 局部滑窗内执行弱词池共现组合匹配（`COOCCURRENCE_FALLBACK`）；4）均未命中时走 `UNKNOWN_NEEDS_AI` 触发在线低置信推演与提案落盘。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：把全量万行日志直接喂给 LLM 让其自由推理跨模块因果链，或对 `Timeout`、`No such file` 等单点多义词直接映射固定故障类别。（死穴：全量日志超上下文且 LLM 级联归因幻觉率高，单点多义词触发大量误报）。
  * ✅ **正例（Best Practice）**：利用静态 `relations` DAG 确定性剪枝明确因果派生项，无因果边则诚实降级为扁平人工待审卡；将多义词严格隔离进 `low_discriminative_pool`，仅在局部滑窗共现成立时降级激活。（核心收益：兼具因果可解释性与零幻觉边界防御，大幅压缩 LLM 调用频次）。
* **压缩词**：
  * 问题描述：`级联报错因果幻觉 (Cascade Causal Hallucination)` 、 `多义噪声误路由 (Ambiguous Noise Misrouting)`
  * 核心答案：`DAG 上游根因剪枝 (DAG Upstream Root-Cause Pruning)` 、 `级联扁平收口 (Flat Cascade Fallback)` 、 `局部滑窗共现路由 (Local-Window Co-occurrence Routing)`

---

### Q_NEW：在 DAG 调度器的检查点恢复（Checkpoint Recovery）与重规划（Replan）场景下，如何防止同会话新计划误复用历史已完成步骤导致的“假完成”死锁？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：同一 `session_id` 下发起多轮 `/plan` 或触发 `is_replan` 时，新生成的计划步骤编号（`step_id=1..N`）若直接复用 SQLite 中按 `(session_id, step_id)` 索引的历史已完结检查点，会导致调度器跳过所有 Worker 执行并瞬间返回 `COMPLETED`。
* **核心释义**：计划版本与生命周期门控（Plan-Version & Lifecycle Gating）是指在断点恢复阶段对计划重规划标记、步骤完结度及步骤描述一致性进行前置校验，隔离不同轮次计划状态流转的控制机制。
* **核心答案**：在 `DagTaskDispatcher._restore_state` 中执行两道拦截门控：(1) 若 `plan.is_replan` 为 `True`，直接返回空状态强制重新执行，禁止加载上一版计划的残留检查点；(2) 若从存储中加载的检查点数量等于当前计划总步数（`len(persisted) == len(plan.steps)`），判定为同会话下的全新完结后轮次，同样跳过恢复。同时，在 `execute` 循环内的异常重规划（`replan`）分支中，必须比对新旧步骤的 `description`，仅保留描述未发生变更的已完成记录，强制重跑已修改的步骤。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 `execute` 生成新 `plan` 后无条件调用 `load_checkpoints(context.session_id, [s.step_id for s in plan.steps])`，且在 `replan` 后原样保留 `prior_completed=completed`。（死穴：同会话重规划的 `step_id` 与历史记录碰撞，导致调度器 0 秒恢复旧结果，物理落盘等新动作完全不执行）。
  * ✅ **正例（Best Practice）**：在 `_restore_state` 入口显式拦截 `is_replan=True` 与全量已完结检查点集合，并在 `replan` 回调后基于 `{s.step_id: s.description}` 过滤 `completed` 字典。（核心收益：进程异常崩溃后的真断点续传依然有效，同会话多轮重规划与步骤改写 100% 真实触发执行）。
* **压缩词**：
  * 问题描述：`检查点键空间碰撞 (Checkpoint Key Collision)` 、 `状态机假完成短路 (Stale-State Short-Circuit)`
  * 核心答案：`重规划状态隔离门控 (Replan State Isolation)` 、 `步骤语义指纹比对 (Step-Description Diffing)`
---

### Q_NEW：在多级动态预算路由（Budget Resolve）与上下文控熵剪切（Context Window Trimming）架构中，如何防止阈值倒挂引发的“失忆重读”与 Prefix Cache 全失效？
* **归属档案**：[[QA_02_Registry_And_Routing]]（中观粒度）
* **核心疑惑**：当策略卡片（`budget_policy.json`）中的 `max_context_bytes` 远小于单轮并发工具读取增量（`max_parallel_reads * max_read_file_chars`），且 `tool_msg_threshold` 过低时，上下文窗口会在 1~2 轮内触顶并频繁折叠历史消息，导致大模型反复重读同一批文件且 KV Cache 命中率归零。
* **核心释义**：吞吐量对齐的窗口水位控制（Throughput-Aligned Window Watermark Control）是指根据单轮最大并发数据增量与模型输出上限，协同配置策略卡片中的上下文字节上限、工具消息保留阈值与递归步数预算的路由调控策略。
* **核心答案**：(1) 将重型读写任务的 `max_context_bytes` 从 32KB/48KB 提升至 192KB~256KB（折合 48K~64K tokens），确保能够完整容纳 4 路并发读取（`4 * 8000 chars`）的多轮探索历史，消除高频控熵剪切；(2) 将 `tool_msg_threshold` 上调至 4096 字节，保护完整代码片段不被误折叠；(3) 在 `budget_policy.json` 中补齐动态子类签名（如 `complex_plan/write|2-3`）的 `medium` 与 `high` 梯度卡片，避免复杂度漂移（Complexity Drift）导致降级错配或窗口倒挂；(4) 同步放大 `executor.max_tokens`（至 4096）与全局 `recursion_limit`（至 160，大于 `36 * 4`），防止长输出截断与递归保护误杀。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：主配置设为 192KB，但策略文件 `budget_policy.json` 中复杂写任务硬编码为 `max_context_bytes: 49152`、`tool_msg_threshold: 500`，且缺失 `medium` 档位卡片。（死穴：简单任务拿到 192KB 窗口而复杂任务被锁死在 48KB，模型每两轮遗忘已读文件，单任务轮次飙升至 124 次且缓存命中率为 0%）。
  * ✅ **正例（Best Practice）**：按任务复杂度建立 64KB→128KB→192KB→256KB 梯度配额，显式覆盖所有细粒度签名卡片的 `medium/high` 档位，并使上下文上限满足单轮最大并发读取量的 6~8 倍冗余。（核心收益：单次复杂任务 LLM 调用次数下降 80%，消除中间前缀扰动以恢复 KV Cache 复用能力）。
* **压缩词**：
  * 问题描述：`预算配额梯度倒挂 (Budget Quota Inversion)` 、 `高频剪切失忆循环 (High-Frequency Trimming Amnesia)` 、 `前缀缓存抖动失效 (Prefix Cache Thrashing)`
  * 核心答案：`并发吞吐量对齐配额 (Concurrency-Aligned Quota)` 、 `细粒度签名梯度路由 (Fine-Grained Signature Routing)`
---

