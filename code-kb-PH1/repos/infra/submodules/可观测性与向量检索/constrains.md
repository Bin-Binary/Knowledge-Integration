---
title: 可观测性与向量检索 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/core.py
  - sources/infra/observability/sinks/html_chart_sink.py
  - sources/infra/quality_evaluator.py
  - sources/infra/vector/qdrant_store.py
confidence: medium
status: active
---

# 约束

结论先行：观测模块的约束只有一句话可概括——**绝不能影响主流程**；向量模块的约束是**维度与脱敏**。两者都不允许把"记录能力"变成"故障源"。

## 强约束

1. 观测调用不得抛异常、不得阻塞、不得改变返回值。
2. 上下文绑定与复位必须成对，异常路径同样要复位。
3. 日志与向量内容必须脱敏：不含绝对路径、凭据、原始堆栈。
4. 嵌入维度固定；换嵌入实现必须重建集合并双写过渡。
5. sink 失败只允许自身降级，不得反压业务。

## 资源约束

| 约束 | 说明 |
|---|---|
| 日志体量 | 每轮/每调用的埋点需采样或聚合，避免日志成本超过业务成本 |
| HTML sink 体积 | 单文件图表随数据量膨胀，需限制保留轮次 |
| 向量库写入 | 批量写优于逐条写；集合需按维度与用途拆分 |
| 本地嵌入算力 | 首次加载模型耗时明显，需预热或懒加载策略 |
| 质量评估成本 | 模型评估成本高于规则评估，默认应使用规则/抽样 |

## 能力边界

- 不做分布式追踪后端的完整实现，只做上下文与事件抽象 + 可插拔 sink。
- 不做长期记忆的"何时写/写什么"策略（属上层）。
- 不做向量的语义重排（rerank）默认实现。
- 不做数据保留期与合规删除（需在部署侧实现）。

## 兼容性约束

- `legacy_context.py` 是兼容桥，新代码禁止使用；删除前需确认外部无引用。
- 升级向量库客户端需回归集合 schema 与过滤查询语义。

## 相关页面

- 接口清单：[[repos/infra/submodules/可观测性与向量检索/api-both]]
- 全局覆盖与盲区：[[global/architecture/coverage]]
