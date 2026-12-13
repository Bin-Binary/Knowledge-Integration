---
title: 系统架构：智能体运行时基础设施
type: system-architecture
created: 2026-06-10
updated: 2026-06-10
repo: global
sources:
  - sources/infra/__init__.py
  - sources/infra/README.md
  - sources/infra/SPEC.md
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
confidence: medium
status: active
---

# 系统架构：智能体运行时基础设施

> 本页是跨仓视角的系统级叙事，回答"这套系统的骨架是怎么长起来的、边界在哪、哪些对端还没接上"。
> 仓内分层细节读 [[repos/infra/architecture]]；覆盖深度与待接合边读 [[global/architecture/coverage]]；知识库入口读 [[index]]。

## 1. 系统定位与架构边界

本系统当前由一个仓构成：`infra`。它的形态决定了整个架构叙事的形态——这是一个**库（library）而非服务**：没有进程守护、没有网络监听、没有 CLI 入口，`infra/__init__.py` 的 `__all__` 共 22 个符号就是它全部的对外面。因此"架构"在这里不是部署拓扑问题，而是**装配拓扑**问题：上层业务 agent 在自己的进程里，用一份声明式配置把本库装配成一张可执行的 agent 图，然后逐次驱动它。

架构边界由此确定，且被 SPEC 固化为硬约束：**反向依赖禁令**——`infra` 对上层 `components/`、`graphs/`、`app/` 的导入数为 0。库不知道谁在用它，也不允许知道。这条约束解释了很多设计取向：为什么所有失败都要归一为数据化失败上下文而不是抛自定义异常族，为什么所有 IO 错误都回灌给模型而不是炸到调用方——因为库不能假设调用方有处理这些异常的能力。

## 2. 整体架构图

```mermaid
graph TB
    subgraph CALLER["调用方（未 ingest · 对端）"]
        BIZ["业务 agent 仓<br/>构造 DeepWorkerSpec · 消费 AgentResult"]
        LLMGW["LLM provider / 网关<br/>HTTP 契约"]
        MCPSRV["外部 MCP Server<br/>JSON-RPC 契约"]
        EVTCON["事件消费方 / 观测平台<br/>event 契约"]
    end

    subgraph FACADE["① 门面层 infra/__init__.py（22 符号）"]
        F1["执行门面<br/>ExecutionContext / AgentResult"]
        F2["后端守卫 · 观测 · 模型异常<br/>约定式扩展点"]
    end

    subgraph ASSEMBLY["② 装配层 deepagent/"]
        A1["运行时配置规范<br/>DeepWorkerSpec（frozen）"]
        A2["运行时工厂<br/>DeepAgentRuntimeFactory.build_worker()"]
        A3["子智能体装配与中间件链<br/>洋葱链顺序治理 · 保留工具名剔除"]
        A4["执行器<br/>DeepAgentWorkerRunner.run()（懒编译）"]
    end

    subgraph MODEL["③ 模型层 llm/"]
        M1["适配器 / 协议 / 注册<br/>统一 chat · embedding 实例"]
        M2["韧性聊天模型包装<br/>ResilientChatModel(primary, backup)"]
        M3["JSON 容错修复 + 输入清洗管道<br/>sanitization_pipeline"]
    end

    subgraph CAP["④ 能力供给 tools/ · skills/ · mcp/"]
        C1["工具自发现注册<br/>聚合总表 → 按 Agent 求交裁剪"]
        C2["技能目录加载与桥接"]
        C3["MCP 客户端生命周期与工具描述转换"]
    end

    subgraph EXEC["⑤ 受控执行 backends/"]
        E1["后端模式工厂<br/>ephemeral / wiki_restricted / local_sandbox / composite"]
        E2["受控文件系统后端（读写守卫 + 编码降级）"]
        E3["本地沙箱命令执行（超时熔断 · 输出截断 · 编码修正）"]
    end

    subgraph DATA["⑥ 数据面 vector/ · quality_evaluator"]
        D1["本地 embedding + 向量存储检索"]
        D2["输出质量评估"]
    end

    subgraph XCUT["⑦ 横切治理"]
        X1["遥测与可观测性<br/>trace 绑定 → 打点 → sinks（脱敏先于落盘）"]
        X2["事件总线（进程内发布/订阅）"]
        X3["统一异常捕获与声明式映射<br/>领域异常 → 规格表 → FailureContext"]
        X4["上下文窗口折叠"]
    end

    BIZ -->|"DeepWorkerSpec 装配契约 (partial)"| A1
    A1 --> A2
    A2 --> A3
    A2 --> A4
    A3 --> C1
    A3 --> X1
    A3 --> X4
    A4 --> M2
    M2 --> M1
    M1 -->|"LLM 网关调用契约 (partial)"| LLMGW
    M2 --> M3
    C1 --> C2
    C1 --> C3
    C3 -->|"MCP 工具调用契约 (partial)"| MCPSRV
    A4 --> E1
    E1 --> E2
    E1 --> E3
    C1 --> D1
    E2 --> D2
    A4 --> X1
    X1 -->|"事件总线事件契约 (partial)"| EVTCON
    X1 --> X2
    X2 -->|"事件总线事件契约 (partial)"| EVTCON
    A4 --> X3
    X3 -->|"统一失败上下文（数据化）"| BIZ
    M3 -->|"结构化输出 JSON 契约 (partial)"| LLMGW
    FACADE --- ASSEMBLY
    FACADE --- EXEC
    FACADE --- XCUT
```

