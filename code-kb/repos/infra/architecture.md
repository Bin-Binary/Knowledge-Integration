---
title: infra 架构
type: architecture
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/SPEC.md
  - sources/infra/deepagent/factory.py
  - sources/infra/deepagent/middlewares/__init__.py
  - sources/infra/backends/factory.py
  - sources/infra/llm/registry.py
confidence: medium
status: active
---

# infra 架构

`infra` 采用**六层正交切分**：运行时装配层、模型适应层、执行受控层、横切治理层、契约翻译层、数据与观测层。层间只通过显式对象（Spec / Backend / Middleware / Mapper / Registry）交互，避免上层直接触碰底层 SDK。

## 架构分层

```mermaid
graph TD
    L1["L1 运行时装配层 deepagent/<br/>spec · factory · runner · subagents"]
    L2["L2 模型适应层 llm/<br/>adapters · protocols · registry · resilient_model · strategies"]
    L3["L3 执行受控层 backends/<br/>factory · filesystem · sandbox · permissions · encoding_fallback"]
    L4["L4 横切治理层 deepagent/middlewares/<br/>bridge · telemetry · context_window · tool_sanitizer · registry"]
    L5["L5 契约翻译层 根级<br/>exceptions · default_exception_specs · registry_exception_mapper"]
    L6["L6 数据与观测层 observability/ · vector/ · 根级质量页<br/>core · legacy_context · local_embedder · qdrant_store · sanitization_pipeline · quality_evaluator"]
    L1 --> L2
    L1 --> L3
    L1 --> L4
    L1 --> L5
    L2 --> L5
    L3 --> L5
    L4 --> L5
    L1 --> L6
```

- **层内开放、层间收敛**：新增模型策略只需在 `llm/strategies/` 注册；新增治理动作只需在 `deepagent/middlewares/registry.py` 登记，运行时装配层无需改动（OCP）。
- **契约优先**：所有跨层失败统一走 L5 翻译为 `FailureContext` → `DeepAgentExecutionError`，上层只判 `error_code`，不解析底层异常类型（DIP）。

## 目录结构

```
infra/
├── __init__.py                     # 包级导出
├── adapters.py                     # 模型适配器对外导出
├── deepagent_runtime.py            # 运行时门面导出
├── exceptions.py                   # 异常层次与 error_code
├── default_exception_specs.py      # 默认映射规格
├── registry_exception_mapper.py    # 声明式异常映射器
├── sanitization_pipeline.py        # 输入清洗流水线
├── quality_evaluator.py            # 输出质量评估
├── backends/                       # 受控执行后端
│   ├── factory.py                  # profile → 后端实例
│   ├── filesystem.py               # 受控文件读写
│   ├── sandbox.py                  # 受控命令执行
│   ├── permissions.py              # 工作区路径护栏
│   └── encoding_fallback.py        # 编码降级读写
├── deepagent/                      # 深度智能体运行时
│   ├── spec.py                     # DeepWorkerSpec / 模型抽取
│   ├── factory.py                  # build_worker 装配
│   ├── runner.py                   # 执行器（懒加载图）
│   ├── subagents.py                # 子智能体与中间件链
│   └── middlewares/                # 治理中间件实现 + registry
├── llm/                            # 模型适应层
│   ├── protocols.py / adapters.py
│   ├── registry.py                 # 策略注册与管道组装
│   ├── resilient_model.py          # 容灾模型包装
│   └── strategies/                 # 400 重试 / 备份切换 / 输入清洗 / 输出修复
├── middlewares/                    # 兼容转发层（4 个薄脚本，指向 deepagent/middlewares/）
├── mcp/                            # MCP 客户端与工具提供者
├── skills/                         # 技能目录与加载器
├── tools/                          # git / think 工具与聚合注册表
├── observability/                  # 遥测核心与旧版上下文
└── vector/                         # 本地嵌入与 Qdrant 封装
```

> [!warning] 与 README 的漂移
> README 描述的部分路径（如 `middlewares/model_failover.py`、`llm/models/`）在当前代码中并不存在；实际实现位于 `llm/strategies/` 与 `deepagent/middlewares/`。根级 `middlewares/*.py` 仅是兼容转发薄壳。**以本页目录为准。**

## 构建体系

- 纯源码包（目录即包），**无** `pyproject.toml` / `setup.py` / `requirements.txt` / CI 配置，安装与依赖版本不可从仓库确认 → `confidence: low`，列入待补充项。
- 模块内文档以 `README.md`（仓库级）、`SPEC.md`（技术规范）、`deepagent/README.md`、`llm/README.md`、`observability/README.md` 为准，代码与文档冲突时以代码为准。

## 核心模块（仓库路由）

| 模块 | 入口 | 说明 |
|---|---|---|
| 运行时装配 | `deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()` | 从 Spec 装配 Worker，见 [[repos/infra/submodules/深度智能体运行时/overview|子模块设计]] |
| 执行器 | `deepagent/runner.py:DeepAgentWorkerRunner.run()` | 懒加载图 + 单次任务执行，见 [[repos/infra/flows/Worker装配与执行链/主干流程]] |
| 模型容灾 | `llm/resilient_model.py` + `llm/registry.py` | 策略管道，见 [[repos/infra/submodules/模型适配与容灾/overview|子模块设计]] |
| 后端选择 | `backends/factory.py:BackendFactory.create()` | profile 分支，见 [[repos/infra/submodules/受控执行后端/overview|子模块设计]] |
| 治理中间件 | `deepagent/middlewares/registry.py` | 注册与洋葱顺序，见 [[repos/infra/submodules/横切治理中间件/overview|子模块设计]] |
| 异常映射 | `registry_exception_mapper.py:RegistryExceptionMapper.__call__()` | 见 [[repos/infra/submodules/异常体系与映射/overview|子模块设计]] |
| 工具聚合 | `tools/registry.py:AggregatedToolRegistry.build_from_catalog()` | 见 [[repos/infra/submodules/工具与扩展注册/overview|子模块设计]] |
| 观测 | `observability/core.py` | 见 [[repos/infra/submodules/可观测性与质量治理/overview|子模块设计]] |
