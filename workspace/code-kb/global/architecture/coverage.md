---
title: 工程覆盖记录
type: coverage
created: 2026-02-01
updated: 2026-02-01
repo: global
sources: []
confidence: high
status: active
---

# 工程覆盖记录

> 当前知识库挖到哪、哪里还没接上、哪里是盲区。做跨子系统 / 跨仓影响面判断前先读本页。
> 本页**只追加、不回改历史行**：接上某端时才把对应行翻「已接合」。

## 1. 本轮 ingest 范围

| 项 | 值 |
|---|---|
| kb-root | `/code-kb`（`okl.mjs resolve` 不可用，按 code-kb 体系根手工判定：目录存在且含 `repos/`） |
| 本轮仓 | `infra`（物理路径 `/sources/infra`）→ 页面落 `/code-kb/repos/infra/` |
| 仓形态 | 纯 Python 库（非服务 / 非 CLI；根目录无 CMakeLists / Makefile / package.json / go.mod） |
| 主要语言 | Python |
| 已 ingest 仓总数 | 1（`infra`） |
| 未 ingest 仓 | 业务 agent 侧仓、LLM provider、MCP Server（见 §3） |
| 工具缺口 | `okl.mjs` 全域物理缺失（`/skills/okl-authoring/` 仅有 `SKILL.md / pipelines/ / references/ / registry.yaml / templates/`，无 `scripts/`）→ `scaffold` / `pipeline done` / `pipeline status` 均不可执行；本阶段按 `registry.yaml` 落点 + `templates/*.template.md` 骨架**手工等价落盘**，stage 状态由 `exists` 文件闸门满足，无工具级校验 |

## 2. 各仓各视图覆盖深度

深度取值：`只地形扫描` < `子模块已解析` < `流程已深挖`

### 2.1 汇总

| 仓 | 综合覆盖深度 | 一句话结论 |
|---|---|---|
| `infra` | **流程已深挖** | 门面 / 能力域 / 横切三层与 12 模块边界清晰，3 条主干链（装配→执行、模型韧性、受控工具与 Shell）已逐步链回源码；补充视图（依赖 / 数据模型 / 约束 / 资源 / 人机接口）尚缺页 |

### 2.2 `infra` 逐视图

| 视图 / 页面族 | 覆盖深度 | 已落盘页面 | 说明 |
|---|---|---|---|
| 地形 / 总览 | 流程已深挖 | [[repos/infra/overview]] | 仓形态、分层、12 模块定义、9 条 flow 入口 |
| 逻辑架构 | 流程已深挖 | [[repos/infra/architecture]] | mermaid 分层图 + 请求路由链 |
| 子模块 | 子模块已解析 | `submodules/` 下 12 个主题目录：运行时配置规范、运行时工厂与执行器、子智能体装配与中间件链、模型适配器、韧性聊天模型包装、模型灾备切换中间件、JSON容错修复中间件、输入清洗与JSON修复管道、受控文件系统后端、本地沙箱与权限守卫、工具自发现注册、横切治理中间件 | 12/12 已建目录；`技能目录`、`MCP 接入`、`统一异常`、`可观测性与质量`、`向量检索` 等 terrain 模块未全量拆为独立 submodule |
| 业务流程（场景） | 流程已深挖 | 11 页：[[repos/infra/usecases/装配并执行受控子智能体]]、[[repos/infra/usecases/模型实例化与灾备切换]]、[[repos/infra/usecases/受控文件与Shell命令执行]]、[[repos/infra/usecases/工具技能与MCP能力供给]]、[[repos/infra/usecases/遥测采集与事件总线发布]]、[[repos/infra/usecases/向量检索记忆与质量评估]]、[[repos/infra/usecases/编排中间件洋葱链]]、[[repos/infra/usecases/结构化输出容错与输入清洗]]、[[repos/infra/usecases/统一异常捕获与映射]]、[[repos/infra/usecases/上下文窗口折叠]]、[[repos/infra/usecases/Git操作与思考规划工具]] | 主干 3 条 + 支撑 8 条；每条含触发条件、参与方、阶段链与源码锚点 |
| 候选流程清单 | 子模块已解析 | [[repos/infra/candidate-flow]] | 24 条 candidate-flow 已编号并附入口符号，作为 use-case 选型依据 |
| 工程规范 | 子模块已解析 | [[repos/infra/specifications]] | 配置面、错误约定、编码/平台约定、日志与脱敏约定 |
| API 面 | 子模块已解析 | [[repos/infra/api-surface]] | 门面导出符号 + 扩展点（`@register_provider`、backend 工厂模式） |
| 术语表 | 子模块已解析 | [[repos/infra/glossary]] | Worker / Runner / Middleware Onion / Provider / Guard 等 |
| 契约 | 定向已列（partial） | `global/contracts/` 规划 5 页（DeepWorkerSpec 装配、LLM 网关调用、MCP 工具调用、事件总线事件、结构化输出 JSON） | 均 `producer: infra` / `consumer` 待 ingest → `status: partial`，逐行登记于 §3 |
| 业务域 | 定向已列 | `global/domains/` 规划 5 域（智能体运行时、模型韧性、受控执行安全、能力供给、观测与质量） | 域边界已在工作记忆固化，页面待落盘（见 §4） |
| 跨仓端到端用例 | 定向已列 | `global/use-cases/` 规划 3 页（智能体端到端执行、模型故障韧性端到端、受控工具与 Shell 执行端到端） | 页面待落盘（见 §4） |
| 补充视图：API 依赖 / 数据模型 / 约束 / 资源分析 / 人机接口 | **未覆盖** | — | `api-depend.md`、`data-models.md`、`constraints.md`、`resource-analysis.md`、`human-interfaces.md` 均未落盘 |

