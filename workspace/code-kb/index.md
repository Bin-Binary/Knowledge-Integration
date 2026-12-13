---
title: 智能体运行时基础设施（infra）代码知识库
type: index
repo: global
created: 2026-06-10
updated: 2026-06-10
sources: []
confidence: medium
status: active
---

# 智能体运行时基础设施（infra）代码知识库

## 知识库概览

本库当前只覆盖一个仓：`infra`——一个把"大模型驱动的子智能体"从声明式配置装配成可执行运行时、并在受控边界内驱动它完成任务的 **Python 库门面**。它不是服务、不是 CLI、不暴露 HTTP/RPC/MQ 端点，全部能力以 22 个门面符号 + 若干约定式扩展点对外释放，因此本库的业务叙述以"库如何被上层业务 agent 装配与调用"为主线，而非以网络入口为主线。

它解决的问题可以概括为一条链：**配置 → 装配 → 驱动 → 受控执行 → 观测收口**。声明式的 `DeepWorkerSpec`（冻结模型）被工厂编译成 deep agent 图，中间件洋葱链在装配期定型并决定运行期的横切语义（上下文折叠、遥测打点、工具参数净化），模型层用 `ResilientChatModel` 吸收 provider 抖动与灾备切换，所有文件/命令动作一律经 backend 三模式与工作区路径守卫落盘，最后异常经声明式规格表单向归一为对外失败上下文。

挖掘深度不齐：**地形、逻辑架构、12 个子模块、11 个业务场景**已成页，**流程深挖仅完成 24 条候选流程中的 3 条**，`global/` 层的业务域 / 契约 / 端到端用例三大页族**尚未落盘**（当前 `global/architecture/` 下只有覆盖记录）。本页与 [[global/architecture/system-architecture]] 按此真实状态撰写，不以规划代替事实。

## 业务与领域地图

从代码的实际耦合关系看，本仓的业务能力收敛为五个域。它们不是并列的五个模块，而是"一条主干 + 四条围绕主干的治理带"：

- **智能体运行时（主干）**：装配与执行。`DeepAgentRuntimeFactory.build_worker()` 把 spec 编译成图，`DeepAgentWorkerRunner.run()` 懒编译驱动一次完整请求；`GraphInterrupt` 必须原样透传，不得被异常映射吞掉。这是全仓唯一收敛点，其余四个域都挂在它上面取语义。
- **模型韧性**：把 provider 差异与抖动隔离在模型层。声明式 provider/模型声明经适配器收敛为统一 chat / embedding 实例，外层由`ResilientChatModel` 做有限重试与主备切换。关键架构事实：**容灾已下沉至模型层，不再以独立中间件形式存在**（`factory.py` 有"统一容灾已下沉至 ResilientChatModel，保留参数向后兼容"的显式注释），这一条推翻了不少早期按中间件形态做的推断。
- **受控执行安全**：`BackendFactory.create()` 按后端模式（`ephemeral` / `wiki_restricted` / `local_sandbox` / `composite`）实例化文件系统或沙箱后端，再由工作区路径守卫做越界拦截。这里的架构取向是**错误回灌而非抛穿**——读写与命令失败会以结构化错误回给模型，让智能体自我纠偏，而不是把异常炸到调用方。
- **能力供给**：三源合一。本地工具由聚合注册表自发现并按 agent 声明裁剪，技能从目录装载 SKILL.md 并桥接为可消费形态，MCP 客户端把外部 server 的工具描述转换成与本地工具一致的注册契约。裁剪在本仓语义上是**安全边界**而非便利：未声明即不可见。
- **观测与质量**：遥测（`contextvars` 绑 trace → 中间件打点 → metrics/sinks，脱敏先于落盘）、进程内事件总线、输出质量评估，配合统一异常映射做收口。异常是全仓**单向归一**的：领域异常 → 声明式规格表 → `FailureContext`，中间层禁止私吞。

五个域之间的真实咬合关系是：能力供给产出工具清单 → 主干在装配期裁剪注入 → 受控执行在运行期承接所有 IO → 模型韧性兜住 LLM 侧失败 → 观测与质量把整条链的行为记录下来并统一对外表达失败。业务域的正式页面规划为 `global/domains/智能体运行时.md`、`模型韧性.md`、`受控执行安全.md`、`能力供给.md`、`观测与质量.md`，**当前均未落盘**，故此处以路径文本指代而不建链接，避免制造断链。

## 系统与仓库

| 仓 | 职责一句话 | 当前挖掘深度 |
|---|---|---|
| [[repos/infra/overview]] `infra` | 智能体运行时基础设施库：装配 deep agent、供给能力、约束 IO、统一观测与异常 | **流程已深挖**（最高档；但流程深挖 3/24，补充视图 5 页与 global 三大页族缺页，详见 [[global/architecture/coverage]]） |

本仓的架构组织已在两张页面里讲透，不再在此复述：逻辑分层与请求路由链见 [[repos/infra/architecture]]，跨全部仓的系统级叙事见 [[global/architecture/system-architecture]]。

## 核心流程

仓内共识别出 **24 条候选流程**，按 `P0 主干必经 → P1 模型层 → P2 能力供给 → P3 受控执行 → P4 横切治理 → P5 数据与工具面` 六批次排序，全部条目、入口符号与状态位见 [[repos/infra/candidate-flow]]（该页是流程深挖的唯一追踪表）。