## 3. 分层职责与关键组件

七个功能层不是等权的。①门面与 ③模型层是**稳定面**（对外契约与差异隔离），②装配层是**唯一收敛点**，⑤受控执行是**安全面**，⑦横切治理是**语义面**——它决定其他层的动作在失败、超限、被观测时意味着什么。

| 层 | 关键组件 | 职责 | 架构性质 |
|---|---|---|---|
| ① 门面 | `infra/__init__.py`（22 个 `__all__` 符号）、后端守卫、观测、模型异常、4 类约定式扩展点 | 把内部实现收敛为可被外部依赖的稳定面 | 稳定面；**无 HTTP/RPC/MQ** |
| ② 装配 | `DeepWorkerSpec`（frozen）、`DeepAgentRuntimeFactory.build_worker()`、`subagents.py`、`DeepAgentWorkerRunner.run()` | 配置 → 图编译 → 驱动执行；中间件洋葱链在装配期定型 | **全仓唯一收敛点**；`build_worker` 13 步主干、懒编译 |
| ③ 模型 | `llm/{adapters,protocols,registry,resilient_model,strategies}`、`sanitization_pipeline.py` | 隔离各家 SDK 差异；单次调用的重试/续推/主备切换；结构化输出的语法层容错 | 稳定面；**容灾已下沉到模型层而非中间件** |
| ④ 能力供给 | `tools/registry.py`（聚合 + 裁剪）、`skills/`、`mcp/` | 本地工具 / 技能 / MCP 三源统一为同一注册契约，再按 Agent 声明裁剪 | 裁剪即**安全边界**；MCP 为唯一真跨进程边界 |
| ⑤ 受控执行 | `backends/{factory,filesystem,sandbox,permissions,encoding_fallback}.py` | 按后端模式实例化 IO 后端，所有文件/命令动作经路径守卫 | 安全面；错误**回灌不抛穿** |
| ⑥ 数据面 | `vector/{local_embedder,qdrant_store}.py`、`quality_evaluator.py`、`tools/memory_tools.py` | 向量化与语义检索、记忆持久化、输出质量评估 | 支撑面；与检索/记忆共享存储 |
| ⑦ 横切治理 | `observability/`、`event_bus/`、`exceptions.py` + 规格表、`middlewares/context_window.py` | 遥测采集、事件解耦、异常单向归一、窗口折叠 | 语义面；脱敏先于落盘；`GraphInterrupt` 严格透传 |

## 4. 三条主干链

系统的行为可以压成三条链，理解它们等于理解本仓 80% 的架构：

**链 A · 装配 → 组链 → 驱动（主干必经）**。`DeepWorkerSpec` 是冻结的声明式输入，工厂按固定 13 步主干把它编译成图：建后端 → 取工具 → 合并扩展工具 → 剔除与原生保留名冲突的自定义工具（9 个保留名）→ 按 profile 决定工作区 → 装载技能目录 → 拼接 agent 契约（AGENTS.md 占位符渲染）→ 叠中间件洋葱链（`max_rounds` 硬编码 55）→ 准备子智能体 → `create_deep_agent` → 结构化日志。执行器随后懒编译并驱动一次完整请求。这里的架构取向是**装配期一次性定型**：spec 全程冻结，无热更新、无配置回滚，配置变更只能新建 Runner 重建图。代价是灵活性，收益是可预测性——配置漂移被压缩到装配边界。

