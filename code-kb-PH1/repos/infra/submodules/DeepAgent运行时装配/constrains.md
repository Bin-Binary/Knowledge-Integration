---
title: DeepAgent 运行时装配 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/subagents.py:SUBAGENT_INHERITED_READONLY_TOOLS
  - sources/infra/deepagent/factory.py:build_worker
confidence: medium
status: active
---

# 约束

结论先行：装配层的约束核心是三条——**规格不可变**、**子智能体权限只减不增**、**装配不留半成品**。违反任一条都会在运行期表现为难以定位的行为漂移。

## 强约束（不可协商）

1. `DeepWorkerSpec` 是 frozen 模型，装配开始后不可修改；要不同行为就造新 spec。
2. `build_worker` 一次只接受一个 spec，不提供增量改造接口；想换工具/模型请重新装配。
3. 子智能体只能继承 `SUBAGENT_INHERITED_READONLY_TOOLS` 中的只读工具；写类工具必须显式授予，不在白名单内。
4. 装配失败必须抛异常，禁止返回"半可用图"。
5. `deepagent_runtime.py` 只是兼容门面，不得在其中新增逻辑。

## 资源与规模约束

| 约束 | 说明 |
|---|---|
| 子智能体轮次上限 | 短任务与通用任务分级收紧（量级 8 轮 / 55 轮），防止子智能体长时间自旋 |
| 上下文窗口 | 由 `context_window` 中间件裁剪，超长工具消息会被丢弃并留占位提示 |
| 图缓存 | 每进程按 spec 缓存，spec 越多内存占用越高；长驻服务需注意 spec 数量 |

## 能力边界

- 不做跨进程调度与分布式执行，一个 runner 实例对应一个进程内的执行者。
- 不做 checkpoint/断点续跑（属上层 graph）。
- 不做 prompt 内容治理：system prompt 由调用方负责，本仓不做业务措辞校验。
- 不对工具做业务级权限判断，只做注册与可见性过滤；真正的文件级权限在 [[repos/infra/submodules/受控文件后端与路径安全/overview]]。

## 兼容性约束

- 依赖 `deepagents` 提供的 `BackendProtocol` 与 middleware 协议；上游大版本升级可能改变中间件签名，需回归中间件链。
- Python 版本与 pydantic v2 语义（`ConfigDict(frozen=True, arbitrary_types_allowed=True)`）是本模块的前提。

## 相关页面

- 字段清单：[[repos/infra/submodules/DeepAgent运行时装配/data-models]]
- 装配与执行链路：[[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]
