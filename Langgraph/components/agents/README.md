# 执行智能体组件（Agents）

## 1. 架构总览

执行环节负责承接路由层（`CatalogRouter`）与规划层（`PlanAndSolveAgent`）分发的业务子任务，是智能体系统的**动作落地层**。
采用**“宏观编排与原子执行分离”**的架构原则，并通过**“横向插件目录 + 纵向子策略包”**实现高内聚扩展。

```text
┌─────────────────────────────────────────────────────────────────────────┐
│  Orchestration   CatalogRouter / PlanAndSolveAgent（宏观编排与检视层）   │
│                  意图路由 / DAG 任务拆解 / 并发调度 / 异常 Replan 自愈    │
├─────────────────────────────────────────────────────────────────────────┤
│  Horizontal      AgentPluginCatalog & AgentRegistry（横向组件注册中心）   │
│                  @register_plugin(agent_id, plannable=...)              │
│                  discover() 自发现 + 运行时实例池隔离                    │
│                  变更频率：中（新增独立垂直业务领域时扩展）                │
├─────────────────────────────────────────────────────────────────────────┤
│  Vertical        <domain>_strategies/（纵向子策略注册中心，按需扩展）     │
│                  注册器写在子包 __init__.py 中，屏蔽内部算法裂变          │
│                  变更频率：高（同一领域内新增渲染器/生成器/规则时扩展）   │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 目录结构

```text
components/agents/
├── __init__.py                        ← 保持极简，严禁放置注册器以防循环导入
├── README.md                          ← 本文件（执行层架构与开发契约）
├── registry.py                        ← 横向组件注册中心（AgentPluginCatalog / AgentRegistry）
├── general_chat_agent.py              ← 通用语言合成节点（问答、总结、推理）
├── plan_solve_agent.py                ← 复杂任务 DAG 编排器（plannable=False）
├── procedural_art_agent.py            ← 垂直领域原子节点示例（程序化物理渲染）
└── <domain>_strategies/               ← [按需] 某复杂领域的纵向子策略包
    ├── __init__.py                    ← 私有子策略注册中心（复刻 py_slice_strategies 范式）
    └── ...                            ← 具体算法/渲染器/工具实现
```

---

## 3. 编排层与原子执行器的职责边界

为避免上下层逻辑冲突与套娃循环，系统严格划分**宏观编排器**与**原子执行器（Atomic Worker）**的边界：

| 职责维度 | 宏观编排层 (`PlanAndSolveAgent` / `Router`) | 通用合成节点 (`GeneralChatAgent`) | 垂直领域原子节点 (`plannable=True`) |
| :--- | :--- | :--- | :--- |
| **多步任务拆解与 DAG 规划** | **负责**（制定执行蓝图） | **不做** | **不做**（专注完成当前原子子任务） |
| **失败重规划与检视循环** | **负责**（捕获异常并触发 `replan`） | **不做** | **不做**（异常直接上抛交由上层决策） |
| **知识库检索** | **优先负责**（填充 `context.rag_context`） | **消费为主** | **消费为主**（仅当 `rag_context` 为空时轻量兜底） |
| **核心不可替代动作** | 全局调度与多步结果汇总 | 自然语言推理、改写与沟通 | **领域 DSL 编译 + 确定性引擎执行** |

---

## 4. 垂直领域原子执行器标准作业模型（Domain Worker SOP）

所有垂直领域原子执行器（`plannable=True`）的核心定位，是将上层路由分发的通用“自然语言/抽象意图”，精准翻译并执行为“特定垂直领域的硬核确定性动作”。为与通用对话合成节点（`GeneralChatAgent`）形成本质区分并避免与宏观编排器发生职责重叠，其内部实现严格收敛为以下 **3 个专有阶段**：

```text
[自然语言请求 + RouteContext]
       │
       ▼
1. 领域专有知识召回（可选/轻量，优先复用上层 context.rag_context）
   ├─ 上下文消费优先：若上层路由或检索阶段已填充 `context.rag_context`（如已召回 `gold/` 领域规范），
   │  执行器直接读取并遵循该上下文，禁止重复触发全量检索；
   └─ 独立调用兜底：仅当 `context.rag_context` 为空（如被直连点名调度）且当前领域强依赖特定知识资产时，
      调用 `knowledge_engine.fast_retrieve()` 执行一次毫秒级定向检索兜底。
       │
       ▼
2. 领域 DSL 编译（Domain-Specific Compilation）
   └─ 承担通用对话模型无法替代的结构化收口职责：调用 `StructuredLLMProtocol.generate_structured()`，
      强制将模糊的用户意图与领域规范，编译为强类型的垂直领域数据结构（Pydantic Schema / DSL，
      如图形学渲染配方、流水线配置契约、AST 变更描述），将概率性自然语言转化为可校验的工程参数。
       │
       ▼
3. 领域引擎执行（Deterministic Engine Execution）
   └─ 调用纯代码领域的确定性执行引擎（如 NumPy/Pillow 物理渲染器、配置编译器、源码分析器或外部 CLI/API），
      在非阻塞线程/协程中将编译后的 DSL 参数落地为确定的物理产物（图像文件、配置代码、结构化状态），
      彻底隔离大模型幻觉，并封装为标准 `AgentResponse` 交付。
