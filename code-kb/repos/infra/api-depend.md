---
title: infra 外部接口依赖
type: api-depend
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/__init__.py
  - infra/llm/__init__.py
  - infra/mcp/client_manager.py
  - infra/skills/skill_loader.py
  - infra/deepagent/factory.py
  - infra/backends/sandbox.py
  - infra/vector/qdrant_store.py
  - infra/README.md
confidence: medium
status: active
---

# infra 外部接口依赖

> `infra` 在内部包裹三类外部面：LLM 网关（HTTP）、DeepAgents/LangChain 框架 API、外部向量库与 MCP 服务。README 明确其定位为「防腐层」——第三方原生类型不外泄。

## 外部接口依赖

| 依赖对象 | 协议 | 调用入口 | 耦合强弱 | 失败影响 |
|---|---|---|---|---|
| `langchain-core`（`BaseChatModel`、`Runnable`、消息模型） | 进程内 Python API | `infra/llm/adapters.py`、`infra/llm/resilient_model.py`、`infra/deepagent/spec.py:extract_chat_models()` | **强**（核心抽象） | 适配层与容灾包装整体失效，全部模型调用不可用 |
| `langgraph`（图编译、`GraphInterrupt`/`Interrupt`、`RouteContext`→消息） | 进程内 Python API | `infra/deepagent/factory.py`、`infra/deepagent/runner.py`、`infra/middlewares/deepagent_bridge.py` | **强** | 图编译/执行与人工审批中断信号失效 |
| `deepagents`（`create_deep_agent`、`SkillsMiddleware`、`BackendProtocol`、`SandboxBackendProtocol`、`ModelRequest`/`ToolCallRequest`） | 进程内 Python API | `infra/deepagent/factory.py`、`infra/backends/filesystem.py`、`infra/backends/sandbox.py`、`infra/skills/skill_loader.py` | **强** | Worker 无法编译；后端协议实现失配将全面越权或报错 |
| `langchain-mcp-adapters` | stdio / sse / streamable_http | `infra/mcp/client_manager.py` | **中** | 远程 MCP 工具不可用；单服务失败按降级跳过，不阻断整体 |
| `pydantic`（frozen model、校验） | 进程内 Python API | `infra/deepagent/spec.py:DeepWorkerSpec`、跨边界数据模型 | **强** | 配置校验与不可变契约失效，导入期即失败 |
| LLM 网关（OpenAI 兼容 HTTP 接口） | HTTPS | 经 `ResilientChatModel`/`ModelFailoverMiddleware` 调用 | **强** | 触发主备切换；瞬态 400（如 `Unterminated string`）先原地重发 1 次 |
| `qdrant`（`QdrantVectorStore`） | HTTP/gRPC（本地或远程模式） | `infra/vector/qdrant_store.py` | **弱-中**（可选能力） | 向量检索不可用，不影响 Agent 主链路 |
| `sentence-transformers`（`BAAI/bge-small-zh-v1.5`） | 进程内本地模型加载 | `infra/vector/local_embedder.py` | **弱-中** | 本地向量化不可用，需改用远程 embedding |
| `httpx` | Python HTTP 客户端 | 间接（经 LangChain/Qdrant 客户端；源码内未直接确认 import） | **间接** | 随上层客户端一并失效 |
| Shell 执行环境（bash / `chcp`） | 子进程 | `infra/backends/sandbox.py:GuardedLocalSandboxBackend` | **中** | `local_sandbox` profile 的 Shell 工具不可用；已含超时熔断与输出截断降级 |

## 调用约束

- **超时/熔断**：沙箱执行由 `shell_timeout_sec` 控制并强制 `stdin=DEVNULL` 防挂起，输出超限截断。
- **重试语义**：网关瞬态 400 仅原地重发 **1 次**（非幂等放大），仍失败才切备用模型（`BackupModelFailoverStrategy`）。
- **顺序要求**：中间件洋葱顺序固定 `Guard → Telemetry → ContextWindow → ToolSanitizer → ResilientChatModel`，模型提取须在编译期一次性完成并缓存。
- **认证/限流**：本仓不处理凭据与限流，由上层注入的模型客户端与 MCP 配置负责；429 由 `default_exception_specs` 映射为限流错误。
- **版本约束**：仓库未声明锁定版本号，本次未验证具体版本，故不写入。
- **降级策略**：MCP 单服务失败跳过；文件系统/沙箱异常转结构化错误交 LLM 自纠，绝不炸穿状态图。

## 相关流程

- [[repos/infra/overview]]
- 跨边界数据流：DeepWorkerSpec → Backend/LLM → AgentResponse（详见 overview 的运行机制节）