已产出六件套（主干 / 调用树 / 分支主题 / 跨边界数据流 / 数据结构 / 自查报告）的**仅 3 条**，都是围绕"组件如何被组织起来"的骨架型流程：

- [[repos/infra/flows/工具自发现注册与按Agent裁剪流程/主干流程]] —— 聚合内置工厂与外部工具源为全局总表，再按 spec 工具声明求交裁剪成子集注入执行器；裁剪越宽即越权风险。
- [[repos/infra/flows/运行时遥测与可观测性采集流程/主干流程]] —— 装配期注入 + 调用期打点 + 外发三阶段，同一调用期内多次打点须幂等。
- [[repos/infra/flows/事件总线发布订阅流程/主干流程]] —— 订阅注册 → 发布 → 回调执行；回调异常隔离是本条最高优先级待核缺口。

其余 **21 条仍为 `未深挖`**，其中三条主干链的语义已由 use-case 页承担了粗粒度叙述（装配并执行受控子智能体、模型实例化与灾备切换、受控文件与 Shell 命令执行），深挖时不必从零起读。按业务价值择要：主干链"装配 → 组链 → 驱动"（行 1–3）、模型韧性闭环"实例化 → 灾备 → 包装 → JSON 修复 → 清洗"（行 4–8）、受控执行"后端模式选择 → 受控读写 / 沙箱命令"（行 13–15）构成理解本仓的最小闭环。

## 跨边界契约

本仓作为库，跨边界面不是网络接口而是**契约形状**。已识别并登记 **5 条契约，全部为 `producer: infra` 的单边 `partial`**——对端仓（业务 agent 仓、LLM provider/网关、MCP Server、事件消费方、被约束的 LLM）均未 ingest，因此不能升为 `active`：

| # | 契约 | 边界种类 | 本端锚点 |
|---|---|---|---|
| 1 | DeepWorkerSpec 装配契约 | rpc（进程内 Python 对象） | `deepagent/spec.py` · [[repos/infra/usecases/装配并执行受控子智能体]] |
| 2 | LLM 网关调用契约 | http | `llm/adapters.py` · [[repos/infra/usecases/模型实例化与灾备切换]] |
| 3 | MCP 工具调用契约 | rpc（JSON-RPC，stdio/sse/streamable_http 降级） | `mcp/client_manager.py` · [[repos/infra/usecases/工具技能与MCP能力供给]] |
| 4 | 事件总线事件契约 | event | `event_bus/bus.py`、`event_bus/schemas.py` · [[repos/infra/usecases/遥测采集与事件总线发布]] |
| 5 | 结构化输出 JSON 契约 | frame | `sanitization_pipeline.py` · [[repos/infra/usecases/结构化输出容错与输入清洗]] |

契约正式页面规划为 `global/contracts/` 下 5 页，**当前均未落盘**；5 条待接合边已在 [[global/architecture/coverage]] §3 逐行登记（含本端锚点、对端、状态、接合后动作），这是本库跨边界关系的权威记录。另有一条不在契约视图内的弱边：`backends/factory.py` 三模式工厂向下游暴露的"受控执行"能力被业务仓直接依赖，但只有单侧实现证据，待对端 ingest 后判定是否升为正式契约。

## 端到端用例

**暂无已落盘的跨仓端到端用例。** 规划中的 3 页（智能体端到端执行、模型故障韧性端到端、受控工具与 Shell 执行端到端）位于 `global/use-cases/`，均依赖尚未 ingest 的对端仓，落盘前不具备端到端可证性，故本节按事实留白而不做占位链接。

当前可用的替代视角是仓内的 11 个场景页（主干 3 + 支撑 8），每条含触发条件、参与方、阶段链与源码锚点，入口见 [[repos/infra/usecases/装配并执行受控子智能体]]、[[repos/infra/usecases/编排中间件洋葱链]]、[[repos/infra/usecases/受控文件与Shell命令执行]]。

## 架构与覆盖

- 系统架构叙事（分层、组件职责、装配/运行/收口三条主干链、单仓组织与跨仓依赖面）详见 [[global/architecture/system-architecture]]
- 覆盖度、逐视图挖掘深度、5 条待接合边与盲区清单详见 [[global/architecture/coverage]]
- 仓级技术视图导航：[[repos/infra/specifications]]（配置面与平台约定）、[[repos/infra/api-surface]]（22 个门面符号 + 扩展点）、[[repos/infra/glossary]]（术语消歧，含 SPEC 设计名与实际落点对照表）

**当前局限（据实声明）**：① 24 条流程仅 3 条深挖，剩余 21 条状态为 `未深挖`；② 补充视图 5 页（`api-depend` / `data-models` / `constraints` / `resource-analysis` / `human-interfaces`）未落盘；③ `global/` 层业务域 5 页、契约 5 页、用例 3 页未落盘，本页对这些目标一律用路径文本而非 wikilink；④ submodules 尚有 5 个主题（技能目录、MCP 接入、统一异常、可观测性与质量、向量检索）未拆为独立子模块；⑤ `okl.mjs` 全域缺失，`scaffold` / `pipeline done` / `pipeline status` 不可执行，stage 状态以文件存在性为代理判据。