```

---

### 4.1 领域数据模型（DSL）与确定性引擎的存放规范

领域数据结构（Pydantic DSL）与确定性执行引擎的存放位置，统一遵循**“内聚 vs 共享”的复用半径就近原则**，避免过早抽象与目录污染：

* **领域数据模型（DSL）归属决策**

| 模型用途与可见范围 | 推荐存放位置 | 命名约定 | 示例 |
| :--- | :--- | :--- | :--- |
| **单 Agent 私有编译契约**<br>（仅本文件内约束 LLM 输出，外部只看 `AgentResponse`） | `components/agents/<domain>_agent.py` | 私有下划线前缀 `_XxxSchema` | `_DirectReplySchema`、`_ProceduralPaintingRecipe` |
| **单领域多策略共享 DSL**<br>（仅本领域子包内多个渲染器/工具共用） | `components/agents/<domain>_strategies/schemas.py` | 公开大驼峰 `XxxSpec` | `PaintingRecipe`、`BrushLayerSpec` |
| **全局跨层契约**<br>（API 入参、存储落盘、多组件流转） | `schemas/<domain>.py` | 公开大驼峰 `XxxModel` | `AgentResponse`、`PipelineEnvelope` |

* **确定性执行引擎归属决策**

| 引擎复用半径与复杂度 | 推荐存放位置 | 演进时机与示例 |
| :--- | :--- | :--- |
| **单 Agent 专属轻量内核**<br>（仅被当前一个 Agent 调用，无其他模块复用） | `components/agents/<domain>_agent.py` 内部<br>（私有函数/类，加 `_` 前缀） | **起步期首选**：如 `_sync_render_painting`，跟随 Agent 高内聚，零文件膨胀。 |
| **单领域多算法引擎族**<br>（同一垂直领域裂变出多种算法/风格实现） | `components/agents/<domain>_strategies/`<br>（子包 `__init__.py` 放私有注册器） | **膨胀期抽离**：代码超过 ~200 行或新增第 2 种以上实现风格时平滑下沉。 |
| **全局跨组件通用引擎**<br>（API 路由、定时任务或知识库组件也直接调用） | `infra/` 或独立 `components/<engine>/` | **平台期提升**：如通用 Git 客户端、AST 解析器、DB 执行器等基础设施。 |

---

## 5. 扩展指南

### 5.1 横向扩展：新增独立业务 Agent

1. 在 `components/agents/` 下新建 `<domain>_agent.py`。
2. 实现 `AgentProtocol`（`agent_id`、`run`、`stream`），并使用装饰器注册：

```python
@AgentPluginCatalog.register_plugin(
    agent_id="my_domain_agent",
    description="清晰描述该 Agent 的适用场景与输入输出能力（供路由器与规划器检索）",
    plannable=True,
    default_llm_role="executor",
)
class MyDomainAgent(AgentProtocol):
    ...
```

3. **无需手动 import**：启动时 `AgentPluginCatalog.discover()` 会通过 `pkgutil.iter_modules` 自动扫描并发现该模块。
4. 在 `app/container.py` 中完成依赖注入并注册进运行时 `AgentRegistry`。

### 5.2 纵向扩展：单领域内部多策略裂变

当某个垂直 Agent 内部需要支持多种实现算法（例如 `ProceduralArtAgent` 需支持 `oil_impasto` 油画厚涂、`chinese_ink` 水墨晕染、`bauhaus_geo` 几何构成）时：

- **禁止**将其注册为多个顶层 Agent（避免污染全局路由空间）。
- **规范做法**：在 `components/agents/` 下新建子包（如 `art_renderers/`），将私有注册器写在 `art_renderers/__init__.py` 中（完全同构于 `acquisition/handlers/py_slice_strategies/__init__.py`），由顶层 Agent 作为统一外壳按需解析调度。

---

## 6. 联动与工程约束

1. **禁止循环导入**：顶层注册器必须独立存放在 `components/agents/registry.py` 中，`components/agents/__init__.py` 严禁定义注册类或提前导入具体 Agent 模块。
2. **禁止自递归调度**：任何编排类 Agent（如 `PlanAndSolveAgent`）必须声明 `plannable=False`，且在运行时拦截 `target_node == self.agent_id` 的递归调用。
3. **非阻塞异步铁律**：凡涉及 CPU 密集型计算（如图像处理、大规模 AST 解析）或同步磁盘 I/O 的确定性引擎，在 `run()` / `stream()` 中**必须通过 `await asyncio.to_thread(...)` 卸载至线程池执行**，严禁阻塞 FastAPI/Uvicorn 主事件循环。
4. **双模执行一致性**：所有 Agent 应通过统一的内部异步生成器（`_execute_with_stream`）同时支撑 `stream()`（实时吐出 `AgentStep` / `AgentToken`）与 `run()`（消费流并提取最终 `AgentResponse`），确保两种调用模式下状态与逻辑 100% 一致。