**链 B · 模型韧性闭环**。声明式 provider/模型声明经适配器收敛为统一实例，外层由 `ResilientChatModel(primary, backup)` 做有限重试、伪终止续推与主备切换。有一个容易误判的架构事实：多个流程名早期按"灾备中间件"形态记录，但源码里并不存在同名中间件——容灾已下沉到模型层，`build_worker` 保留 `backup_model` 参数只为向后兼容。与之正交的是结构化输出的语法层容错（代码围栏剥离、尾逗号、括号配平），它只在解析边界做修补并给出**显式信号**，不改语义。装配期重试与运行期重试的职责边界，必须在深挖时逐条落实，否则会把两层重试误当一层。

**链 C · 受控执行与安全边界**。`BackendFactory.create()` 按后端模式选择后端的实际取证仍在收敛中，但已确认的差异是架构级的：`ephemeral` 零磁盘副作用且**不提供 `execute`**（与 shell 开关解耦）；`wiki_restricted` 对 `gold/`、`release/` 三阶段只读（4 条 deny 规则覆盖其 write/edit）；`local_sandbox` 含 4 项 Windows 加固（`stdin=DEVNULL`、超时熔断、输出截断、`chcp 65001` 编码修正）；`composite` 目前属设计规格。全部路径动作前经 `WorkspacePathGuard` 归一化并校验，越界拦截；失败以结构化错误回灌模型供自我纠偏。

## 5. 单仓架构组织

本库当前只有 `infra` 一个仓，故此处讲**自身架构组织**而非跨仓协作。组织方式有三条可辨识的规律：

第一，**分层靠目录、收敛靠工厂**。`backends/`、`deepagent/`、`llm/`、`tools/`、`skills/`、`mcp/`、`vector/` 是能力目录，但每一类外部可达能力都必须经过一个工厂或注册表出口（`BackendFactory.create`、`DeepAgentRuntimeFactory.build_worker`、`AggregatedToolRegistry.build_from_catalog`）。这让"谁能被实例化"始终是集中可审计的。

第二，**横切能力以中间件链表达，而非散落调用点**。洋葱链的顺序敏感语义是架构不变量：窗口折叠不能破坏工具调用配对关系，遥测打点必须幂等，参数净化必须透传不改语义。顺序即契约。

第三，**不可变性是全仓的数据模型基调**。`DeepWorkerSpec`、`PathAccessRule`、`DeepWorkerSpec` 相关的规格对象一律 `frozen` / 只读 property / 返回 dict 拷贝（`to_failure_metadata()` 显式防外部篡改）。没有 setter、没有可变默认值——运行期状态迁移只发生在**主备模型灾备切换**这一处。

## 6. 跨仓协作与依赖面

本库对外只有 5 个契约面，且**全部是单边 `partial`**：`producer` 为 `infra`，`consumer` 侧仓均未 ingest。这是本页最重要的诚实约束——**不编造未接合的对端，不把局部当全局**。

| 契约 | 边界种类 | 本端 | 对端（未 ingest） | 接合后才知道什么 |
|---|---|---|---|---|
| DeepWorkerSpec 装配契约 | rpc（进程内对象） | `deepagent/spec.py` | 业务 agent 仓（构造 Spec 的调用方） | 真实字段使用率、是否有 spec 外配置 |
| LLM 网关调用契约 | http | `llm/adapters.py` | LLM provider / 网关 | provider 侧错误码取值域，决定重试分类是否完备 |
| MCP 工具调用契约 | rpc（JSON-RPC，三传输降级） | `mcp/client_manager.py` | MCP Server | server 能力声明，决定工具描述转换的完备性 |
| 事件总线事件契约 | event | `event_bus/bus.py`、`schemas.py` | 事件消费方 / 观测平台 | 消费侧 schema 兼容策略 |
| 结构化输出 JSON 契约 | frame | `sanitization_pipeline.py` | 被约束的 LLM | 各模型家族的实际输出偏差样本 |

