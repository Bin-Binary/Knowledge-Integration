---
title: deepagent运行时-约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/spec.py:DeepWorkerSpec
  - infra/deepagent/spec.py:extract_chat_models()
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.ensure_compiled()
  - infra/deepagent/subagents.py:prepare_subagents()
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
confidence: high
status: active
---

# 约束：deepagent运行时

> 硬约束来自三处：`DeepWorkerSpec` 的不可变声明、LangGraph/DeepAgents 的参数契约、以及懒编译缓存带来的时序假设。

## 配置约束（`DeepWorkerSpec`）

| 约束 | 说明 | 违反后果 |
|---|---|---|
| 实例不可变 | `model_config = ConfigDict(frozen=True)`，编译期全域共享同一实例 | `ValidationError`（赋值被拒） |
| `backend_profile` 必填 | 决定 `BackendFactory.create()` 的产出类型与可用工具面 | 编译期后端创建失败 |
| `allowed_roots` 白名单 | 文件类工具的可达目录边界，交由后端强制执行 | 越界访问被后端拒绝 |
| `recursion_limit` 上限 | 传入图 `config`，约束单次运行的最大步数 | `GraphRecursionError` |
| `system_prompt` 静态 | 编译期固化进图，运行期不可改 | 想改提示必须重建 runner |
| `backup_model` 形参无效 | `extract_chat_models()` 内显式丢弃 | 传入备份模型无任何效果 |

## 只读/不可变约束

- **`frozen=True`**：spec 全字段只读，禁止在 factory/runner 内修改；需要变体时新建 spec。
- **模块级常量只读**：`DEEPAGENTS_RESERVED_TOOL_NAMES`、`SUBAGENT_INHERITED_READONLY_TOOLS`、`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 为元组常量，运行期不得改为可变序列。

## 编译期约束（`build_worker`）

1. **唯一入口**：仅 `DeepAgentRuntimeFactory.build_worker()` 可调 `create_deep_agent`，其他代码不得自行编译，否则中间件/契约/子智能体装配会被跳过。
2. **工具名冲突丢弃**：与原生工具名撞名的注册工具被过滤并告警，不抛异常——因此「工具消失」是静默的，排障需看日志。
3. **契约文件必存在**：`AGENTS.md` 路径由 `load_agents_contract()` 解析，缺失时降级为空文本（不阻断）。
4. **技能目录一次性快照**：编译后新增技能不生效。
5. **子智能体只读继承**：只注入 `SUBAGENT_INHERITED_READONLY_TOOLS`，写类工具不继承；子链 `max_rounds=8` 固定上限。

## 运行期约束（`run`）

| 约束 | 说明 |
|---|---|
| 必须先编译 | `run()` 内部首行 `await ensure_compiled()`，幂等；直接触碰 `_compiled_graph` 视为违规 |
| 消息构造单向 | 输入 = `history + [HumanMessage(current_input)] (+ rag_block 注入系统侧)`，不回写调用方对象 |
| 状态外置 | checkpointer/`thread_id` 由 `config` 透传，runner 不持有会话内存 |
| 异常收敛 | 默认吞异常转 `AgentResponse(status=FAILED)`；`GraphInterrupt`/`Interrupt` 必须向上抛以支持人工介入 |
| 无工具调用兜底 | 模型直答时补 `deepagent_direct_reply` 步骤，保证步进序列非空 |

## 并发约束

- 单 runner 实例的 `ensure_compiled()` 非并发安全（缓存写入无锁）：并发首次调用可能重复编译；建议在装配期预热或加外部锁。
- 编译完成后的 graph 可多请求复用，但每次 `run` 必须携带独立 `thread_id`，否则上下文交叉污染。

## 关联

- [[repos/infra/overview]]、[[repos/infra/architecture]]、[[repos/infra/submodules/受控后端与沙箱/overview]]
- 时序细节见 [[repos/infra/submodules/deepagent运行时/state-transition]]
