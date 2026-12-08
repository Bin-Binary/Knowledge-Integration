---
title: infra 技术规范要点
type: specifications
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/SPEC.md
  - sources/infra/README.md
  - sources/infra/__init__.py
confidence: high
status: active
---

# 技术规范要点

结论先行：本仓遵循 SPEC v2.3 的分层规范——**依赖倒置、开放封闭、四层隔离**；所有模块必须能被称为"确定性基座"，即同样的输入给出可复现的行为，自主性只出现在上层。

## 规范条款（本仓需遵守）

| 条款 | 要求 | 本仓落地方式 |
|---|---|---|
| 分层隔离 | `infra` 不得反向依赖 `components` / `graphs` | 仅依赖第三方与标准库 |
| 依赖倒置 | 上层依赖抽象（协议），实现由 infra 提供 | `BackendProtocol`、chat model 协议、工具协议 |
| 开放封闭 | 新能力以扩展点加入，不改核心 | 策略集合、中间件注册表、工具发现、sink |
| 单一职责 | 每模块只解决一件事 | 7 个子模块边界清晰 |
| 失败可控 | 失败必须可分类、可诊断 | 异常映射 + error_code |
| 可观测 | 关键路径有埋点 | 观测上下文 + 中间件埋点 |
| 不可变规格 | 装配输入不可变 | `DeepWorkerSpec` frozen |

## 编码约定

1. 模块首行 `os.environ.setdefault("PYTHONUTF8", "1")`（`__init__.py` 已做），保证中文路径与输出不乱码。
2. 兼容门面只做重导出，不写逻辑。
3. 子模块之间禁止循环导入；横切能力走中间件或显式注入。
4. 面向模型的文本（工具描述、错误说明）必须可读且不含敏感信息。

## 与文档的差异（以代码为准）

| 文档说法 | 代码现状 | 结论 |
|---|---|---|
| README 提到 `skills/script_tool_factory.py`、`skills/tool_provider.py` | 源码中已不存在（仅遗留 `.pyc`） | 以代码为准，相关能力已迁入 `skills/catalog_loader` 与 `tools/registry` |
| README 提到 `tools/builtin_tools.py`、`batch_file_tools.py` | 源码中已不存在 | 内置工具现由 `think_tools.py`、`git_tools.py` 等承担 |
| README 提到 `observability.py` 单文件 | 实际为 `observability/` 包（`core.py` + `legacy_context.py` + `metrics/` + `sinks/`） | 以包结构为准 |
| README 提到 `middlewares/*` 为实现 | 实际实现迁到 `deepagent/middlewares/`，旧路径为门面 | 新代码用新路径 |

> 这类滞后是仓库演进的正常产物，知识库保留该差异记录以免误导后续读者。

## 规范落地检查清单

- [ ] 新增模块是否引入反向依赖
- [ ] 新增失败路径是否有 error_code
- [ ] 新增能力是否以扩展点接入（而非改核心）
- [ ] 新增面向模型的文本是否已脱敏
- [ ] 是否更新了 [[repos/infra/api-surface]] 与相关子模块页

## 相关页面

- 架构：[[repos/infra/architecture]]
- 约束：[[repos/infra/constraints]]