依赖方向必须强调：`infra` **不依赖**任何上层业务代码（SPEC §6.1 反向依赖禁令，实证导入数为 0）。因此上表所有箭头都是**单向出边**，不存在回边；上层如何消费这些能力，只能等对端 ingest 后补证。另有一条未升为契约的弱边：`backends/factory.py` 的"受控执行"能力被业务仓直接依赖，但当前只有单侧实现证据。

三方依赖面（`deepagents` / `langchain*` / `qdrant_client` / `sentence_transformers` / `langchain_mcp_adapters`）的完整清单已在早期收集但尚未成页（`repos/infra/api-depend.md` 缺），故本页只作方向性陈述，不列版本矩阵。

## 7. 架构决策与硬约束

从代码结构与 SPEC 反推，本架构由一小组强约束撑起，它们是变更时的检查项而非描述性文字：

1. **零反向依赖**：`infra` 不得 import 上层 `components/` `graphs/` `app/`。
2. **spec 只增可选字段**：`DeepWorkerSpec` 冻结，扩展只能加带默认值的可选字段，不得改既有语义。
3. **ACL 不外泄**：路径守卫规则与内部路径不出现在对外的失败上下文中。
4. **`GraphInterrupt` 严格透传**：中断语义不得被中间件或异常映射吞掉，否则上层编排的暂停/恢复失效。
5. **IO 异常不炸穿**：文件与命令错误一律回灌结构化错误给模型。
6. **`gold/`+`release/` 只读**：三阶段产物目录在受控模式下禁止 write/edit。
7. **工具名不撞原生保留名**：9 个原生工具名被占用，自定义工具同名即被过滤。
8. **脱敏先于落盘**：遥测与事件的序列化顺序不可调换。
9. **中间件职责单一且顺序敏感**：单链长度受控，顺序即语义契约。

## 8. 已知盲区与低置信区

以下不是修辞上的保留，而是**会让架构判断失真的实体缺口**，做影响面分析前必须先读 [[global/architecture/coverage]]：

| 盲区 | 对架构叙事的影响 |
|---|---|
| 24 条候选流程仅 3 条深挖（工具自发现裁剪、遥测采集、事件总线） | 主干链 A 的全链路与链 B/C 均为 use-case 级粗粒度叙述，具体分支与异常路径未闭合 |
| `global/` 层业务域 5 页、契约 5 页、用例 3 页未落盘 | 本页 §6 只能用表 + 路径文本表达跨边界关系，无法逐契约展开 |
| 补充视图 5 页缺（依赖 / 数据模型 / 约束 / 资源 / 人机接口） | 三方依赖面、量化资源边界（超时/字符上限/递归深度）无结构化载体 |
| submodules 尚有 5 主题未拆（技能目录、MCP 接入、统一异常、可观测性与质量、向量检索） | ⑦横切与④供给的组件边界偏薄 |
| 后端模式判据未逐行取证；`composite` 是否已进工厂取值域未确认 | 链 C 的模式矩阵存在设计规格与实现状态的混淆风险 |
| 双落点并存（`deepagent/middlewares/*` 与 `middlewares/deepagent_*`；`adapters.py` 顶层与 `llm/` 下） | 活跃实现归属未判定，"改哪一份"这类问题暂不可靠回答 |
| `okl.mjs` 全域缺失 | `scaffold` / `pipeline done` / `pipeline status` 不可执行，本页与 [[index]] 按模板骨架手工落盘，stage 状态以文件存在性为代理 |

低置信区集中在三处：事件总线 schema 全集与脱敏实际执行点、MCP 三传输降级的真实优先级、模型瞬态 400 两段式（原地重发 1 次 → 切备用）的阈值常量。三处均已在对应页标注，未写成 `active` 事实。

## 9. 路由

- 库入口与全貌：[[index]]
- 仓级分层与请求路由链：[[repos/infra/architecture]]
- 仓级地形与模块定义：[[repos/infra/overview]]
- 流程全量清单与状态位：[[repos/infra/candidate-flow]]
- 覆盖度 / 待接合边 / 盲区：[[global/architecture/coverage]]
- 配置面与平台约定：[[repos/infra/specifications]]、[[repos/infra/api-surface]]、[[repos/infra/glossary]]
