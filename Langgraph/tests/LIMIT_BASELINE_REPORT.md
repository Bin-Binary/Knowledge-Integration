# 系统极限基线压测报告（复杂度递增阶梯）

- 生成时间：2026-12-03 23:53:13
- 被测服务：`http://127.0.0.1:8000`（本地已运行实例）
- 压测总耗时：405.1s
- 测试脚本：`tests/bench_limit_baseline.py`

## 1. 被测系统快照

| 配置项 | 值 | 说明 |
|---|---|---|
| workers | 1 | uvicorn 进程数，单进程=无多核并行 |
| reload | True | 开发热重载模式 |
| request_timeout_seconds | 1200.0 | 单请求硬超时 |
| llm.intent | qwen3.8-max / max_tokens=1024 / timeout=60.0s | 温度=0.0 重试=1 |
| llm.planner | glm-5.3 / max_tokens=4096 / timeout=180.0s | 温度=0.5 重试=2 |
| llm.executor | qwen3.8-max / max_tokens=8192 / timeout=600.0s | 温度=0.2 重试=2 |
| llm.knowledge | qwen3.8-max / max_tokens=8192 / timeout=120.0s | 温度=0.0 重试=3 |
| llm.recovery | qwen3.8-max / max_tokens=2048 / timeout=30.0s | 温度=0.0 重试=0 |
| internal_knowledge.max_concurrency | 4 | 知识整理内部并发上限 |

## 2. 复杂度递增阶梯设计

按任务复杂度从低到高逐级加码，每一级只比上一级多引入一类开销，便于定位耗时增量来源。

| 级别 | 名称 | 复杂度 | 端点 | 输入 | 经过链路 |
|---|---|---|---|---|---|
| L0 | 框架层 health | 无 LLM | `health` | `—` | FastAPI + uvicorn + 中间件 |
| L1 | 闲聊寒暄 | 1 次 LLM | `chat` | `你好` | fast_rule 意图直判 + 执行器 LLM |
| L2 | 概念问答（无检索） | 2 次 LLM | `chat` | `什么是依赖倒置原则？请简要解释并给一个例子。` | 意图 LLM 分类 + 执行器 LLM |
| L3 | 内部知识问答（含检索） | 2 次 LLM + 向量检索 | `chat` | `GPU 显存层级大致分为哪几层？各自的主要作用是什么？` | 意图 LLM + 向量检索 + 执行器 LLM |
| L4 | 单文件计划任务 | 规划 + 少量工具轮 + 答复 | `stream` | `/plan 阅读 C:/lbyier/code_repo/knowledge-integ…` | 规划 LLM + 沙箱读单文件 + 答复 LLM |
| L5 | 目录级复杂计划任务 | 规划 + 多轮工具探索 + 答复 | `stream` | `/plan C:/lbyier/code_repo/knowledge-integrat…` | 规划 LLM + 沙箱多轮 ls/glob/read + 答复 LLM |

每级做并发梯度扫描，每个请求使用独立 `session_id` 以避免会话状态互相干扰。
指标口径：`客户端延迟` 为端到端墙钟；`服务端自报` 为响应体 / `done` 事件中的耗时；
`队列放大` = 客户端延迟均值 − 服务端自报均值，用于识别本地事件循环排队；
`TTFT` 为首个 token 到达时间（仅流式端点有值）。

## 3. 实测结果（全量）

