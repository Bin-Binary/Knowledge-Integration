---
title: infra 资源与性能分析
type: resource-analysis
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner
  - sources/infra/backends/sandbox.py
  - sources/infra/vector/local_embedder.py
  - sources/infra/observability/core.py
confidence: medium
status: active
---

# 资源与性能分析

结论先行：本仓的性能成本集中在**四类**：模型调用（含重试放大）、工具输出体积、上下文窗口、图装配与嵌入模型加载。前两类是常态成本，后两类是启动/峰值成本。

## 成本构成

| 成本项 | 触发点 | 量级特征 | 主要手段 |
|---|---|---|---|
| 模型 token | 每次 `invoke` 与每次 attempt | 与 prompt 长度线性相关，重试成倍放大 | 输入压缩、限制 attempt、缩短 prompt |
| 工具输出 | 文件读、grep、shell | shell 单次上限 24000 字符 | 分页读取、缩小检索范围、开启工具消息压缩 |
| 上下文窗口 | 多轮 + 大量工具结果 | 累积增长，触发压缩 | in-task compaction、保留最近 N 条 |
| 图编译 | 每个新 spec 首次装配 | 一次性，秒级 | 复用 spec 以命中缓存 |
| 嵌入模型加载 | 首次本地嵌入 | 一次性，秒到十秒级 | 预热或懒加载 |
| 向量写入/检索 | 每条记录 | 网络往返 | 批量写、限制 top-k |
| 观测日志 | 每次事件 | 与调用次数线性 | 采样、聚合 |

## 关键放大点（最需要关注）

1. **容灾重试 × 长 prompt**：单次失败即翻倍 token。对策：对长 prompt 场景缩短超时、减少 attempt、优先用输入清洗而非重发。
2. **工具输出未压缩**：一次 `shell` 输出可达 24000 字符 ≈ 数千 token，几轮就占满窗口。对策：开启压缩并把保留条数调小。
3. **spec 频繁重建**：每次新建 spec 导致图缓存不命中，装配成本叠加。对策：spec 提为常量/单例。
4. **子智能体自旋**：轮次上限过高会让子智能体反复调用工具。对策：任务边界清晰、上限收紧。

## 并发与隔离

| 维度 | 现状 | 影响 |
|---|---|---|
| 上下文 | 线程/协程局部 | 高并发下需确认绑定不丢失 |
| 图缓存 | 进程内按 spec | 多进程部署时各自编译一次 |
| backend | 实例级，无跨进程锁 | 并发写同一文件需上层串行化 |
| MCP 客户端 | 进程内长连接 | 每进程独立建连，需控制服务数 |
| 观测 sink | 进程内 | 高并发写同一 sink 需限流 |

## 压测建议

1. 基准：单 worker 单轮、无工具调用，测 token 与时延底线。
2. 叠加工具：加入读文件与 shell，观察上下文增长与压缩触发点。
3. 故障注入：让主模型返回 400/超时，测恢复路径的成本倍率。
4. 长会话：连续 20+ 轮，观察记忆与窗口稳定性。

## 已知盲区

- 无内置基准脚本，上述数据需在部署侧实测（见 [[global/architecture/coverage]]）。
- 本地嵌入相对外部服务的时延优势未量化。

## 相关页面

- 约束上限：[[repos/infra/constraints]]
- 容灾成本：[[repos/infra/submodules/LLM容灾适配/constrains]]
