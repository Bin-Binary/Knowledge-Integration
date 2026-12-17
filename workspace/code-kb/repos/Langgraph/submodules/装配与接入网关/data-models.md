---
title: 装配与接入网关
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/api/server.py:chat_turn_endpoint()
  - repos/Langgraph/app/assembly/registry.py:AssemblyContext
  - repos/Langgraph/schemas/integration.py:IntegrationManifest
confidence: medium
status: active
---

# 数据模型：装配与接入网关
> 本子模块的数据模型分三类：**HTTP 请求/响应模型**（接入面）、**装配上下文与配置模型**（装配面）、**被装配对象清单**（装配产物）。

## 接入面模型（`api/`）
| 模型 | 归属 | 关键字段 | 说明 | 置信度 |
|---|---|---|---|---|
| `ChatTurnResponse` | `api/server.py`（`response_model`） | 会话标识、本轮回复内容、状态/错误信息（字段以源码为准） | `/v1/agent/chat` 的响应模型；流式端点不使用该模型 | 高（模型名确证，字段为中） |
| 对话请求体模型 | `api/server.py` | 会话标识、用户输入、可选配置覆盖 | 两个 chat 端点共用同一语义 | 中 |
| SSE 事件载荷 | `api/server.py` + `AgentApplication.astream_turn` | 事件类型（进度/token/工具/结束）、事件数据 | 由 `_pump_graph` 与 `_pump_progress` 两路泵产出并合并 | 中 |
| 可观测性快照/报告 | `api/ops_router.py` | 运行期指标与熵值等统计项 | `/v1/ops/observability/{inspect,report}` 的输出 | 中 |

## 装配面模型（`app/`）
| 模型 | 归属 | 语义 | 生命周期 | 置信度 |
|---|---|---|---|---|
| `AssemblyContext` | `app/assembly/registry.py` | 阶段共享上下文：`sys_cfg`（系统配置）、`biz_cfg`（业务配置）、`services`（已装配对象字典） | 装配期一次性构造，随进程存活 | 高 |
| `services` 服务字典 | 同上 | 键 → 已装配对象；已知键含 `adapters`、`exception_mapper`、`recovery_manager`、`intent_recognizer`、`router`，以及后续阶段的工具/代理/规划相关键 | 装配期写入，运行期只读 | 高（前 5 键确证，其余中） |
| `AgentApplication` 实例 | `app/application.py` | 门面对象：持有已编译双图与容器字段，提供 `invoke_turn`/`ainvoke_turn`/`astream_turn` | 进程级单例（按启动构造） | 高 |
| 配置模型（system / business / pipeline 等） | `config/` | 装配参数来源（模型供应商、并发、预算默认值、路由阈值等） | 启动期加载 | 高（归属）／字段中 |

## 被装配对象清单（装配产物）
| 装配阶段（priority） | 产出对象（节选） | 归属子模块 |
|---|---|---|
| `core_infra`(10) | 适配器池 `adapters`、`RegistryExceptionMapper`、`CompositeRecoveryManager`、`HybridIntentRecognizer`、`CatalogRouter` | 基础设施适配层 / 领域能力组件 |
| `knowledge_and_bus`(20) | 知识引擎（`create_default_knowledge_engine`）、`AsyncEventBus` 与 `EventBusCatalog`、`BudgetReflectionAgent` | 领域能力组件 / 基础设施适配层 |
| `tools_and_integrations`(30) | `McpClientManager`、`SkillCatalog`、`AggregatedToolRegistry`、`IntegrationManifest` 载入结果 | 基础设施适配层 |
| `agents_and_pool`(35) | `AgentPluginCatalog`、`AgentRegistry`、`DeepAgentPool`、池化通用子代理 | 领域能力组件 / 基础设施适配层 |
| `planning_pipeline`(40) | 规划器、DAG 分发器、预算解析器（`build_budget_resolver`） | 领域能力组件 / 配置与预算治理 |

## 数据流与存储
- 装配产物**全部在内存**，不落库；唯一持久化副产物是运行期数据目录（检查点 SQLite、`user_memory`、向量库），由 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 负责。
- 更完整的字段级定义见 [[repos/Langgraph/data-models]]；请求/响应契约见 [[repos/Langgraph/api-surface]]。