| 级别 | 并发 | 样本 | 成功/失败 | 成功率 | 墙钟 | 吞吐(req/s) | 客户端均值 | p50 | p95 | 最大 | 服务端均值 | 队列放大 | TTFT均值 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| L0 | 1 | 100 | 100/0 | 100.0% | 0.1s | 886.52 | 0.00s | 0.00s | 0.00s | 0.00s | - | - | - |
| L0 | 10 | 100 | 100/0 | 100.0% | 0.1s | 1458.30 | 0.01s | 0.01s | 0.01s | 0.02s | - | - | - |
| L0 | 50 | 100 | 100/0 | 100.0% | 0.3s | 290.82 | 0.12s | 0.09s | 0.26s | 0.29s | - | - | - |
| L1 | 1 | 3 | 3/0 | 100.0% | 2.9s | 1.03 | 0.97s | 0.98s | 0.98s | 0.98s | 0.97s | 0.00s | - |
| L1 | 4 | 8 | 8/0 | 100.0% | 2.4s | 3.30 | 1.10s | 1.11s | 1.26s | 1.31s | 1.09s | 0.01s | - |
| L2 | 1 | 2 | 2/0 | 100.0% | 25.6s | 0.08 | 12.78s | 12.78s | 12.95s | 12.97s | 12.78s | 0.00s | - |
| L2 | 2 | 4 | 4/0 | 100.0% | 25.4s | 0.16 | 12.10s | 11.61s | 14.13s | 14.45s | 12.10s | 0.00s | - |
| L3 | 1 | 2 | 2/0 | 100.0% | 48.0s | 0.04 | 24.00s | 24.00s | 29.22s | 29.80s | 24.00s | 0.00s | - |
| L3 | 2 | 4 | 4/0 | 100.0% | 46.2s | 0.09 | 22.25s | 22.16s | 23.30s | 23.39s | 22.25s | 0.01s | - |
| L4 | 1 | 1 | 1/0 | 100.0% | 33.9s | 0.03 | 33.88s | 33.88s | 33.88s | 33.88s | 33.90s | -0.02s | 33.88s |
| L4 | 2 | 2 | 2/0 | 100.0% | 37.6s | 0.05 | 37.22s | 37.22s | 37.61s | 37.65s | 37.20s | 0.02s | 37.22s |
| L5 | 1 | 1 | 1/0 | 100.0% | 87.3s | 0.01 | 87.29s | 87.29s | 87.29s | 87.29s | 87.30s | -0.01s | 87.29s |
| L5 | 2 | 2 | 2/0 | 100.0% | 89.5s | 0.02 | 84.48s | 84.48s | 89.00s | 89.50s | 84.50s | -0.02s | 84.48s |

### 明细备注（每级前 3 条）

- `L1` conc=1: intent=chitchat route=general_chat_agent reply_len=14 | intent=chitchat route=general_chat_agent reply_len=14 | intent=chitchat route=general_chat_agent reply_len=14
- `L1` conc=4: intent=chitchat route=general_chat_agent reply_len=14 | intent=chitchat route=general_chat_agent reply_len=14 | intent=chitchat route=general_chat_agent reply_len=23
- `L2` conc=1: intent=general_qa route=general_chat_agent reply_len=1108 | intent=general_qa route=general_chat_agent reply_len=1057
- `L2` conc=2: intent=general_qa route=general_chat_agent reply_len=886 | intent=general_qa route=general_chat_agent reply_len=832 | intent=general_qa route=general_chat_agent reply_len=1275
- `L3` conc=1: intent=general_qa route=general_chat_agent reply_len=2296 | intent=general_qa route=general_chat_agent reply_len=1333
- `L3` conc=2: intent=general_qa route=general_chat_agent reply_len=1720 | intent=general_qa route=general_chat_agent reply_len=1585 | intent=general_qa route=general_chat_agent reply_len=1657
- `L4` conc=1: ttft=33.88s tokens=1 len=1174 plan_steps=2 synthesis_skipped
- `L4` conc=2: ttft=36.8s tokens=1 len=1431 plan_steps=2 synthesis_skipped | ttft=37.65s tokens=1 len=1465 plan_steps=2 synthesis_skipped
- `L5` conc=1: ttft=87.29s tokens=1 len=2430 plan_steps=2 synthesis_skipped
- `L5` conc=2: ttft=89.5s tokens=1 len=2840 plan_steps=2 synthesis_skipped | ttft=79.45s tokens=1 len=3166 plan_steps=2 synthesis_skipped

## 4. 复杂度—耗时曲线（并发=1 基线）

取每级最小并发档（无并发干扰）作为该级真实单请求耗时，逐级对比增量。

| 级别 | 名称 | 复杂度 | 单请求均值 | 相对上一级增量 | 增量占比 | 吞吐(req/s) |
|---|---|---|---|---|---|---|
| L0 | 框架层 health | 无 LLM | 0.00s | —（基线） | — | 886.52 |
| L1 | 闲聊寒暄 | 1 次 LLM | 0.97s | +0.97s | 99.9% | 1.03 |
| L2 | 概念问答（无检索） | 2 次 LLM | 12.78s | +11.81s | 92.4% | 0.08 |
| L3 | 内部知识问答（含检索） | 2 次 LLM + 向量检索 | 24.00s | +11.22s | 46.8% | 0.04 |
| L4 | 单文件计划任务 | 规划 + 少量工具轮 + 答复 | 33.88s | +9.87s | 29.1% | 0.03 |
| L5 | 目录级复杂计划任务 | 规划 + 多轮工具探索 + 答复 | 87.29s | +53.41s | 61.2% | 0.01 |

## 5. 分级分析

### L0 框架层 health（无 LLM）

- 并发 1：成功 100/100，吞吐 886.52 req/s，均值 0.00s，p95 0.00s，最大 0.00s
- 并发 10：成功 100/100，吞吐 1458.30 req/s，均值 0.01s，p95 0.01s，最大 0.02s
- 并发 50：成功 100/100，吞吐 290.82 req/s，均值 0.12s，p95 0.26s，最大 0.29s

