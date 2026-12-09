---
title: DeepAgent 中间件
type: constraints
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/registry.py
  - repos/infra/deepagent/middlewares/__init__.py
  - repos/infra/deepagent/middlewares/bridge.py
  - repos/infra/deepagent/middlewares/telemetry.py
  - repos/infra/deepagent/middlewares/context_window.py
  - repos/infra/deepagent/middlewares/tool_sanitizer.py
  - repos/infra/deepagent/factory.py
  - repos/infra/deepagent/subagents.py
  - repos/infra/deepagent/runner.py
  - repos/infra/deepagent/spec.py
  - repos/infra/middlewares/deepagent_bridge.py
confidence: high
status: active
---

# infra 设计约束与规格

> **适用面**：本页约束作用于 `infra` 仓子模块「DeepAgent 中间件」（`infra/deepagent/middlewares/` 与兼容门面 `infra/middlewares/deepagent_*.py`）。
> **最不可违反的底线**：**切面必须"无状态优先、只派生请求不改共享对象、异常只映射一次、折叠不破坏 `tool_call_id` 配对"**——违反其中任一条，症状都是"图能编译、能跑，但在长任务/并发/中断场景下静默出错"。

## 设计原则与约束缘由

| 原则 | 内容 | 缘由（代码证据支撑） |
|---|---|---|
| 单一职责切面 | 一个文件一个关注点：消毒+异常边界、遥测、上下文窗口、入参修复互不混杂 | README §5 承诺"新增切面无需修改 `factory.py`/`runner.py`/`subagents.py`"；四个文件各自只实现必要钩子（`context_window` 只有 `awrap_model_call`，`tool_sanitizer` 只有 `awrap_tool_call`） |
| 声明式注册 | 装配关系是"名字序列 + 注册表"，工厂不 import 任何具体中间件类 | `registry.py` 的 `_BUILDERS` + `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`；`factory.py` 只 import `build_worker_middlewares` |
| 主/子同构 | 主图与每个子智能体走同一 `build_pipeline`，只差 `scoped_name`/`max_rounds`/`order` | `prepare_subagents()` 对每个子智能体重建链，支持 `middleware_order` 子集 |
| 派生而非修改 | 一律用 `request.override(...)` 产出新请求，不就地修改共享消息对象 | `context_window`、`tool_sanitizer` 全部走 `override`；折叠生成新 `ToolMessage` 实例 |
| 边界内收敛 | 本子模块只做"形状与工序"治理，语义判定交兄弟子模块 | 路径**权限**归 `backends/permissions.py`，异常**语义**归 `RegistryExceptionMapper`，消毒**规则**归 `InputSanitizationPipeline`（(低置信度) 于原则层面属设计意图推断，代码只体现"注入而非内联"） |

## 约束分类索引

| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 9 |
| 功能特性约束 | [[#2. 功能特性约束]] | 14 |
| 业务规则约束 | [[#3. 业务规则约束]] | 18 |
| 规格约束 | [[#4. 规格约束]] | 10 |
| 硬件约束 | [[#5. 硬件约束]] | 1 |
| 安全约束 | [[#6. 安全约束]] | 5 |
| 版本限定约束 | [[#7. 版本限定约束]] | 3 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | ephemeral 后端不启用路径归一化 | `backend_profile == "ephemeral"` → `effective_ws=None` → `tool_sanitizer` 构建器返回 `None`，切面整层缺席；此时模型传物理路径/重复根前缀不会有任何修复 | code:infra/deepagent/factory.py:build_worker() ; code:infra/deepagent/middlewares/__init__.py:_build_tool_sanitizer() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 场景支持 | 关闭任务内压缩即关闭整层治理 | `spec.enable_in_task_compaction=False` → `context_window` 缺席：折叠、轮次预算、收口提醒、检查点门禁**全部失效**，只剩 `recursion_limit` 兜底 | code:infra/deepagent/middlewares/__init__.py:_build_context_window() | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 场景支持 | 原子单步任务允许随时早退 | 模型从未调用 `write_todos` → `_extract_latest_todos` 返回空 → 门禁直接放行，不注入 nudge | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 场景支持 | 子智能体可局部精简切面 | 子智能体配置字典可带 `middleware_order`（如 `("guard","telemetry")`），按该子集建链；未带则用默认四件 | code:infra/deepagent/subagents.py:prepare_subagents() | [[repos/infra/submodules/DeepAgent 中间件/api-both]] |
| 可配置参数 | 切面参数在构造期固化 | `keep_recent`/`tool_msg_threshold`/`enable_nudge`/`max_rounds`/`workspace_root` 均为 `__init__` 入参，运行中不可改；要改必须重建图（重编 `CompiledStateGraph`） | code:infra/deepagent/middlewares/context_window.py:__init__() | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 可配置参数 | `tool_msg_threshold` 无配置入口 | 只能改代码默认值 500，`DeepWorkerSpec` 未暴露该字段 | code:infra/deepagent/spec.py:DeepWorkerSpec | — |
| 接口规格 | `order` 中每个名字必须已注册 | 未注册名抛 `KeyError`（消息含已注册名单）；即"改顺序安全、写错名会炸" | code:infra/deepagent/middlewares/registry.py:build_pipeline() | [[repos/infra/submodules/DeepAgent 中间件/api-both]] |
| 接口规格 | 注册依赖**包**导入 | 四个构建器在 `infra/deepagent/middlewares/__init__.py` 内以装饰器登记；只 import 子模块（如 `from infra.deepagent.middlewares.registry import Registry`）**不会**触发 `__init__` 里的注册 → 直接 `build_pipeline` 会 `KeyError` | code:infra/deepagent/middlewares/__init__.py | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 接口规格 | 构建器返回 `None` 即按配置裁剪 | 构建器签名固定为 `(MiddlewareBuildContext) -> Optional[AgentMiddleware]`；`None` 表示"本配置下不需要该切面"，不报错 | code:infra/deepagent/middlewares/registry.py:MiddlewareBuilder | — |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 一个切面只做一类事 | 消毒+映射、遥测、窗口预算、入参修复分属四个文件；单文件建议 ≤150 行（当前最大 `context_window.py` 252 行含注释） | 职责混杂后无法通过 `middleware_order` 局部裁剪，子智能体只能全开或全关 | code:infra/deepagent/README.md:§5 | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 设计原则 | 工厂不感知具体中间件类 | `factory.py` 只调用 `build_worker_middlewares`，不 import `DeepAgentGuardMiddleware` 等具体类 | 在工厂内直接 new 具体切面 = 破坏"新增切面不改工厂"承诺，主/子链易分叉 | code:infra/deepagent/factory.py:build_worker() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 设计原则 | 主/子智能体链必须同构 | 两侧都经 `build_pipeline`，避免"主管、子不管"的治理盲区 | 子智能体（并发主力）逃逸治理：无遥测、无折叠、路径不归一 | code:infra/deepagent/subagents.py:prepare_subagents() | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 初始化恢复 | 注册表是类级可变全局，只在导入期写 | `DeepAgentMiddlewareRegistry._BUILDERS` 是类属性 `Dict`，无锁保护；预期写入时机 = 模块导入期 | 运行期动态 `register` 会造成跨请求行为漂移且非线程安全 | code:infra/deepagent/middlewares/registry.py:_BUILDERS | — |
| 初始化恢复 | 同名注册静默覆盖 | `register` 直接 `cls._BUILDERS[name] = fn`，无重复检测 | 后导入模块可静默替换内置切面，排障时"代码是 A、跑的是 B" | code:infra/deepagent/middlewares/registry.py:register() | — |
| 兼容性 | 兼容门面必须同符号同 `__all__` | `infra/middlewares/deepagent_*.py` 四文件仅 `re-export`，`__all__` 与真实模块同名符号一一对应 | 门面漏导出 → 旧 import 路径 `ImportError`；门面与实现漂移 → 两套"同名不同物" | code:infra/middlewares/deepagent_bridge.py | [[repos/infra/submodules/DeepAgent 中间件/api-both]] |
| 兼容性 | `DeepAgentExecutionError` 必须继承 `AgentBusinessError` | 上游可能 `except AgentBusinessError` 统一兜底；继承链断裂会让标准化异常变成"未知异常" | 错误码/用户提示丢失，上层降级逻辑不触发 | code:infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError | — |
| 特性开关 | 两处 `None` 裁剪点即两个运行时开关 | 开关不由宏控制而由配置派生：`enable_in_task_compaction`、`effective_ws` 是否非空 | 开关状态与文档/排障直觉不一致（"为什么没有折叠日志？"） | code:infra/deepagent/middlewares/__init__.py | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 回调检查 | 检查点门禁只认 `completed` | 只要存在 `status != "completed"` 的 todo 就拉回；不区分 `pending`/`in_progress`/其它值 | 模型写 `done`/`finished` 等同义词 → 永远被拉回直到硬熔断 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 场景级联 | 硬熔断三连动作必须成套 | ① 追加 `[SYSTEM HARD STOP]` ② `override(tools=[])` ③ 返回后清空 `last_ai.tool_calls`，内容为空则补兜底文案 | 漏 ③ → 图仍看到待执行的 `tool_calls` 却无工具可用 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 场景级联 | 门禁/截断续推会二次调用模型 | 自环路径以 `[*messages, last_ai, nudge]` **再调一次 `handler`**（同轮号） | 成本/延迟翻倍；遥测轮次计数多记一次；若 nudge 内容不当会引发反复自环 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 回退策略 | `mapper`/`sanitizer` 缺失即降级不报错 | `exception_mapper=None` → 异常原样抛出（不标准化）；`sanitizer=None` → 回落 `InputSanitizationPipeline()` 默认实例 | 误以为"异常已被标准化"而上层再无兜底 → 用户看到原始堆栈 | code:infra/deepagent/middlewares/bridge.py:_raise_mapped_if_configured() | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 回退策略 | `UnicodeError` 降级为可操作提示 | 工具侧编码异常**不映射**为标准异常，而返回 `[TOOL_ERROR]` 提示 + 建议缩小检索范围（`path`/`glob`） | 映射成致命错误会让一次编码问题中断整个任务 | code:infra/deepagent/middlewares/bridge.py:awrap_tool_call() | — |
| 回退策略 | 归一化失败返回原路径 | `relative_to()` 抛 `ValueError`（越界）时原样返回 `raw_path`，不抛异常、不纠正 | 若改为抛错，会把"路径越界"伪装成本模块故障，掩盖 `permissions` 的真实拒绝 | code:infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path() | — |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 中断异常必须按 `type(exc).__name__` 放行 | 判定 `in ("GraphInterrupt","Interrupt")`，不用 `isinstance`（框架可能抛不同模块同名类/包装类） | 人工审批中断被映射成致命错误 → 审批流中断、checkpointer 状态失配 | code:infra/deepagent/middlewares/bridge.py ; code:infra/deepagent/middlewares/telemetry.py:awrap_tool_call() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 业务逻辑 | 自引用异常链防护 | `map_deepagent_exception` 对已是 `DeepAgentExecutionError` 的输入原样返回；`_raise_mapped_if_configured` 再判 `mapped is exc` 后 `raise exc` | `raise x from x` 触发 `TypeError: exception causes itself`，直接吞掉真实错误 | code:infra/deepagent/middlewares/bridge.py | — |
| 业务逻辑 | 折叠只动超阈值字符串 `ToolMessage` | 仅 `isinstance(ToolMessage)` 且 `content` 为 `str` 且长度 > `tool_msg_threshold` 才折叠；`AIMessage`/`HumanMessage` 永不折叠 | 折叠掉 `AIMessage.tool_calls` 对应的结构信息 → 图配对失败或丢失行动记录 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | [[repos/infra/submodules/DeepAgent 中间件/data-models]] |
| 业务逻辑 | 折叠必须保留 `tool_call_id` 与 `name` | 新 `ToolMessage(tool_call_id=msg.tool_call_id, name=getattr(msg,"name",None))` | 配对断裂 → LangGraph 抛"找不到对应 tool_call"类错误，长任务必崩 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | — |
| 业务逻辑 | 头部锚点止于首条 `HumanMessage` | `head_end` = 首个 `HumanMessage` 的下标 + 1；之前（如 SystemMessage）全部永久保留 | 锚点选错 → 初始任务指令被折叠/挤出，模型"忘记目标" | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | — |
| 业务逻辑 | 短消息序列不折叠、不 override | `len <= keep_recent + 2` 直接返回原列表；折叠后无变化时也不 `override` | 每轮无谓重建请求 → 额外开销，且可能破坏模型侧 prefix cache | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | — |
| 业务逻辑 | 仅在内容变化时返回状态更新 | `abefore_agent` 若清洗结果与原文相同则返回 `None`（不写回 state） | 无条件写回 state 会制造无意义的图检查点/持久化写入 | code:infra/deepagent/middlewares/bridge.py:abefore_agent() | — |
| 业务逻辑 | 只清洗最后一条 `str` 型 `HumanMessage` | 多模态内容（list 结构）与非末位历史消息不消毒 | 误以为全量历史已消毒 → 二次注入风险缺口 | code:infra/deepagent/middlewares/bridge.py:abefore_agent() | — |
| 业务逻辑 | 虚拟路径判定与盘符排除 | `/` 开头且第 3 字符不是 `:` 才按虚拟路径处理；相对路径先去 `./\`、反斜杠转 `/`、去 `{root_name}/` 前缀 | 不排除盘符 → Windows `C:\ws\a` 被误当虚拟路径；不处理分隔符 → 混用反斜杠时不归一 | code:infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path() | — |
| 并发 | `telemetry._round_counter` 是跨请求共享的实例状态 | 切面实例随编译后的图被 `DeepAgentWorkerRunner` 缓存复用；`abefore_agent` 归零 + 每次 `awrap_model_call` 自增，均无锁 | 并发多 `thread_id` 时轮次串号、归零互相覆盖（**仅影响遥测展示**，不影响熔断判定） | code:infra/deepagent/middlewares/telemetry.py ; code:infra/deepagent/runner.py:ensure_compiled() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 并发 | 注册表无锁，禁止运行期写 | `_BUILDERS` 普通 `dict`，无 `Lock`；仅导入期单线程写安全 | 热插拔切面 → 迭代时 `RuntimeError: dictionary changed size during iteration` 或行为漂移 | code:infra/deepagent/middlewares/registry.py | — |
| 可靠性 | 门禁无次数上限，最终由熔断收口 | 只要检查点未全 `completed` 就反复拉回；唯一止损是 `current_round >= max_rounds` 硬熔断 | 若同时关掉 `max_rounds`（`None`）又开着门禁 → 理论无限自环（每次翻倍成本） | code:infra/deepagent/middlewares/context_window.py | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 可靠性 | 异常只标准化一次 | `guard` 内映射 + `runner.run()` 顶层兜底，两处都以 `isinstance(exc, DeepAgentExecutionError)` 短路；失败阶段信息取最初映射 | 重复映射会把已标准化的 `error_message` 再包一层 `[DeepAgentExecutionError] ...`，错误码失真 | code:infra/deepagent/middlewares/bridge.py ; code:infra/deepagent/runner.py:run() | — |
| 资源内存 | 每轮对消息序列做 O(n) 浅拷贝 | `list(messages)` + 三区重组，产生新列表（元素共享引用） | 超长会话（数千条）每轮额外拷贝；折叠的收益必须大于该成本 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() | [[repos/infra/submodules/DeepAgent 中间件/data-models]] |
| 取舍缺陷 | `max_rounds` 三处硬编码且 `spec.max_rounds` 死配置 | `factory` 55（主图）、`subagents` 14（子图）、`DeepWorkerSpec.max_rounds=10`（无消费者） | 调 `spec.max_rounds` 完全无效，运维会误判预算；主/子预算失衡 | code:infra/deepagent/factory.py ; code:infra/deepagent/subagents.py ; code:infra/deepagent/spec.py | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 取舍缺陷 | 文档与实现漂移 | README 称子智能体默认 `max_rounds=8`（实为 14）；README 目录图仍列 `local_json_healer.py`/`model_failover.py`（目录已无此文件） | 按文档排障会找错文件、按错预算估算 | code:infra/deepagent/README.md:§4.2 ; code:infra/README.md:§目录结构 | — |
| 取舍缺陷 | nudge 文案硬编码外部子系统命名 | 收口提醒写死 `memory__store_note`、`MemoryRef: info_xxx`、`write_file`/`edit_file` | memory 工具改名/编号规则变更 → 提示指向不存在的工具，模型空转一轮后被硬熔断 | code:infra/deepagent/middlewares/context_window.py:awrap_model_call() | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 取舍缺陷 | 类 docstring 与实现不符 | `DeepAgentContextWindowMiddleware` 注释称"两段式轮次预算熔断"，实现为"收口提醒 + 硬熔断 + 检查点门禁"三段 | 读者据注释判断"没有门禁"，误判早退行为来源 | code:infra/deepagent/middlewares/context_window.py | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `in_task_keep_recent` / `keep_recent` | 12 条 | 运行时可配（`spec.in_task_keep_recent`） | 尾部保真条数不足时整体不折叠 | code:infra/deepagent/spec.py ; code:infra/deepagent/middlewares/context_window.py | 与 `DeepWorkerSpec` 同名同默认，一致 | [[repos/infra/submodules/DeepAgent 中间件/data-models]] |
| 容量 | `tool_msg_threshold` | 500 字符 | 仅改代码（无 spec 入口） | 未超阈值不折叠 | code:infra/deepagent/middlewares/context_window.py | — | — |
| 容量 | 折叠摘要预览 | 前 200 字符（换行折叠为空格） | 编译期固定 | 超出即截断加 `...` | 同上 | — | — |
| 容量 | 工具入参摘要 | 总 160 字符；单键值 90 字符 | 编译期固定 | 截断加 `...`；`task` 特化为 `subagent=…, task=…` | code:infra/deepagent/middlewares/telemetry.py | — | — |
| 容量 | 工具结果预览 | 120 字符 | 编译期固定 | 空内容显示 `<empty>`，`None` 显示 `None` | 同上 | — | — |
| 容量 | 门禁列出未完成项 | 最多 5 条 | 编译期固定 | 其余用 `...` 省略在提示外 | code:infra/deepagent/middlewares/context_window.py | — | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 容量 | 折叠短路阈值 | `keep_recent + 2` = 14 条 | 随 `keep_recent` 变 | 未超即直接返回原列表对象 | 同上 | 额外 `+2` 为头锚点预留位 | — |
| 性能 | 轮次预算 `max_rounds` | 主图 55 / 子图 14 / spec 默认 10 | 主图与子图写死在调用点 | 到达即硬熔断（`tools=[]`） | code:infra/deepagent/factory.py ; code:infra/deepagent/subagents.py ; code:infra/deepagent/spec.py | **不一致**：`spec.max_rounds` 无消费者 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 性能 | 图递归上限 `recursion_limit` | 120 | 运行时可配（`spec.recursion_limit`），`runner` 逐次传入 | LangGraph 抛递归超限 | code:infra/deepagent/runner.py:run() | 与 `max_rounds` 是两道独立闸门：前者按图步数、后者按模型轮次 | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 内存 | 每轮消息列表拷贝 | O(n) 浅拷贝 + 三区重组 | — | — | code:infra/deepagent/middlewares/context_window.py | 元素为引用共享，不深拷贝消息体 | — |

## 5. 硬件约束

| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
| 平台差异 | Windows 盘符路径判定 | `normalize_to_virtual_path` 用 `clean[2] == ':'` 识别盘符绝对路径；相对路径分支会把 `\` 统一替换为 `/` | code:infra/deepagent/middlewares/tool_sanitizer.py | Linux/macOS 下该分支恒不命中，行为等价；跨平台部署时同一入参可能归一出不同结果 | — |

> 本子模块无板型/硬件开关/静态内存布局类约束。

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 入口消毒是模型侧唯一防线 | `awrap_model_call`/`abefore_agent` 是消息进入模型的最后可拦截点；消毒只覆盖最后一条 `HumanMessage` | code:infra/deepagent/middlewares/bridge.py | 绕过该点（如自建直连模型调用）等于零消毒 | [[repos/infra/submodules/DeepAgent 中间件/overview]] |
| 物理路径不得泄给模型 | 工具层统一使用虚拟路径 `/xxx`，物理绝对路径被静默归一化，避免暴露宿主机目录结构 | code:infra/deepagent/middlewares/tool_sanitizer.py | 关掉该切面（ephemeral 除外）→ 报错信息可能带出真实物理路径 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 遥测摘要可能携带敏感参数 | 入参摘要取 `path/file_path/command/pattern/query/doc_path/action/url` 等键并写入日志与 `component_status` | code:infra/deepagent/middlewares/telemetry.py | 命令中若含密钥/内网地址，依赖 `observability.ContextAndSanitizeFilter` 脱敏；本模块**自身不脱敏**，新增敏感键名即形成泄漏面 | — |
| 异常载荷由映射器负责脱敏 | 原始输出经 `RegistryExceptionMapper._sanitize_and_truncate`，本模块只做 `raw_output` 透传 | code:infra/deepagent/middlewares/bridge.py ; code:infra/registry_exception_mapper.py | 在切面内自行拼接 `str(exc)` 到用户提示会绕过脱敏 | — |
| 中断放行不得吞掉人工审批 | `GraphInterrupt`/`Interrupt` 必须原样上抛，不得记录为失败、不得映射 | code:infra/deepagent/middlewares/bridge.py ; code:infra/deepagent/middlewares/telemetry.py | 人工审批被当成错误 → 审批流中断，checkpointer 无法 resume | — |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 兼容门面短期保留 | `infra/middlewares/deepagent_*.py` 仅为 `re-export`（4 文件 29 行），实现已迁至 `infra/deepagent/middlewares/` | README 未声明废弃期限；`infra/deepagent_runtime.py` 同样为兼容门面 | code:infra/middlewares ; code:infra/deepagent_runtime.py | [[repos/infra/submodules/DeepAgent 中间件/api-both]] |
| 文档漂移待修 | README §2 目录图与 §4.2 预算数字落后于实现（`max_rounds` 8 vs 14、已删中间件文件仍在图内） | 需 README 与 `spec.max_rounds` 一并校正 | code:infra/deepagent/README.md | — |
| 新增切面扩展位已预留 | 三步法（新建文件 → `__init__` 登记 → 追加 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`）；README 以"工具输出截断"为例 | 若实现 output truncator，须放在 `tool_sanitizer` 之后（同一工具侧钩子，顺序决定谁先看到 handler 结果） | code:infra/deepagent/README.md:§5 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 新增/删除一个切面 | `__init__` 登记 + `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 追加 + 子智能体 `middleware_order` 默认值 + README §4.3 表格 | 接口规格/设计原则 | [[repos/infra/submodules/DeepAgent 中间件/api-both]] |
| 调整切面顺序 | 异常可见性（`guard` 是否仍在外层）、`[TOOL_ERROR]` 降级时机、`telemetry` 记录的是原始还是已映射异常 | 业务逻辑/并发 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 修改折叠策略（阈值/保留条数） | `tool_call_id`/`name` 配对、头部锚点、`keep_recent + 2` 短路、`override` 触发条件 | 业务逻辑/可靠性 | [[repos/infra/submodules/DeepAgent 中间件/data-models]] |
| 修改轮次预算 | 三处 `max_rounds`（55/14/10）、`max_rounds >= 2` 保护、`== max_rounds-1` 分支、硬熔断三连动作 | 规格/场景级联 | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 修改 nudge 文案或检查点判定 | `write_todos` 工具名、`todos[].status/content` 字段名、`memory__store_note`/`MemoryRef` 命名、门禁是否会无限拉回 | 业务逻辑/取舍缺陷 | — |
| 修改工具集合或参数键名 | `_VIRTUAL_FS_TOOLS`、`execute` 的 `timeout`、`path`/`file_path` 键 | 业务逻辑 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| 修改虚拟路径规则 | `backends/permissions` 根目录与白名单一致性、`Path(workspace_root).name` 前缀剥离、Windows 盘符分支 | 业务逻辑/平台差异 | — |
| 修改遥测事件字段或 `phase` | 流式消费端筛选逻辑、日志脱敏过滤器覆盖的键、contextvar 是否仍可达 | 安全约束/并发 | — |
| 修改 `DeepAgentExecutionError` 结构 | `AgentBusinessError` 继承链、`category`→`error_code`、`metadata["user_friendly_hint"]` 键名、上游 `except` 子句 | 兼容性 | — |
| 更换 `effective_ws` 判定（后端 profile） | `tool_sanitizer` 是否存在、模型拿到的路径形态、e2e 用例是否仍覆盖物理路径分支 | 场景支持 | — |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `enable_in_task_compaction` → `False` | 改 spec | 折叠/预算/收口提醒/门禁全部下线；长任务仅剩 `recursion_limit=120` 兜底 | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| `backend_profile` → `ephemeral` | 改 spec | `effective_ws=None` → 路径归一化与 `timeout` 剥离失效；模型传物理路径直接报错 | [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]] |
| `in_task_keep_recent` 调大 | 改 spec | 保留更多完整轨迹 → token 成本上升、折叠触发点后移；`keep_recent+2` 短路阈值同步变化 | — |
| `enable_telemetry` → `False` | 改 spec | `component_status` 事件停止（前端无实时进度），`logger.info` 仍在 | — |
| 主图 `max_rounds` 55 → N | 改 `factory.py` | 收口提醒轮位置（N-1）与硬熔断轮（N）整体移动；子图不受影响 | [[repos/infra/submodules/DeepAgent 中间件/state-transition]] |
| 子智能体 `max_rounds` 14 → N | 改 `subagents.py` | 并发子智能体的单步执行深度变化；与主图预算的比值失衡会导致"子步过浅" | — |
| `workspace_root` 目录重命名 | 改部署配置 | `resolved_ws.name` 变化 → 旧会话历史中的虚拟路径前缀剥离规则整体偏移 | — |
| 注入/撤掉 `exception_mapper` | 改装配 | `guard` 从"标准化异常"退化为"原样抛出"；`runner` 顶层兜底仍生效（若同样未注入则返回 `AgentResponse(status=FAILED)`） | — |

## 约束影响的页面

- 业务场景约束 → [[repos/infra/submodules/DeepAgent 中间件/overview]]、[[repos/infra/submodules/DeepAgent 中间件/api-both]]
- 功能特性约束 → [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]、[[repos/infra/submodules/DeepAgent 中间件/state-transition]]
- 业务规则约束 → [[repos/infra/submodules/DeepAgent 中间件/data-models]]、[[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]
- 规格约束 → [[repos/infra/submodules/DeepAgent 中间件/data-models]]
- 硬件约束（平台差异） → [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]
- 安全约束 → [[repos/infra/submodules/DeepAgent 中间件/overview]]、[[repos/infra/submodules/DeepAgent 中间件/api-both]]
- 版本限定约束 → [[repos/infra/submodules/DeepAgent 中间件/api-both]]

---

## 附录A: 决策追溯

| 决策点 | 选择方案 | 否决方案 | 否决原因 | 选择理由 | 来源 |
|---|---|---|---|---|---|
| 切面如何被发现 | 装饰器 + 名字注册表（`_BUILDERS`） | 在 `factory.py` 里硬编码切面列表 | 每加一个切面要改工厂与子智能体装配两处，主/子链易分叉 | 新增切面零改工厂，顺序集中在 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 一处 | code:infra/deepagent/middlewares/registry.py ; README §5 |
| 异常标准化放在哪 | 最外层 `guard` 钩子内映射 + `runner` 顶层兜底 | 只在 `runner.run()` 一处映射 | 拿不到 `tool_name` 等钩子内上下文（`extra_metadata={"tool_name": ...}`），`failed_stage` 也无法区分主/子智能体 | 钩子内信息最全，顶层兜底保证不逃逸 | code:infra/deepagent/middlewares/bridge.py ; code:infra/deepagent/runner.py |
| 如何改写请求 | `request.override(...)` 派生新请求 | 就地修改 `request.messages` / `tool_call.args` | 消息对象在各切面与图状态间共享，就地改会污染其它切面与检查点 | 派生式改写天然可回退、可判断"是否变化" | code:infra/deepagent/middlewares/context_window.py ; code:infra/deepagent/middlewares/tool_sanitizer.py |
| 如何识别人工审批中断 | `type(exc).__name__` 字符串匹配 | `isinstance(exc, GraphInterrupt)` | 框架可能抛出包装类或不同模块同名类，`isinstance` 会漏判 | 按类名放行更鲁棒（代价是改名即失效，需随框架升级核对） | code:infra/deepagent/middlewares/bridge.py |
| 轮次预算如何落地 | 倒数第 2 轮注入"立即直写记忆"提醒 + 末轮 `tools=[]` 硬熔断 | 只在末轮硬熔断 | 末轮才禁用工具时，本步产物尚未落盘/未写入记忆 → 交卷即丢结果 | 先提醒收口、再强制交卷，避免"最后一轮才发现没保存" | code:infra/deepagent/middlewares/context_window.py |
| 早退如何判定 | 以 `write_todos` 检查点完成度为准，未创建检查点即放行 | 以"模型是否输出过渡语"等启发式判定 | 文案判定不可靠（模型措辞多变），易误拉回 | 检查点是结构化真相；缺失检查点视为原子单步 | code:infra/deepagent/middlewares/context_window.py |
| 折叠的锚点策略 | 永久保留"首条 HumanMessage 之前 + 之后 `keep_recent` 条" | 只按条数截断（FIFO） | FIFO 会挤掉初始任务指令与 system 约束，模型"忘记目标" | 头尾双锚点兼顾目标保真与近期上下文 | code:infra/deepagent/middlewares/context_window.py:compact_tool_messages() |
