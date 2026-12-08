---
title: infra 系统架构叙事
type: system-architecture
created: 2026-12-08
updated: 2026-12-08
repo: global
sources: []
confidence: medium
status: active
---

# infra 系统架构叙事

> 一句话：`infra` 是一个 **"装配面极窄、能力线极宽"** 的基础设施包——上层只经 25 个导出符号接入，内部由 8 条能力线各自通过 Protocol 解耦，再由 `DeepAgentRuntimeFactory.build_worker()` 在一次编译期调用中缝成一张可执行图。
> 本页是跨页综合叙事，细节一律回链仓内页，不复述。

## 1. 它在整个系统里的位置

```mermaid
flowchart TD
    App["上层 LangGraph 应用 / 业务 Agent"] -->|import 25 symbols| Facade["infra 公共装配面"]
    Facade --> Runtime["deepagent 运行时"]
    Facade --> LLM["llm 模型适配与容灾"]
    Runtime --> Guard["backends 受控执行"]
    Runtime --> Ext["tools / mcp / skills 扩展"]
    LLM --> Qual["异常映射与净化质量"]
    Runtime --> Obs["observability / vector 横切"]
    LLM --> Obs
    LLM -->|httpx| Gateway["模型网关"]
    Guard -->|subprocess| Host["宿主文件系统 / Shell"]
    Ext -->|MCP 协议| MCP["MCP servers"]
```

装配面收窄的代价与收益都清楚：**收益**是上层升级路径稳定；**代价**是深层模块（`llm.strategies`、`deepagent.middlewares`）被事实性地当作扩展点使用却没有稳定承诺——这是本库最值得记住的一条架构张力。

## 2. 三条正交主线

| 主线 | 关心的问题 | 关键页 |
|---|---|---|
| **编译期装配** | 拿到什么工具、什么后端、什么中间件顺序 | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| **运行期容灾** | 模型挂了、网关 400、格式坏、流断了怎么办 | [[repos/infra/flows/llm调用容灾链/主干流程]] |
| **安全边界** | 文件/命令能碰哪里、越界怎么拒 | [[repos/infra/flows/受控文件与命令执行/主干流程]] |

三条主线共享同一套失败语义：任何失败先被标准化为 `FailureContext`（点分错误码 + 阶段 + 原始输出），再决定是重试、切换、还是上抛。**没有这一层，"容灾"就会散落成各处的 try/except**——见 [[repos/infra/submodules/异常映射与净化质量/overview]]。

## 3. 关键设计取舍

1. **容灾只在一处发生**：`build_worker()` 丢弃 `backup_model`，把双模型容灾完全下沉到 `ResilientChatModel`；避免"图级重试 + 模型级重试"叠加造成的风暴。代价是图级无法感知切换事件（见待接合边）。
2. **守卫在装配期注入**：`BackendFactory.create()` 返回的就是已加固的 `Guarded*Backend`，业务代码拿不到裸后端；安全不可被调用方遗忘。
3. **声明式不可变配置**：`DeepWorkerSpec`（`frozen=True`）与 `ExceptionMappingSpec`（冻结 dataclass 表）使"配置即文档"，可 diff、可测；代价是运行期改配必须重建对象。
4. **协议自省优先于规则匹配**：异常若自带 `ClassifiableErrorProtocol`，映射器跳过全部规则——把"最懂这个异常的人"放在第一位，规则只做兜底。
5. **流式不可回滚**：`has_yielded` 闸门决定了"首 Token 之后不再容灾"，宁可抛错也不拼流；这是流式场景下唯一诚实的语义。

## 4. 运行期与编译期的边界

- **编译期**：后端实例化、工具聚合与保留名过滤、技能目录授权、中间件洋葱定序、子代理预备、`create_deep_agent()`。
- **运行期**：图执行；LLM 三层容灾；受控后端每次操作前的路径/命令判定；遥测上下文绑定与 sink 落地。
- **兼容期**：`middlewares/deepagent_*.py` 与 `deepagent_runtime.py` 是转发 shim，**新代码不应依赖**；它们的存在意味着外部仍有旧导入路径在用——这是排查"改了这个文件为什么另一处也变"的第一嫌疑点。

## 5. 已知系统性风险

| 风险 | 说明 | 证据 |
|---|---|---|
| 容灾不可观测 | 切换/重试仅文本日志，无指标与事件 | [[repos/infra/flows/llm调用容灾链/跨边界数据流]] |
| 依赖不可重建 | 无构建清单，依赖版本不可知 | [[repos/infra/specifications]] |
| 跨仓边悬空 | 上层消费方与 `schemas/recovery` 不在工作区 | [[global/architecture/coverage]] |
| 深层模块事实公开 | `strategies/`、`middlewares/` 被外部依赖但无稳定性承诺 | [[repos/infra/architecture]] |

## 关联

- 全库导览：[[index]]；覆盖与盲区：[[global/architecture/coverage]]
- 仓总览：[[repos/infra/overview]]；仓架构：[[repos/infra/architecture]]
