---
title: infra 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - doc:SPEC.md §1 架构定位与职责边界
  - doc:SPEC.md §3 核心模块详细规范
  - doc:SPEC.md §6 验收标准
  - doc:README.md §横向扩展与纵向兼容工程规范
confidence: medium
status: active
---

# infra 设计约束与规格
> 最不可违反的底线：**`infra` 是四层隔离的最底层，零反向依赖、全量受控、异常必收敛**。任何绕过 `WorkspacePathGuard`、绕过注册中心、打乱中间件顺序或吞没控制流异常的改动，都会直接炸穿上层状态图。
> **一致性声明（以代码为准）**：运行时已拆为 `infra/deepagent/` 子包，`deepagent_runtime.py` 仅为兼容垫片；`composite`/`memory_files`/`internal_subagents` 等 SPEC 演进项以代码实际落地判定。

## 设计原则与约束缘由
**四层隔离（DIP/OCP 落地）**：`graphs`（全局编排、人工审批门）→ `components`（业务组件、知识四层治理）→ `infra`（能力库）→ `protocols`（契约），单向依赖。**缘由**：使 infra 可独立测试、可被任意业务复用、第三方框架升级时只改防腐层。（低置信度：官方无书面理由，据目录结构与 SPEC §6 验收条目反推）

## 约束分类索引

| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 4 |
| 功能特性约束 | [[#2. 功能特性约束]] | 6 |
| 业务规则约束 | [[#3. 业务规则约束]] | 5 |
| 规格约束 | [[#4. 规格约束]] | 4 |
| 硬件约束 | [[#5. 硬件约束]] | 0（纯软件库） |
| 安全约束 | [[#6. 安全约束]] | 3 |
| 版本限定约束 | [[#7. 版本限定约束]] | 3 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 |
|---|---|---|---|
| 场景支持 | `wiki_restricted` 仅限知识库三阶段目录 | `debug` 可写，`gold`/`release` 强制只读，不支持跨阶段直写 | SPEC §3.1 |
| 场景不支持 | `ephemeral` 无 `execute` | 纯内存后端不提供 Shell，需 Shell 必须切 `local_sandbox` | SPEC §3.1 |
| 场景支持 | 主备容灾只在异步路径 | 仅 `awrap_model_call` 具备主备切换与瞬态 400 原地重发 | README §中间件 |
| 接口规格 | 上层必须从 `infra` 顶层导入 | 禁止深引子包实现，子包拆分须保留兼容垫片 | README §纵向兼容 |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|---|
| 设计原则 | 禁止裸 shell / 自建 `subprocess`，执行一律经 `GuardedLocalSandboxBackend` | 60s 超时熔断、24000 字符截断、`stdin=DEVNULL`、反退化护栏在此收口 | 绕过护栏 → 进程挂死、日志爆量、夹带写文件击穿沙箱 | SPEC §3.1 |
| 设计原则 | 所有路径访问必须经 `WorkspacePathGuard` + `_resolve_path` | 白名单 + 敏感黑名单 + 归一化统一入口 | Win32 `\\?\` 前缀与 `workspace/workspace` 双层目录重现，读取 `.env`/`.git` 泄密 | SPEC §3.1 |
| 设计原则 | `infra` 严禁 import `components`/`graphs`/`app` | 单向依赖的硬边界 | 循环依赖、无法独立测试、SPEC §6 静态扫描验收项失败 | SPEC §1.1/§6 |
| 初始化恢复 | 中间件顺序不可乱：Guard → Telemetry → ContextWindow → ToolSanitizer → `ResilientChatModel` | 洋葱链顺序即语义 | 清洗晚于调用、折叠抹掉遥测、路径归一化失效导致物理路径直传工具报错 | README §调用链路 |
| 回调检查 | 内置工具名不可覆盖（`ls/read_file/write_file/edit_file/glob/grep/execute/task/write_todos`） | 编译期剔除原生保留名 | 与框架原生注册冲突，工具被静默替换或丢失，Agent 行为不可预期 | SPEC §3.4 |
| 回退策略 | 严禁吞没 `GraphInterrupt`/`Interrupt`，必须严格透传 | 中断是控制流而非异常 | 人工审批门失效、图无法恢复执行 | SPEC §3.2 |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|---|
| 可靠性 | 一切异常必须经 `RegistryExceptionMapper` 标准化为 `DeepAgentExecutionError`（含不可变 `FailureContext`），禁止裸 raise | 声明式异常映射表驱动 | 主图 `recovery_node` 无法识别、SSE 无 FailureContext、用户侧无结构化错误码 | SPEC §3.2/§6.4 |
| 资源内存 | 工具 Provider 必须经 `@register_provider` 注册，依赖由 `inspect.signature` 反射注入 | 禁止手工 `new` 实例 | 工具不进注册表 → Agent 不可见、依赖缺失运行时报错 | README §启动阶段 |
| 资源内存 | 越权/IO 异常必须转结构化错误回传 LLM 自主纠偏，不得炸穿状态图 | 错误是给模型的可读反馈 | 异常上抛中断整个 Agent 循环，任务整体失败 | README §backends |
| 兼容性 | `DeepWorkerSpec` 为 `frozen=True`，新增字段必须可选带默认值，不得修改既有必填签名 | 纵向兼容契约 | 改签名即破坏全部存量调用方与离线验收 `tests/test_deepagent_infra.py` | SPEC §3.3 |
| 取舍缺陷 | `infra` 边界外禁止直接暴露第三方类型（`BaseChatModel`/`ReadResult`/`ModelRequest`/`ToolCallRequest`） | 必须转自有不可变模型 | 第三方框架升级污染上层，防腐层失效 | README §纵向兼容 |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 |
|---|---|---|---|---|---|
| 性能 | Shell 超时熔断 | `60s`（脚本工具 `300s`） | 运行时可配 | 超时终止子进程并返回失败 | SPEC §3.1 |
| 性能 | 输出截断 | `24,000` 字符 | 编译期固定 | 超出截断，仅保留头部 | SPEC §3.1 |
| 容量 | `recursion_limit` | `80`（SkillExecutor `120`） | 运行时可配 | 达上限图终止并报错 | SPEC §3.3 |
| 性能 | 上下文折叠保留量 | `keep_recent=12` 条轨迹 | 运行时可配 | 超出部分折叠为摘要 | README §中间件 |

## 5. 硬件约束
本仓为纯软件能力库，无板型/硬件能力约束；唯一平台相关项为 Windows 下 `execute` 自动 `chcp 65001` 切换 UTF-8 代码页（来源：SPEC §3.1）。

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 |
|---|---|---|---|
| 敏感路径黑名单 | `.env`、`.env.*`、`*.pem`、`*.key`、`.git/**` 一律拒绝读写 | SPEC §3.1 | 凭据/私钥/版本库泄漏到模型上下文 |
| 知识治理只读 | `wiki_restricted` 下 `gold`/`release` 强制只读 | SPEC §3.1 | 未经审核内容污染已发布知识库 |
| 反退化护栏 | `execute` 只跑命令本身，禁止借 shell 替代 `write_file`/`edit_file` | SPEC §3.1 | 审计链、diff 记录与权限校验全部失效 |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 |
|---|---|---|---|
| `composite` 后端 | 未落地（SPEC Phase2） | 支持 memory + local 叠加组合 | SPEC §5 |
| 脚本工具工厂 / 工具 Provider | `skills/script_tool_factory.py`、`tool_provider.py` 未落地 | 技能脚本与工具声明化注册 | SPEC §5 |
| `memory_files` / `internal_subagents` | 仅内存侧能力，未落地 | 内置子智能体与内存文件共享 | SPEC §5 |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 |
|---|---|---|
| 新增中间件 | 挂载位置满足顺序铁律、主/子智能体同构生效、≤150 行单一职责 | 初始化恢复 |
| 新增工具 Provider | 名不冲突原生保留名、标注 `priority`、依赖可反射注入 | 资源内存/回调检查 |
| 新增 backend profile | 覆盖同步+异步全量契约、接入路径守卫、复用沙箱护栏 | 场景支持/设计原则 |
| 修改异常映射规则 | `GraphInterrupt` 仍透传、`FailureContext` 不可变、错误码点分规范 | 可靠性 |
| 修改 `DeepWorkerSpec` | 只加可选字段带默认值、回写 SPEC/README 消除文档漂移 | 兼容性 |
| 修改沙箱护栏 | 超时/截断/`stdin=DEVNULL`/反退化拦截四项不得同时弱化 | 性能/安全 |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `shell_timeout_sec` 调大 | 改沙箱常量 | 长任务可跑但挂死风险与资源占用同步放大 | [[repos/infra/resource-analysis]] |
| 关闭 `enable_in_task_compaction` | 改 `DeepWorkerSpec` | token 成本与超窗失败率陡增 | [[repos/infra/specifications]] |
| `recursion_limit` 提档 | 改 spec | 单任务 LLM 轮次上限抬升，成本与延迟线性上涨 | [[repos/infra/resource-analysis]] |

## 约束影响的页面
- 隔离与依赖约束 → [[repos/infra/architecture]]
- 资源与并发约束 → [[repos/infra/resource-analysis]]
- 模块全景 → [[repos/infra/overview]]
