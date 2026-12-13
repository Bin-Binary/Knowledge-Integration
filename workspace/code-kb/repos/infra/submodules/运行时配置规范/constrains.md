---
title: 运行时配置规范 · 设计约束
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: medium
status: active
---

# 设计约束：运行时配置规范

## 硬约束

1. **不可变性**：`DeepWorkerSpec` 为 frozen 数据类，运行期任何写入都应失败而非静默生效。违反后果：编译缓存键失真、并发 worker 共享脏配置。
2. **编译期定型**：spec 在 `build_worker()` 前完整构造，装配过程中不得回填字段。
3. **字段间一致性**：`backup_model` 若存在必须与主模型协议兼容（同供应商族），否则灾备切换在运行期才暴露失败。
4. **保留名隔离**：工具白名单不得声明与内建工具冲突的名称，冲突项在装配期被剔除而非覆盖（剔除逻辑归 [[repos/infra/submodules/子智能体装配与中间件链/overview]]）。

## 设计原则

- **声明与执行分离**：spec 层零 IO、零副作用，便于单测与序列化对比。
- **顺序即语义**：中间件清单用列表顺序表达洋葱链次序，不提供额外优先级字段（低置信度：据装配侧消费方式推断）。
- **显式优于默认**：未显式给出的可选能力（技能、MCP、向量检索）应保持关闭，避免隐式装配。

## 错误处理

- 字段类型/必填校验失败应在构造期以 `pydantic`/dataclass 校验错误抛出，不延后到装配期。
- 装配期的配置语义错误（如模型不可用）由异常映射层收敛为统一错误类型，见 [[repos/infra/submodules/统一异常与声明式映射/overview]]（第 3 组主题，待落盘）。

## 隐式约定

- spec 被当作**编译缓存键**使用：字段顺序与 `frozen` 语义影响缓存命中，改动字段集合等同缓存失效。
- 提示词模板中的占位符语法与 AGENTS.md 渲染器强耦合，改语法须同步改渲染侧。
