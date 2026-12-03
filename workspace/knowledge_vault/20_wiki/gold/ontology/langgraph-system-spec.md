---
type: system-architecture
view: contract
title: Langgraph Agent System SPEC
updated: 2024-05-20
sources:
  - path: main.py:start_server()
  - path: graphs/master_graph.py:build_master_agent_graph()
  - path: graphs/state.py:MasterAgentState
  - path: components/internal_knowledge/protocols.py:InternalKnowledgeEngineProtocol
  - path: config/system_config.py:AgentSystemConfig
  - path: api/server.py:create_app()
tags:
  - spec
  - five-view-model
  - langgraph
aliases:
  - Langgraph 系统架构规范
  - Agent System Blueprint
---

# Langgraph Agent System SPEC

本文档是 Langgraph 智能体系统的**唯一权威架构契约**，基于五视图模型（用例/逻辑/实现/运行/契约）定义系统边界、核心组件交互协议与数据流转规则。所有下游知识库页面必须通过双向链接锚定本 SPEC 中的对应实体。

## 1. 用例视图 (Use Case View)

系统对外提供两类核心交互能力：

- **同步对话**：`POST /v1/agent/chat` → 返回完整 `ChatTurnResponse`
- **流式对话**：`POST /v1/agent/chat/stream` → SSE 打字机协议推送 `StreamEvent`
- **健康探针**：`GET /health` → 就绪状态检查

> [!important] 入口契约
> 所有 HTTP 请求经 `api/middlewares.py` 注入 `trace_id`，超时由 `ServerConfig.request_timeout_seconds` 统一管控。

## 2. 逻辑视图 (Logical View)

### 2.1 4+1 主控状态图拓扑

系统核心为 `build_master_agent_graph()` 构建的 LangGraph 状态机，永久固定拓扑如下：

```mermaid
graph TD
    START --> intent_recognition
    intent_recognition -->|正常| routing
    intent_recognition -->|异常| recovery_node
    routing -->|正常| execution
    routing -->|异常| recovery_node
    execution -->|正常| END
    execution -->|异常| recovery_node
    recovery_node -->|自愈成功且还原产物| routing
    recovery_node -->|仅恢复环境| intent_recognition
    recovery_node -->|熔断或不可恢复| END
```

四个核心节点标识：
- `intent_recognition`：意图识别（含 entry_middlewares 洋葱层）
- `routing`：路由决策
- `execution`：多态 Agent 执行（含 execution_middlewares）
- `recovery_node`：自愈闭环（带熔断计数器 `_recovery_attempts`）

### 2.2 内部知识引擎闭环

`InternalKnowledgeEngineProtocol` 定义四阶闭合回路：

1. **运用 (Application)**：`resolve()` → 评估问题求解结果，产出 `remaining_gap`
2. **采集 (Acquisition)**：`acquire()` → 按 `SourceURI` 截取原子 `Information`
3. **组织 (Organization)**：`organize()` → 过滤→特征提取→关系建模→本体聚拢
4. **存储 (Storage)**：`save()` / `retrieve()` → 持久化与记忆召回

全链路以 `PipelineEnvelope` 为唯一传输载体（黑板模式）。

## 3. 实现视图 (Implementation View)

### 3.1 分层目录契约

| 层级 | 目录 | 职责边界 |
|------|------|----------|
| API 接入层 | `api/` | HTTP 端点、中间件注册、SSE 流适配 |
| 应用编排层 | `app/` | DI 容器、LLM 工厂、韧性管线 |
| 组件库 | `components/` | 可插拔业务组件（agents/intent/knowledge/planning/recovery/routing） |
| 图定义层 | `graphs/` | LangGraph 状态图、节点工厂、守卫、中间件 |
| 基础设施层 | `infra/` | MCP、向量存储、观测性、工具注册、异常映射 |
| 协议层 | `protocols/` | 纯抽象接口（DIP），零实现依赖 |
| 配置层 | `config/` | Pydantic Settings + JSON 混合配置加载 |
| Schema 层 | `schemas/` | 跨层数据传输对象（Pydantic BaseModel） |

### 3.2 关键实现约束

- **依赖倒置**：所有组件通过 `protocols/` 接口交互，禁止直接 import 实现类
- **状态增量更新**：`MasterAgentState` 使用 `total=False`，各节点仅返回自己负责的字段
- **消息隔离**：`extract_domain_context_from_state()` 将 LangChain `AnyMessage` 转换为内部 `Message`，防止框架类型泄漏

## 4. 运行视图 (Runtime View)

### 4.1 启动序列

1. `main.py:start_server()` 加载 `.env` + `agent_settings.json`
2. `AgentSystemConfig.load_from_json()` 合并环境变量覆盖（`SERVER_*`, `KNOWLEDGE_*`, `OPENAI_*`）
3. `create_app()` 创建 FastAPI 实例，注册 lifespan 钩子
4. Lifespan startup：初始化 MCP ClientManager、日志观测组件
5. Uvicorn 拉起 ASGI 服务（host/port/workers 由 `ServerConfig` 驱动）

### 4.2 运行时配置热区

| 配置项 | 来源 | 说明 |
|--------|------|------|
| `server.host/port` | JSON + `SERVER_*` env | 网关绑定地址 |
| `llm_profiles.*.api_key` | JSON + `OPENAI_API_KEY` | 大模型密钥（SecretStr） |
| `internal_knowledge.vault_root` | JSON + `KNOWLEDGE_VAULT_ROOT` | 知识库 Markdown 仓库绝对路径 |
| `exception_handling.max_failover_attempts` | JSON only | 模型 failover 上限 |

## 5. 契约视图 (Contract View)

### 5.1 Frontmatter Schema 强制字段（Tier 1）

所有知识库页面必须包含：

```yaml
type: <enum: system-architecture|component|flow|data-entity|deployment-unit>
view: <enum: use-case|logical|implementation|runtime|contract>
title: <string>
updated: <YYYY-MM-DD>
sources: <list[path:func()]>  # 不带行号
tags: <list[string]>
```

### 5.2 双向链接契约

以下关系边必须双向可达（正文 wikilinks 为真相源）：

| 源页面 | 关系 | 目标页面 |
|--------|------|----------|
| [[langgraph-system-spec]] | producer-of | [[master-agent-state]] |
| [[langgraph-system-spec]] | governs | [[internal-knowledge-engine]] |
| [[master-graph-flow]] | depends-on | [[langgraph-system-spec]] |
| [[agent-application]] | implements | [[agent-runtime-protocol]] |

### 5.3 增量写入约束

- 新增页面仅追加，不修改已有页
- 每次写操作追加 `knowledge_vault/log.md`
- `global-synthesis` 阶段方可重写 `index.md` 与本 SPEC

## 6. 页面蓝图索引

| 页型 | 视图 | 文件名 | 状态 |
|------|------|--------|------|
| system-architecture | contract | `langgraph-system-spec.md` | ✅ 本页 |
| flow | logical | `master-graph-flow.md` | 🔲 待生成 |
| component | implementation | `internal-knowledge-engine.md` | 🔲 待生成 |
| data-entity | runtime | `master-agent-state.md` | 🔲 待生成 |
| deployment-unit | runtime | `agent-application.md` | 🔲 待生成 |
| component | implementation | `agent-runtime-protocol.md` | 🔲 待生成 |

> [!warning] 证据诚实声明
> 本 SPEC 所有 `sources` 均指向真实存在的函数/类定义。未验证的行为不在本文档描述范围内。
