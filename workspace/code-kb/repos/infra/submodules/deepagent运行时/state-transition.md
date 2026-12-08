---
title: deepagent运行时-生命周期状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.__init__()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.ensure_compiled()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: high
status: active
---

# 状态迁移规则：deepagent运行时

> 状态主体是单个 `DeepAgentWorkerRunner` 实例及其持有的 `_compiled_graph`。核心链路：**未编译 → (ensure_compiled) → 已编译(缓存) → (run) 执行中 → 复用/失败**。实例无显式状态字段，状态由 `_compiled_graph is not None` 与调用栈位置组合决定。

## 状态定义

| 组合（`_compiled_graph` / 调用态） | 语义 | 是否合法 |
|---|---|---|
| `None` / 空闲 | **未编译**（初态，`__init__` 后） | ✅ |
| `None` / 编译中 | 首次 `ensure_compiled` 执行中（并发窗口） | ⚠️ 非并发安全 |
| `CompiledStateGraph` / 空闲 | **已编译**（缓存就绪） | ✅ |
| `CompiledStateGraph` / 执行中 | **运行中**（`ainvoke` 挂起中） | ✅ 可多请求并发（不同 thread_id） |
| `None` / 异常退出 | 编译失败，缓存未写入，回到未编译 | ✅ 可重试 |

## 主链路迁移图

```mermaid
stateDiagram-v2
    [*] --> 未编译: __init__()
    未编译 --> 编译中: run() → await ensure_compiled()
    编译中 --> 已编译: build_worker() 成功且缓存写入
    编译中 --> 未编译: 编译异常（缓存不落盘）
    已编译 --> 运行中: run() → _build_input_messages → ainvoke
    运行中 --> 已编译: 正常产出 → _extract_steps_and_answer
    运行中 --> 已编译: 业务异常被捕获 → AgentResponse(FAILED)
    运行中 --> 中断: GraphInterrupt / Interrupt
    中断 --> [*]: 向上抛出（等待人工/恢复）
    已编译 --> 已编译: 后续 run()（幂等命中缓存）
```

## 迁移触发条件与副作用

| # | 迁移 | 触发 | 条件 | 副作用 |
|---|---|---|---|---|
| 1 | `[*] → 未编译` | `__init__` | 同步构造，零 IO | 保存 spec / llm_client / tool_registry / skill_catalog / middleware_registry / exception_mapper |
| 2 | `未编译 → 编译中` | `run()` 首行 | `_compiled_graph is None` | 进入异步编译，非并发安全 |
| 3 | `编译中 → 已编译` | `ensure_compiled` 成功 | 七步装配全部通过 | 写入 `_compiled_graph` 缓存 |
| 4 | `编译中 → 未编译` | 编译抛错 | 后端创建/工具/中间件任一步失败 | 缓存保持 `None`，下次调用重试 |
| 5 | `已编译 → 运行中` | `run()` | 契约组装消息 + `config`（含 `thread_id`、`recursion_limit`） | `ainvoke` 挂起 |
| 6 | `运行中 → 已编译` | 正常/业务异常 | 抽取 `steps`/`final_answer` 或收敛为 `FAILED` | 返回 `AgentResponse`，缓存不变 |
| 7 | `运行中 → 中断` | 命中 `GraphInterrupt`/`Interrupt`/`DeepAgentExecutionError` | 命中显式白名单或注入 `exception_mapper` | 异常向上抛，不转 `FAILED` |

## 幂等与并发

- **`ensure_compiled` 幂等**：缓存非空直接返回同一 graph 实例，编译只发生一次（"编译期快照"语义）。
- **并发首次调用**：无锁保护，可能重复编译；生产建议装配期预热（提前 `await ensure_compiled()`）或用外部锁包裹。
- **运行态隔离**：编译后 graph 可多请求复用，但每个请求必须独立 `thread_id`，否则会话状态交叉。

## 逆向/失效路径

| 反向语义 | 说明 |
|---|---|
| 重建 runner | 唯一「重置」手段：spec 不可变，变更配置需新建 runner（回到未编译） |
| 无显式 close/reset | 无资源释放入口，graph 随实例回收 |
| 快照不刷新 | 一旦已编译，技能/工具/契约的运行期变更均不生效，只能重建 |

## 关联

- [[repos/infra/overview]]、[[repos/infra/architecture]]、[[repos/infra/submodules/受控后端与沙箱/overview]]
- 时序假设的风险说明见 [[repos/infra/submodules/deepagent运行时/feature-coupling]]