## 3. 待接合边

单边 `partial` 契约是 link-contract 中唯一允许的双向缺口，其余缺口一律视为待修。

| # | 待接合边 | 边界种类 | 本端（已接合，infra） | 对端（未 ingest） | 状态 | 接合后动作 |
|---|---|---|---|---|---|---|
| 1 | DeepWorkerSpec 装配契约 | rpc（进程内 Python 对象） | [[repos/infra/usecases/装配并执行受控子智能体]] · `deepagent/spec.py` | 业务 agent 仓（构造 Spec 的调用方） | 未接合 | 对端 ingest 后把本行翻「已接合」，契约页 `status: partial → active` |
| 2 | LLM 网关调用契约 | http | [[repos/infra/usecases/模型实例化与灾备切换]] · `adapters.py` | LLM provider / 网关 | 未接合 | 同上；补齐 provider 侧错误码取值域 |
| 3 | MCP 工具调用契约 | rpc（JSON-RPC，stdio / sse / streamable_http 降级） | [[repos/infra/usecases/工具技能与MCP能力供给]] · `mcp/client_manager.py` | MCP Server | 未接合 | 同上；补齐 server 侧能力声明 |
| 4 | 事件总线事件契约 | event | [[repos/infra/usecases/遥测采集与事件总线发布]] · `event_bus/bus.py`、`event_bus/schemas.py` | 事件消费方（观测平台 / 上层编排） | 未接合 | 同上；补齐消费侧 schema 兼容策略 |
| 5 | 结构化输出 JSON 契约 | frame | [[repos/infra/usecases/结构化输出容错与输入清洗]] · `sanitization_pipeline.py`、`middlewares/local_json_healer.py` | LLM（结构化输出被约束方） | 未接合 | 同上；补齐各模型家族的实际偏差样本 |

> 另有 1 条弱边不在契约视图内：`backend` 三模式工厂（`backends/factory.py`）向下游暴露的"受控执行"能力被业务仓直接依赖，但当前只有单侧实现证据，待业务仓 ingest 后判定是否升为正式契约。

## 4. 已知盲区

| # | 盲区 | 影响 | 建议补充动作 |
|---|---|---|---|
| 1 | 补充视图 5 页未落盘（`api-depend` / `data-models` / `constraints` / `resource-analysis` / `human-interfaces`） | 依赖面与数据模型维度只能靠正文散文推断，无法做结构化影响遍历 | 下一轮 ingest 直接按模板补 5 页 |
| 2 | `global/` 层业务域 5 页、契约 5 页、端到端用例 3 页**尚未落盘**（蓝图已固化在会话工作记忆中） | 跨仓视角缺正式页面；本页因此对未落盘目标使用**路径文本而非 wikilink**，避免断链 | 按蓝图并发 `write_file` 落 13 页后再把本页 §2.2 对应行改为链接 |
| 3 | submodules 组 C 有 5 个主题 × 4 件（overview / api-surface / data-model / flow）未建 | 已有前向链接指向这些目标 → 现存断链 | 建页后链路自动闭合，无需回改上游页 |
| 4 | terrain 目录清单与实际物理目录存在偏差：实际 `/sources/infra/` 下还有 `event_bus/`、`observability/`、`llm/`、`quality_evaluator.py`，未全部进入 12 模块定义 | 相关页覆盖偏薄 | 下轮把 `event_bus`、`observability`、`llm` 升为独立 submodule |
| 5 | 未做构建 / 部署 / CI 覆盖 | 本仓为非服务纯库，无构建脚本、无流水线配置 | 判定为**不适用**，非缺陷 |
| 6 | `okl.mjs` 缺失导致 `pipeline status` 无法写入 | **全局目标「全 stage done」在工具级不可验证**，只能以文件存在性为准 | 恢复脚本包后统一补 `pipeline done` 标记 |

## 5. 低置信区

| 区域 | 置信度 | 原因 |
|---|---|---|
| 事件总线（`event_bus/`）schema 全集与脱敏硬约束的实际执行点 | medium | terrain 阶段未纳入模块清单，仅按 usecase 页推断 |
| MCP 三传输（stdio / sse / streamable_http）降级分支的真实优先级 | medium | 只验证到"自动降级"结论，未逐分支核对 |
| 模型瞬态 400 两段式（原地重发 1 次 → 切备用）的判定阈值 | medium | 依赖 `middlewares/model_failover.py` 常量，未取全量取值域 |
| 大范围页面的 `sources` 证据粒度 | medium | 部分页未逐函数附 `path:func()` 锚点 |
| 质量评估 L1 / L2 两阶段阈值 | low-medium | 阈值与样本集未在源码中显式固化 |

## 6. 追加记录（只追加，不回改历史记录）

- **2026-02-01｜首轮 ingest `infra`**：扫描 `/sources/infra`（门面 + `backends/`、`deepagent/`、`middlewares/`、`tools/`、`skills/`、`mcp/`、`vector/` + 横切模块），产出 `repos/infra/` 下 overview / architecture / api-surface / glossary / specifications / candidate-flow 6 页 + 12 个 submodule 目录 + 11 个 use-case 页；本页登记上述覆盖深度、5 条待接合边、6 项盲区与 5 处低置信区。工具侧 `okl.mjs` 缺失，本页按 `templates/coverage.template.md` 骨架手工等价落盘。
