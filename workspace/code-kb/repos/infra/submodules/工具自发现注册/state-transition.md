---
title: 工具自发现注册 · 生命周期
type: submodule
created: 2026-06-10
updated: 2026-06-10
sources:
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:register_provider
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: medium
status: active
repo: infra
depends-on:
  - infra/运行时工厂与执行器
---

本模块**没有运行期对象状态机**——注册表在进程生命周期内是「启动期写一次、运行期只读」的静态结构。因此本页记录的是**装配期生命周期阶段**，而非业务对象状态迁移。

## 阶段序列（进程维度）

| 阶段 | 触发 | 状态 | 说明 |
|---|---|---|---|
| ① 声明 | 模块 import | provider 类被 `@register_provider` 装饰器登记入模块级注册表 | 仅登记类与元数据，不构造实例 |
| ② 扫描 | `build_from_catalog()` | 注册表只读 | 遍历工具子包，收集可实例化 provider |
| ③ 实例化 | 同上 | provider 实例建立 | 通过 `inspect.signature` 注入上下文依赖；此阶段可能因外部依赖缺失失败 |
| ④ 聚合 | 同上 | 工具集（全集）就绪 | 尚未按 agent 裁剪 |
| ⑤ 裁剪 | `get_tools_for_agent(agent_name)` | 每个 agent 得到各自的工具视图 | 含保留名过滤与优先级收敛 |
| ⑥ 冻结 | 交给 `create_deep_agent()` | 工具集随编译图固定 | 编译图缓存后不再变更 |

## 不变量

- **无热更新**：⑥ 之后新增/移除 provider 不会反映到已编译 worker；变更需重建 worker（对应 [[repos/infra/submodules/运行时工厂与执行器/overview|运行时工厂与执行器]] 的懒加载缓存失效）。
- **优先级幂等**：同一组 provider 与同一优先级配置，扫描结果必须稳定可重复（不依赖 `dict`/文件系统遍历偶然顺序）。
- **失败不静默**：③ 阶段任一 provider 构造失败必须显式上行异常，禁止「少一个工具照常跑」的隐性退化。

## 退化与异常路径

| 情形 | 表现 | 处理取向 |
|---|---|---|
| 单个 provider 构造抛错 | 装配中止 | 交由统一异常映射包装为装配期错误 |
| 依赖注入键缺失 | 构造签名无法满足 | 视为声明错误，装配期暴露而非运行期 |
| 远端工具源（MCP）不可达 | 工具集残缺 | 与连接池降级策略协同，可观测性侧需发组件状态事件 |

## 路由

[[repos/infra/submodules/工具自发现注册/overview|← 返回子模块总览]] · [[repos/infra/submodules/工具自发现注册/feature-coupling|耦合关系]]
