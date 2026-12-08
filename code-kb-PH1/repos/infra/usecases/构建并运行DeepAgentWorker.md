---
title: 用例 · 构建并运行一个 DeepAgent Worker
type: repo-usecase
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run
confidence: high
status: active
---

# 用例：构建并运行一个 DeepAgent Worker

**角色**：上层应用开发者（编排层）。
**目标**：用一段声明式规格得到一个可执行 agent，并跑一次任务。
**前置**：已确定工作区根目录、模型、以及该 agent 需要的能力范围。

## 主流程

1. 声明 `DeepWorkerSpec`：身份（worker 名）、system prompt、模型、工具范围、是否需要子智能体、backend 档位、观测开关。
2. 调 `build_worker(spec)` 完成装配：backend → 模型（含容灾包裹）→ 工具集（发现+过滤）→ 中间件链 → 编译图并缓存。
3. 用 `DeepAgentWorkerRunner` 跑一次 run，拿到最终消息与中间件摘要。
4. 如需多轮对话，会话状态由上层 graph 持有；runner 只保证单次 run 内自洽。

## 关键判断点

| 判断点 | 建议 | 理由 |
|---|---|---|
| backend 档位 | 只读知识库用 `wiki_restricted`；需要执行命令才用 `local_sandbox` | 档位决定 shell 与写权限，宁紧勿松 |
| 工具范围 | 显式白名单，不用默认全集 | 自动发现会隐式扩张能力 |
| 是否给子智能体 | 任务可分解且子任务只读时给 | 子智能体只有只读工具子集 |
| 观测开关 | 生产开，压测按需关 | 观测成本与日志体量相关 |

## 成功判据

- 装配一次成功且无"半成品图"。
- 首次 run 的输出中，工具调用都能被正确裁决（无意外拒绝）。
- 日志里能看到本次 run 的 trace 归属（观测已生效）。

## 常见失败

| 现象 | 根因 | 处置 |
|---|---|---|
| 工具莫名不可见 | 白名单/过滤规则与包发现范围不一致 | 核对过滤条件与 `DEFAULT_TOOL_PACKAGES` |
| 每次都重新编译图 | spec 每次新建（对象不等）导致缓存未命中 | 复用 spec 实例 |
| 子智能体报权限错误 | 子智能体只有只读工具 | 需要写能力就下放到父 agent |
| 上下文爆窗 | 工具输出过大且未开压缩 | 开启 in-task compaction 并调阈值 |

## 相关页面

- 装配细节：[[repos/infra/submodules/DeepAgent运行时装配/overview]]
- 执行链路：[[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]
- 约束：[[repos/infra/submodules/DeepAgent运行时装配/constrains]]
