---
title: infra 架构设计
type: architecture
created: 2026-12-10
updated: 2026-12-10
repo: infra
confidence: medium
status: active
sources:
  - sources/infra/README.md
  - sources/infra/__init__.py
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.create()
  - sources/infra/llm/resilient_model.py:ResilientChatModel.invoke()
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.map()
---

# infra 架构设计
> 一句话定位：**七层纵切 + 正交中间件横切**的 Python 基础设施包——包门面统一导出，受控后端与 DeepAgent 运行时构成主干，LLM 容灾/异常映射/可观测/工具集成以中间件与策略插件形式横切注入。
> 阅读顺序：先看本页分层与模块路由 → 再看 [[repos/infra/overview]] 的职责边界 → 最后按子模块设计页下钻。

## 分层职责

```mermaid
graph TD
    L1["L1 门面层: infra/__init__.py（PYTHONUTF8 注入 + 公共 API 聚合导出）"]
    L2["L2 运行时编排层: deepagent/{spec,factory,runner,subagents}.py 与 deepagent_runtime.py"]
    L3A["L3-A 受控 FS 与沙箱层: backends/{factory,filesystem,sandbox,permissions,encoding_fallback}.py"]
    L3B["L3-B 模型层: llm/{resilient_model,registry,adapters,protocols} + llm/strategies/*"]
    L3C["L3-C 扩展集成层: skills/ + mcp/ + tools/ + vector/"]
    L4["L4 横切中间件层: middlewares/* 与 deepagent/middlewares/*（桥接/窗口折叠/遥测/工具净化）"]
    L5["L5 契约与治理层: exceptions.py + registry_exception_mapper.py + default_exception_specs.py"]
    L6["L6 观测层: observability/{core,legacy_context}.py + metrics/ + sinks/"]
    L7["L7 质量与净化: quality_evaluator.py + sanitization_pipeline.py + adapters.py"]
    L1 --> L2
    L1 --> L3A
    L1 --> L3B
    L1 --> L3C
    L2 --> L3A
    L2 --> L3B
    L2 --> L3C
    L2 --> L4
    L4 --> L5
    L4 --> L6
    L3B --> L5
    L3B --> L6
    L2 --> L7
    L3C --> L7
```

| 层 | 职责（一句话） | 关键代码 |
|---|---|---|
| L1 门面层 | 环境变量默认注入与公共符号聚合，是外部唯一的稳定 API 面 | `infra/__init__.py` |
| L2 运行时编排层 | 把 Worker 规范编译成可执行的 LangGraph 图并执行、回放轨迹 | `deepagent/spec.py`、`deepagent/factory.py`、`deepagent/runner.py` |
| L3-A 受控 FS 与沙箱层 | 实现 `BackendProtocol`/`SandboxBackendProtocol` 并强制路径与敏感文件约束 | `backends/filesystem.py`、`backends/sandbox.py`、`backends/permissions.py` |
| L3-B 模型层 | 模型注册、容灾重试/主备切换、结构化输出与网关输入输出修复 | `llm/resilient_model.py`、`llm/strategies/*` |
| L3-C 扩展集成层 | 技能加载、MCP 客户端池、工具自发现注册、向量化与检索 | `skills/`、`mcp/`、`tools/`、`vector/` |
| L4 横切中间件层 | 以 `AgentMiddleware` 形式正交插入桥接、上下文窗口折叠、遥测、工具入参归一 | `middlewares/deepagent_*.py`、`deepagent/middlewares/*` |
| L5 契约与治理层 | 声明式异常规格表 + 映射器，把底层异常标准化为平台契约 | `exceptions.py`、`registry_exception_mapper.py` |
| L6 观测层 | `contextvars` 上下文绑定、脱敏日志、组件状态发射与指标沉没 | `observability/core.py`、`observability/metrics/shannon_entropy.py` |
| L7 质量与净化 | 输出质量评估、敏感信息净化管线、LangChain 结构化适配 | `quality_evaluator.py`、`sanitization_pipeline.py`、`adapters.py` |

## 目录结构

