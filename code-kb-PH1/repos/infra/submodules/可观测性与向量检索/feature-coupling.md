---
title: 可观测性与向量检索 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/core.py
  - sources/infra/observability/legacy_context.py
  - sources/infra/observability/sinks/html_chart_sink.py
  - sources/infra/quality_evaluator.py
confidence: medium
status: active
---

# 特性耦合

结论先行：观测是**最广泛的软耦合**——几乎所有模块都调它，但它不能反过来影响任何模块。这个"单向依赖"一旦被破坏（例如观测抛错、观测改状态），整个系统的稳定性都会被拖累。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 风险 | 验证点 |
|---|---|---|---|
| runner / 中间件 | 在开始/结束处埋点 | 低（应单向） | 观测关闭后功能不变 |
| 上下文窗口 | token 统计口径依赖裁剪时机 | 中 | 指标与真实输入一致 |
| 容灾策略 | attempt 级埋点 | 中 | attempt 数与实际请求数一致 |
| 异常映射 | error_code 作为聚合维度 | 中 | 新增码有看板 |
| sink 实现 | 输出格式由 sink 决定 | 低 | 新增 sink 不动核心 |
| 兼容层 | `legacy_context` 桥接旧 API | 中 | 新旧上下文不混用 |

## 强耦合详解

1. **上下文绑定 ⇄ 并发模型**：上下文通常绑定在协程/线程局部，异步任务切换时可能丢失。埋点缺失多半是"绑定在不同执行上下文"而非埋点代码错。
2. **兼容层 ⇄ 核心**：`legacy_context.py` 让旧代码继续工作，但它把旧数据结构映射到新上下文；若两边语义漂移，会出现"同一次执行两套 trace"。
3. **质量评估 ⇄ 模型**：`quality_evaluator` 若用模型打分，会与容灾层耦合（评估本身也可能失败），必须可关闭并有兜底分数。
4. **向量 ⇄ 内容治理**：向量库会长期保存文本片段，脱敏在写入前完成（依赖路径虚拟化与错误消息脱敏的同一套规则）。

## 反向依赖

- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 提供稳定错误码作为聚合维度。
- 依赖 [[repos/infra/submodules/受控文件后端与路径安全/overview]] 的路径虚拟化，避免把绝对路径写进日志与向量库。
