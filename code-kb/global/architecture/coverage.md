---
title: 工程覆盖记录
type: coverage
created: 2026-12-08
updated: 2026-12-08
repo: global
sources: []
confidence: high
status: active
---

# 工程覆盖记录

> 当前知识库挖到哪、哪里还没接上、哪里是盲区。做跨子系统/多仓影响分析前先读本页。

## 仓库覆盖度

| 仓库 | 扫描深度 | 子模块 | 流程 | 备注 |
|---|---|---|---|---|
| infra | 流程已深挖 | 7 个 | 6 条 | 五视图页齐全；index/system-architecture 已综合重写 |

## 待接合边（指向未 ingest 的仓库 / 外部系统）

| 边 | 另一端 | 状态 | 说明 |
|---|---|---|---|
| `DeepAgentWorkerRunner.run()` 调用方 | 上层 graphs/components 层仓库 | 未接合 | 本库只提供能力，业务编排在调用方 |
| `DeepWorkerSpec.workspace_root` 来源 | 上层会话/配置仓 | 未接合 | 虚拟路径根由调用方注入 |
| `ResilientChatModel` 下游 | 企业 LLM 网关 / 模型服务 | 未接合 | 主备模型名由 `extract_chat_models` 归一后注入 |
| `vector/qdrant_store.py` | Qdrant 服务 | 未接合 | 外部向量库，无仓内契约页 |
| `mcp/client_manager.py` | MCP server 进程/端点 | 未接合 | 通过 MCP 协议远程调用，server 侧不在本仓 |
| `FailureContext` 定义与消费方 | protocol / 前端 | 未接合 | 定义文件未在工作区内定位，见盲区 |

> 跨仓端的契约映射：`graphs`/`components` 端对应 [[global/contracts/失败上下文契约]]、[[global/contracts/工具供给契约]]、[[global/contracts/DeepWorkerSpec装配契约]] 的 producer/consumer 外部项；这些契约页保持 `active`（仓内两端齐全），外部端在此登记。

## 已知盲区

1. **`FailureContext` 定义缺失**：`RegistryExceptionMapper` 引用该结构，但定义所在文件未在工作区定位；相关页 `confidence: medium`。
2. **无打包元数据**：仓库内无 `pyproject.toml` / `setup.py` / `requirements.txt`，依赖版本不可校验，外部依赖页只写到库名级。
3. **无测试目录**：未发现单元测试，行为断言全部依赖源码阅读，缺少可回归证据。
4. **README 与代码存在局部冲突**：README 描述的 `middlewares/model_failover.py` 等旧路径在代码中已迁至 `llm/strategies/` 与 `deepagent/middlewares/`，本库一律以代码为准。
5. **遥测与质量评估的内部指标口径**：`observability` 与 `quality_evaluator` 的指标定义未与任何监控看板对齐，语义为源码推断。
6. **两条流程缺契约页（lint 发现）**：`flows/受控文件读写与路径校验` 与 `flows/沙箱命令执行与护栏` 共 12 页 frontmatter 无 `related-contracts`——仓内没有「文件访问规则契约」「沙箱执行护栏契约」，需先补契约页再回填该字段。
