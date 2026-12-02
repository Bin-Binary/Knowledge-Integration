---
type: deployment-unit
view: runtime
title: Agent Application
updated: 2024-05-20
sources:
  - path: app/application.py:AgentApplication
  - path: api/server.py:create_app()
tags:
  - deployment-unit
  - application
  - fastapi
  - five-view-model
aliases:
  - Agent应用实例
  - AgentApplication
---

# Agent Application

本页描述 Langgraph 系统的**运行时应用实例** `AgentApplication`，包括 FastAPI 应用创建、DI 容器初始化及生命周期管理。

> [!important] 契约锚点
> 本部署单元实现 [[agent-runtime-protocol]]，并受 [[langgraph-system-spec]] §4 "运行视图" 约束。

## 启动序列

1. `main.py:start_server()` 加载 `.env` + `agent_settings.json`
2. `AgentSystemConfig.load_from_json()` 合并环境变量覆盖（`SERVER_*`, `KNOWLEDGE_*`, `OPENAI_*`）
3. `create_app()` 创建 FastAPI 实例，注册 lifespan 钩子
4. Lifespan startup：初始化 MCP ClientManager、日志观测组件
5. Uvicorn 拉起 ASGI 服务（host/port/workers 由 `ServerConfig` 驱动）

## 运行时配置热区

| 配置项 | 来源 | 说明 |
|--------|------|------|
| `server.host/port` | JSON + `SERVER_*` env | 网关绑定地址 |
| `llm_profiles.*.api_key` | JSON + `OPENAI_API_KEY` | 大模型密钥（SecretStr） |
| `internal_knowledge.vault_root` | JSON + `KNOWLEDGE_VAULT_ROOT` | 知识库 Markdown 仓库绝对路径 |
| `exception_handling.max_failover_attempts` | JSON only | 模型 failover 上限 |

## 中间件注入

> [!note] trace_id 注入
> 所有 HTTP 请求经 `api/middlewares.py` 自动注入 `trace_id`，超时由 `ServerConfig.request_timeout_seconds` 统一管控。详见 [[langgraph-system-spec]] §1。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| implements | [[agent-runtime-protocol]] | 实现运行时协议接口 |
| depends-on | [[langgraph-system-spec]] | 启动序列与配置热区由 SPEC §4 定义 |
| relates-to | [[master-graph-flow]] | 应用实例承载主控图的执行 |

> [!warning] 配置优先级声明
> 环境变量始终优先于 JSON 文件。生产环境部署时，敏感配置（如 API Key）**必须**通过环境变量注入，禁止硬编码于 JSON 中。
