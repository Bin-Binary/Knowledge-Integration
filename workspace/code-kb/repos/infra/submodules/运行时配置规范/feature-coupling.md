---
title: 运行时配置规范 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
confidence: medium
status: active
---

# 特性耦合：运行时配置规范
> spec 是装配与执行两侧的共同输入，任何字段改动会同时波及编译期装配、运行期轮次行为与缓存命中。

## 耦合关系图

```mermaid
flowchart LR
    B([运行时配置规范]) -- 直接调用(字段读取) --> F1[运行时工厂与装配]
    B -- 配置(中间件清单顺序) --> F2[子智能体与中间件链]
    B -- 共享状态(编译缓存键) --> F3[执行器图缓存]
    B -- 配置(model/backup_model) --> F4[模型适配与灾备]
```

## 耦合的特性

- **运行时工厂与装配**：耦合点 = spec 全部字段；装配逻辑逐字段消费，新增字段须同步装配分支。见 [[repos/infra/submodules/运行时工厂与执行器/overview]]。
- **子智能体与中间件链**：耦合点 = 中间件清单的**顺序**，渲染侧按列表顺序套洋葱壳，插入位置决定拦截语义。见 [[repos/infra/submodules/子智能体装配与中间件链/overview]]。
- **执行器图缓存**：耦合点 = spec 的不可变性与字段集合，被当作缓存键（低置信度：据 frozen + 懒加载编译推断）。见 [[repos/infra/submodules/运行时工厂与执行器/overview]]。
- **模型适配与灾备**：耦合点 = `model` / `backup_model` 字段语义一致性。见 [[repos/infra/submodules/模型适配器/overview]]、[[repos/infra/submodules/模型灾备切换中间件/overview]]。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 直接调用 | 工厂/运行器读取 spec 字段 | spec → 下游，单向 |
| 配置 | 中间件列表顺序、工具白名单作为装配输入 | spec → 装配，单向 |
| 共享状态 | spec 实例兼作编译缓存键 | 双向（缓存失效反作用于 spec 变更成本） |

## 解耦边界与注意

- **牵连点**：改字段名/字段集合 → 工厂装配、缓存键、序列化/配置装载全链路。
- **同步检查**：中间件清单顺序调整必须同步核对拦截语义与单测；`backup_model` 改动必须同步核对灾备中间件回退路径。
- **外部知识缺失**：编译缓存的失效粒度为整 spec 还是字段级未在源码中确证（低置信度）。