```text
infra/
├── __init__.py                      # 包门面：PYTHONUTF8=1 + __all__ 公共 API
├── adapters.py                      # LangChain 结构化/混合适配器
├── exceptions.py                    # 平台异常体系根
├── default_exception_specs.py        # 声明式异常规格表（底层异常→平台异常）
├── registry_exception_mapper.py      # 异常映射器
├── quality_evaluator.py              # 输出质量评估
├── sanitization_pipeline.py          # 敏感信息净化管线
├── deepagent_runtime.py              # 兼容/门面入口（与 deepagent/ 并存）
├── backends/                         # 受控后端（六件套对应子模块设计页）
│   ├── factory.py                    # BackendFactory / BackendProfile
│   ├── filesystem.py                 # GuardedFilesystemBackend（同步+异步）
│   ├── sandbox.py                    # GuardedLocalSandboxBackend（execute 等）
│   ├── permissions.py                # WorkspacePathGuard / PathAccessRule / 三阶段规则
│   └── encoding_fallback.py          # 读取编码回退（UTF-8 系尝试）
├── deepagent/                        # DeepAgent 运行时
│   ├── spec.py                       # DeepWorkerSpec（frozen）
│   ├── factory.py                    # DeepAgentRuntimeFactory.create()
│   ├── runner.py                     # DeepAgentWorkerRunner
│   ├── subagents.py                  # create_deep_agent 装配与模型提取
│   └── middlewares/                  # 运行时中间件（bridge/context_window/registry/telemetry/tool_sanitizer）
├── middlewares/                      # 早期中间件实现（deepagent_*.py）
├── llm/                              # 模型层：resilient_model / registry / adapters / protocols / strategies
├── observability/                    # core / legacy_context / metrics/ / sinks/
├── skills/                           # skill_loader / catalog_loader
├── mcp/                             # client_manager / tool_provider
├── tools/                           # registry / git_tools / memory_tools / think_tools
├── vector/                          # local_embedder / qdrant_store
└── event_bus/                       # bus / schemas（进程内事件总线）
```

## 构建体系
- **语言与包形态**：纯 Python 源码包（命名空间目录 `infra`），无编译产物、无 `pyproject.toml` / `setup.py` / `requirements.txt`（经 `glob` 验证未命中，置信度: 中）。
- **依赖管理**：依赖（`deepagents`、`langchain`、`qdrant-client`、`sentence-transformers` 等）由宿主运行时环境提供，仓内无锁定文件；因此本仓版本与依赖版本解耦，兼容性靠运行期导入与鸭子协议保证（置信度: 中）。
- **运行期约定**：`infra/__init__.py` 在以包方式导入时立即 `os.environ.setdefault("PYTHONUTF8", "1")`，为 Windows 环境统一 UTF-8 编码基线（置信度: 高，源码可见）。
- **构建/CI**：仓内未见构建脚本与 CI 配置，按"无独立构建流水线、随宿主工程发布"处理（置信度: 低，仅基于目录清单推断）。

## 核心模块路由

| 主题 | 目录 / 关键文件 | 子模块设计页 |
|---|---|---|
| 受控后端与路径安全 | `backends/` | [[repos/infra/submodules/backends/overview]] |
| DeepAgent 运行时 | `deepagent/` | [[repos/infra/submodules/deepagent/overview]] |
| 模型容灾与策略 | `llm/` | [[repos/infra/submodules/llm/overview]] |
| 事件总线 | `event_bus/` | [[repos/infra/submodules/event_bus/overview]] |
| 横切中间件 | `middlewares/`、`deepagent/middlewares/` | [[repos/infra/submodules/middlewares/overview]] |
| 异常契约 | `exceptions.py`、`registry_exception_mapper.py` | [[repos/infra/submodules/exceptions/overview]] |
| 可观测性 | `observability/` | [[repos/infra/submodules/observability/overview]] |
| 技能与 MCP | `skills/`、`mcp/` | [[repos/infra/submodules/skills/overview]]、[[repos/infra/submodules/MCP 工具集成/overview]] |
| 工具注册 | `tools/` | [[repos/infra/submodules/tools/overview]] |
| 向量存储 | `vector/` | [[repos/infra/submodules/vector/overview]] |

## 关键架构决策与风险
- **受控后端统一创建口**：外部不得直接实例化 `deepagents` 原生后端，必须经 `BackendFactory.create()` 按 `BackendProfile` 返回带守卫的实例——这是路径越权防护的唯一收口（证据：`backends/factory.py:BackendFactory.create()`）。
- **契约向内收敛**：跨出 `infra/` 的数据结构一律转为平台自有 Pydantic 模型，下游不感知 `langchain`/`deepagents` 原始对象；降低框架升级冲击面（证据：README 架构契约说明，置信度: 中）。
- **容灾集中在模型层**：主备切换与网关瞬态 400 重发下沉到 `ResilientChatModel` + `llm/strategies/*`，主/子智能体不再各写容灾逻辑（证据：`llm/resilient_model.py`、`llm/strategies/backup_failover.py`）。
- **风险：中间件双实现并存**。`middlewares/deepagent_bridge.py` 等 4 个文件与 `deepagent/middlewares/bridge.py` 等 5 个文件功能命名重叠，存在新旧两套入口，修改中间件行为时需确认实际装配的是哪一套（置信度: 中，仅据文件清单与命名，未逐一比对实现差异）。
- **风险：`deepagent_runtime.py` 与 `deepagent/` 包并存**，存在历史门面残留，导出面可能与包门面不一致（置信度: 中）。
- **风险：无依赖锁定与构建配置**，依赖升级回归只能在宿主工程暴露（置信度: 低）。