### L1 闲聊寒暄（1 次 LLM）

- 并发 1：成功 3/3，吞吐 1.03 req/s，客户端均值 0.97s，p95 0.98s，队列放大 0.00s，延迟放大 1.00x
- 并发 4：成功 8/8，吞吐 3.30 req/s，客户端均值 1.10s，p95 1.26s，队列放大 0.01s，延迟放大 1.13x

### L2 概念问答（无检索）（2 次 LLM）

- 并发 1：成功 2/2，吞吐 0.08 req/s，客户端均值 12.78s，p95 12.95s，队列放大 0.00s，延迟放大 1.00x
- 并发 2：成功 4/4，吞吐 0.16 req/s，客户端均值 12.10s，p95 14.13s，队列放大 0.00s，延迟放大 0.95x

### L3 内部知识问答（含检索）（2 次 LLM + 向量检索）

- 并发 1：成功 2/2，吞吐 0.04 req/s，客户端均值 24.00s，p95 29.22s，队列放大 0.00s，延迟放大 1.00x
- 并发 2：成功 4/4，吞吐 0.09 req/s，客户端均值 22.25s，p95 23.30s，队列放大 0.01s，延迟放大 0.93x

### L4 单文件计划任务（规划 + 少量工具轮 + 答复）

- 并发 1：成功 1/1，吞吐 0.03 req/s，客户端均值 33.88s，p95 33.88s，队列放大 -0.02s，延迟放大 1.00x，计划步数 [2]，跳过汇总 1/1
- 并发 2：成功 2/2，吞吐 0.05 req/s，客户端均值 37.22s，p95 37.61s，队列放大 0.02s，延迟放大 1.10x，计划步数 [2, 2]，跳过汇总 2/2

### L5 目录级复杂计划任务（规划 + 多轮工具探索 + 答复）

- 并发 1：成功 1/1，吞吐 0.01 req/s，客户端均值 87.29s，p95 87.29s，队列放大 -0.01s，延迟放大 1.00x，计划步数 [2]，跳过汇总 1/1
- 并发 2：成功 2/2，吞吐 0.02 req/s，客户端均值 84.48s，p95 89.00s，队列放大 -0.02s，延迟放大 0.97x，计划步数 [2, 2]，跳过汇总 2/2

## 6. 结论

### 6.1 极限基线结论

| 维度 | 实测基线 | 判定 |
|---|---|---|
| 框架层吞吐上限 | 约 1458 req/s（并发 10） | 远高于业务吞吐，**框架层不是瓶颈** |
| L1 闲聊寒暄 | 并发 4 时均值 1.10s，延迟放大 1.13x | **未放大**（1.13x），可稳定承载 ≥4 并发 |
| L2 概念问答（无检索） | 并发 2 时均值 12.10s，延迟放大 0.95x | **未放大**（0.95x），可稳定承载 ≥2 并发 |
| L3 内部知识问答（含检索） | 并发 2 时均值 22.25s，延迟放大 0.93x | **未放大**（0.93x），可稳定承载 ≥2 并发 |
| L4 单文件计划任务 | 并发 2 时均值 37.22s，延迟放大 1.10x | 轻度串行化（1.10x，+3.34s） |
| L5 目录级复杂计划任务 | 并发 2 时均值 84.48s，延迟放大 0.97x | **未放大**（0.97x），可稳定承载 ≥2 并发 |

### 6.2 关键发现

- **瓶颈不在本地应用**：全部档位的 `队列放大` 最大仅 0.02s，说明请求几乎不在本地事件循环排队，耗时由上游 LLM 推理与工具循环决定。
- **流式端点并非真流式**：TTFT / 总耗时 比值约 1.00，即用户需等整段答复生成完才能看到首字，这是体感慢的直接原因。
- **规划步数稳定**：流式档位观测到计划步数 [2]，说明规划收敛策略（提示词约束 + 代码裁剪）已生效。

### 6.3 若要继续逼近真实极限

- 继续抬高重量级（L4/L5）并发到 4 / 8，观察 `队列放大` 是否增长或出现上游 429/超时。
- 把轻量级（L1~L3）并发抬到 8 / 16，确认线性区间上限。
- 补装 `psutil` 采集服务端 CPU/RSS，区分“本地算力瓶颈”与“上游配额瓶颈”。
- 提升容量优先级：① 真流式（改善体感，不改总耗时）；② 多 worker（需先确认会话/工作区可跨进程）；③ LLM 客户端连接池与退避调优。

> 注：本报告为黑盒压测，未采集服务端 CPU/内存；结论仅基于本次单机、单进程、外部 LLM 环境。
