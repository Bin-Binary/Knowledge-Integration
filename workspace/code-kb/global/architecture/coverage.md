---
title: 工程覆盖记录
type: coverage
created: 2026-12-17
updated: 2026-12-17
repo: global
sources: []
confidence: high
status: active
---

# 工程覆盖记录
> 当前知识库挖到哪、哪里还没接上、哪里是盲区。做跨子系统/多模块需求分析前先读这页,知道哪能下结论、哪是盲区。本页只追加,不综合改写。

## 仓库覆盖度
| 仓 | ingest 深度 | 流程(已识别/已深挖) | 最近更新 | 备注 |
|---|---|---|---|---|
| Langgraph | 模块已解析（流程待深挖） | 已识别 30（[[repos/Langgraph/candidate-flow]] 全量清单）/ 已深挖 0 | 2026-12-17 | 页数 glob 实测：仓级顶叶 11 篇（`overview`、`architecture`、`candidate-flow`、`glossary`、`constraints`、`api-surface`、`api-depend`、`data-models`、`specifications`、`resource-analysis`、`human-interfaces`）+ submodules 48 篇（8 topic × 6 件）+ 仓内 usecases 3 篇 + global 侧 contracts 7 篇 / domains 8 篇；`flows/**` 与 `global/use-cases/**` 尚未落盘 |
| Langgraph | 子模块已解析 | 已识别 12 + 观察位 3（[[repos/Langgraph/candidate-flow]]）/ 已深挖 0 | 2026-12-17 | **stage 8（Step #19）追加行，不回改上一行**。深度取 `子模块已解析`：submodules 8 topic × 6 件 = 48 篇已齐备，`flows/**` 尚未开工（deep-dive 未开始）故流程仍未深挖。**勘误**：上一行「已识别 30」为初版误记 —— 实测 [[repos/Langgraph/candidate-flow]] 主清单 **12 条**（分析顺序 1~12，状态列 12/12 `待深挖`）+ **3 条观察位**（A1 故障分诊 / A2 记忆工具分发 / A3 反思预算挖掘，不占清单行，deep-dive 自决是否升格为第 13~15 条）。**页数 glob 实测（2026-12-17）**：`/code-kb/**/*.md` = **79 篇**（仓级顶叶 11 + submodules 48 + 仓内 usecases 3 + `global/contracts` 7 + `global/domains` 8 + `global/architecture` 1〔本页〕+ `log.md` 1）；**尚未落盘**：`index.md`、`global/architecture/system-architecture.md`、`repos/Langgraph/flows/**`（0 篇）、`global/use-cases/**`（0 篇）。**页面清单口径**：仓级顶叶 11 篇全部 `status: active`；契约侧实测 2 篇 `active` + 5 篇 `partial` |
| Langgraph | 流程已深挖 | 已识别 12 + 观察位 3（[[repos/Langgraph/candidate-flow]]）/ 已深挖 12 | 2026-12-17 | **stage 10 终检（Step #28）追加终版行，不回改旧行**。深度取 `流程已深挖`：[[repos/Langgraph/candidate-flow]] 主清单 12 条状态列全部翻转为 `已深挖`、缺口清单为空（`grep "\| 待深挖 \|"` 命中 0），观察位 A1~A3 仍不升格（并入 submodule 与契约页承载）。**六件套实测**：`repos/Langgraph/flows/*` = 12 目录 × 6 件 = **72 篇**（`type: flow` 72/72，逐目录 `grep` 六件命中齐全）；`repos/Langgraph/submodules/*` = 8 topic × 6 件 = **48 篇**；`repos/Langgraph/usecases` 已由 3 篇扩到 **10 篇**。**全库页数 glob 实测（2026-12-17）**：`/code-kb/**/*.md` = **167 篇** = 仓级顶叶 11 + submodules 48 + flows 72 + 仓内 usecases 10 + `global/contracts` 7 + `global/domains` 8 + `global/use-cases` 7 + `global/architecture` 2（本页 + `system-architecture`）+ `index.md` 1 + `log.md` 1。**四件套齐备**：`index.md`、`log.md`、`global/architecture/system-architecture.md`、本页。**双链终检（node 全量解析，严格字面量口径）**：wikilink **2954 条**、**断链 0**、孤立页 2（`index`、`log`，均属有意入口页，非缺陷）；167/167 篇 frontmatter 首行均为 `---`。 |

## 待接合的跨仓边（只找到一端）
| 边类型 | 已知一端 | 缺失另一端 | 证据 | 关联页 | 状态 |
|---|---|---|---|---|---|
| HTTP/JSON 同步问答（`POST /v1/agent/chat`） | [[repos/Langgraph/submodules/装配与接入网关/overview]]（`api/server.py`、`ChatTurnRequest`→`ChatTurnResponse`） | 外部调用方（对端仓未 ingest） | 契约取自 Step #4 源码取证：`api/server.py` 3 条路由 + `schemas/api.py` | [[global/contracts/HTTP回合问答接口契约]] | 待接合 |
| HTTP+SSE 流式事件（`POST /v1/agent/chat/stream`，事件族 `status/step/token/approval_required/done/error`） | [[repos/Langgraph/submodules/装配与接入网关/overview]]（`schemas/base.py:StreamEvent.to_sse_frame()`） | 流式客户端（对端仓未 ingest） | SSE 帧格式与事件枚举取证见 `schemas/base.py` | [[global/contracts/SSE流式事件契约]] | 待接合 |
| 人工审批挂起/恢复（`interrupt()` + SSE `approval_required` + 恢复入参） | [[repos/Langgraph/submodules/图中间件管线/overview]]（`graphs/middlewares/route_approval.py`） | 人工审批端（前端/审批系统，对端仓未 ingest） | 审批门禁状态机与 `human_approval_payload` 隐式字段协议已取证 | [[global/contracts/人工审批挂起恢复契约]] | 待接合 |
| LLM 推理调用（provider ∈ openai/anthropic/deepseek/vllm/azure） | [[repos/Langgraph/submodules/基础设施适配层/overview]]（`app/llm_factory.py`、`config/system_config.py:LLMProfileConfig`） | LLM 供应商侧（外部服务，未 ingest；且字段名/应答 schema 未逐一取证） | `timeout_seconds=15.0`、`max_retries 0..5`、`bypass_proxy` 等已取证 | [[global/contracts/LLM模型调用契约]] | 待接合 |
| MCP 工具调用（`infra/mcp/{client_manager,tool_provider}.py`） | [[repos/Langgraph/submodules/基础设施适配层/overview]] | 外部 MCP 服务端（未 ingest；`McpServerConfig` 字段与 `StepExecutionRecord` 语义为 low confidence） | MCP 客户端管理器与工具提供者已取证 | [[global/contracts/MCP工具调用契约]] | 待接合 |
| HTTP 探活（`GET /health`，`tags=["System"]`） | [[repos/Langgraph/submodules/装配与接入网关/overview]]（`api/server.py:router`） | 探活调用方（网关/K8s 探针，对端仓未 ingest）；**且本仓侧无契约页**（响应体字段未逐一取证，`confidence: low`） | [[repos/Langgraph/api-surface]]「对外接口」第 1 行：出参记为「健康状态响应体（字段未逐一取证，低置信度）」，关联契约列留空 | [[repos/Langgraph/api-surface]] | 待接合 |
| 运维观测（`POST /v1/ops/observability/inspect`、`GET /v1/ops/observability/report`） | [[repos/Langgraph/submodules/装配与接入网关/overview]]（`api/ops_router.py:ops_router`，`prefix="/v1/ops/observability"`、`tags=["Observability"]`） | 运维看板/巡检端（对端仓未 ingest）；**且本仓侧无契约页**（handler 函数名与返回字段未取证，`confidence: low`） | [[repos/Langgraph/api-surface]]「对外接口」第 4~5 行；观测侧实现见 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] | [[repos/Langgraph/api-surface]] | 待接合 |
| 向量检索（Qdrant，`qdrant-client`） | 内建知识检索链路（`internal_knowledge` 配置域，见 [[repos/Langgraph/submodules/领域能力组件/overview]]） | 向量库服务端（未 ingest；字段级契约未取证）；**该依赖在 api-depend 中明确标注「无独立契约页」** | [[repos/Langgraph/api-depend]]「外部接口依赖」Qdrant 行：失败影响＝知识召回为空、`rag_context` 缺失，回答退化为纯通用对话（不阻断主链路） | [[repos/Langgraph/api-depend]] | 待接合 |

> 同仓两端、**无需待接合**的契约（仅供对照，不入上表）：[[global/contracts/检查点持久化契约]]（装配/图执行写 ↔ dispatcher 断点恢复读）、[[global/contracts/任务验证成功事件契约]]（规划 dispatcher 发 ↔ 反思订阅者收）。
>
> **非仓级对端（宿主机依赖，不入上表）**：宿主机 `node` / `git` 可执行文件（`IntegrationConfig.node_executable`、`infra/tools/git_tools.py`）、本地文件系统（L3 长期画像 `./data/user_memory`、GC 归档 `./data/gc_archive/sessions.jsonl`）、本地 embedding 计算（`sentence-transformers` + `tiktoken`）—— 证据见 [[repos/Langgraph/api-depend]]，其「另一端」是宿主环境而非仓库，故不登记为待接合边。

## 已知盲区 / 未解析链接
- **深挖未开始（Stage 9）**：`repos/Langgraph/flows/**` 六件套 0 篇；[[repos/Langgraph/candidate-flow]] 的 `已深挖` 标记尚未回填。因此所有指向 flows 的引用当前均以 [[repos/Langgraph/candidate-flow]] 承载，**未建立 `flows/*` wikilink**（避免断链）。
- **全局用例未落盘（Stage 6 剩余）**：`global/use-cases/**` 0 篇（业务域概念字典 8 篇已齐，见 `global/domains/*`）。
- **收尾两件套未落盘（Stage 10）**：`index.md`、`global/architecture/system-architecture.md` 尚未生成；已完成的是 `log.md`、本页与 `repos/Langgraph/architecture.md`。
- **low confidence 取证缺口（影响接口判断，切勿据此下强结论）**：`GET /health` 响应体字段；`api/ops_router.py` 两个 handler 函数名与返回字段；5 条路由均无鉴权/限流出处；`pillow`（疑无调用点）与 `pyyaml` 调用点；LLM provider 适配实现细节；`MasterAgentState` 除 `messages/rag_context/user_profile/_recovery_attempts/_last_failed_node` 外的字段名；`ExecutionPlan`/`PlanStep`/`AgentResponse`/`AgentStatus`/`AgentStep` 仅取证到符号与位置；依赖「失败影响」列为职责推断（未断网实测）。
- **外部依赖对端整体缺失**：上表 5 条跨仓边的对端仓均未 ingest，跨仓调用链证据**只到本仓出口**为止。
- **已知源码漂移（快照口径，勿作证据）**：SPEC v3.1 引用的 `components/agents/knowledge_agent.py` 在仓内不存在；源仓自带 `sources/Langgraph/code-kb/terrain_scan.md` 为既有笔记、与源码有出入，不作证据。
- **已知高危缺陷线索**：`app/container.py::_build_graph_middlewares` 仅定义 4 个形参却传入 `memory_recall_top_k=`，按当前源码将抛 `TypeError`（推断，未运行验证）；另 `schemas/__init__.py`、`protocols/__init__.py` 的 `__all__` 含未 import 符号（`FallbackTrigger`、`FailureCategory`、`ToolCapableAgentProtocol`），对应 `from ... import ...` 与 `import *` 会失败。
- **【Step #19 追加】repo-usecases 视图判断**：**非零场景，不追加「零场景」判断行** —— 仓内 usecases 实测 3 篇：[[repos/Langgraph/usecases/单轮问答请求处理]]、[[repos/Langgraph/usecases/流式问答请求处理]]、[[repos/Langgraph/usecases/长程任务执行与滚动接力]]（stage 4 闸门为 instructionSelfReport，无 exists 要求，3 篇已覆盖对外三个可见面：同步单轮 / SSE 流式 / 长程接力）。对照之下 `global/use-cases/**` 为 0 篇，属**待补**而非「零场景裁决」：8 个业务域已在 `global/domains/*` 就绪，全局用例提升留待 Stage 6 收尾。
- **【Step #19 追加】待接合边本次新增 3 条**：`GET /health` 探活、`/v1/ops/observability/{inspect,report}` 运维观测、Qdrant 向量检索 —— 三者均**本仓侧亦无契约页**（前两条因字段/函数名未取证、第三条因对端未 ingest），属「双向都缺」的边，优先级低于 5 篇 `partial` 契约；若后续要补，先取证 `api/ops_router.py` 与 `schemas` 侧响应模型。
- **【Step #19 追加】未落盘的 flow wikilink（未解析链接登记）**：`global/domains/*` 的「实现该域的流程」列按 `repos/Langgraph/flows/{流程名}/主干流程` 预置了指向，目标页当前不存在（deep-dive 未开始）；序 4「图级洋葱中间件管线」与序 12「运行期数据治理与遥测」因流程名含 `/` 已改用 inline code + [[repos/Langgraph/candidate-flow]]。**必须在 backlinks / deep-dive 阶段收口**，否则最终 lint 会报断链。
- **【Step #19 追加】未取证实现体（low/medium confidence 影响面）**：`infra/checkpoint/deferred.py`、`infra/maintenance/session_gc.py`（120–249 行）、`infra/observability/core.py`（140–227 行）、`components/planning/dispatcher.py`（120–201 行，含 `_restore_state()` 实现体）、`components/internal_knowledge/{acquisition,organization,storage}/**`、`components/intent/**` 与 `components/recovery/**` 的具体类名 —— 这些区域只到门面级，凡涉其内部行为的结论按 `confidence: medium/low` 使用。
- **【Step #19 追加】观察位未深挖**：A1 `components/incident_triage`（图不可达、仅 `tests/test_incident_triage.py` 驱动）、A2 `components/internal_knowledge/memory/router.py:MemoryOpRouter.dispatch()` 记忆工具分发链、A3 `components/reflection/**` 反思预算挖掘回路（序 10 预算卡的上游生产者）—— 三条均未升格为 flow 六件套，其契约与数据结构由 submodule 页与 `global/contracts/*` 承载。

## 维护约定

- 本页只追加：待接合边在**对端 ingest 后**把状态由 `待接合` 改为 `已接合` 并补双向链，不删除历史行。
- 本页的计数口径为 `glob /code-kb/**/*.md` 实测值，每次追加时重测并注明日期。
- 覆盖度行按「深度」分档追加，**不回改旧行**：`只地形扫描` → `子模块已解析` → `流程已深挖`。当前为 `子模块已解析`；deep-dive 完成后由 stage 9/10（step 28）再追加终版行，并在该行注明 `flows/**` 6 件套与 `已深挖` 标记的实测完成数。
- **2026-12-17（stage 8 · Step #19，coverage 初版）**：本轮 append 覆盖度行 1 条、待接合边 3 条、盲区 6 条；同日 `glob /code-kb/**/*.md` 实测 **79 篇**；上一行「已识别 30」已在本轮新行内勘误为「12 条主清单 + 3 观察位」，按只追加原则未改动旧行文本。
- **2026-12-17（stage 6 · Step #18，global/use-cases 落盘）**：append 端到端业务场景页 **7 篇**（`服务启动与对话入口就绪`、`单轮对话问答端到端`、`流式对话问答与人工审批挂起`、`长程复杂任务编排与滚动接力`、`失败自愈与断点续跑`、`记忆召回与用户画像沉淀`、`运行期会话回收与观测巡检`），覆盖 candidate-flow 序 1~12 与 3 条观察位的编排归属（一场景可串多条流程，序 10/11/12 分别落在 `长程复杂任务编排与滚动接力` 与 `运行期会话回收与观测巡检` 内，**不另建页**，与此前「序 10/11/12 无独立 usecase」的登记一致）。同日 `glob /code-kb/**/*.md` 实测 **165 篇**；7 篇共 **242 条 wikilink**、node 全量解析 **断链 0**、`type: use-case` **7/7**。**遗留待终检**：`global/domains/*`、`global/contracts/*` 尚未回链本批 use-case 页（单向悬挂），交 backlinks / step 28 统一收口。

## stage 10 终检收口追加记录（Step #28，只追加不回改旧行）

- **【双链一致性终检结论】** 严格字面量口径（不做空格归一化、不跳过 inline code）全库扫描 `/code-kb/**/*.md`：**断链 0**；孤立页仅 **2** 枚 —— `index.md`、`log.md`，两者均为**有意入口页**（导航入口与流水留痕），非缺陷。全库 frontmatter 齐备（每篇首行均为 `---`）。
- **【本轮唯一的链接级修补 —— Step #18 遗留的单向悬挂已闭环】** `global/domains/*`（8 篇）与 `global/contracts/*`（7 篇）此前只被 `global/use-cases/*` 单向引用，本轮在 15 篇页尾各追加一节反向链（域侧 `## 相关端到端场景（global use-cases · 反向链）`、契约侧 `## 关联端到端场景（global use-cases · 反向链）`），按「触发者 → 域 → 流程 → 契约」的实际编排归属逐条建立引用，**只加链接、不改一字正文**。修补后 `global/use-cases/*` 的入链来源＝`index.md` + 8 篇域页 + 7 篇契约页 + 7 篇用例互链，**producer/consumer/depends-on 边双向可达**。
- **【其他链接级修补（本 stage 累计）】** ① `submodules/装配与接入网关/overview.md`、`submodules/基础设施适配层/overview.md` 各追加 5 条配套成员页链接（`api-both` / `feature-coupling` / `state-transition` / `constrains` / `data-models`），使 submodule 六件套内部互链闭环；② Step #24 已修 7 处严格口径残留断链（6 处示意性占位改为文字描述 + 1 处 `use-cases` 目录级链接改指具体场景页）。
- **【待接合边 · 本轮无新增】** 跨仓边仍为上表 **8 条**（5 条 `partial` 契约对应的外部对端 + 3 条双向都缺的 `/health`、ops observability、Qdrant），本轮终检**未发现新的待接合边**；宿主机依赖（`node`/`git`、本地文件系统、本地 embedding）仍按「非仓级对端」不入表。
- **【残余盲区 · 本轮无新增取证，以下沿用且仍未收口】** ① 外部对端仓整体未 ingest，5 条 `partial` 契约的跨仓调用链证据**只到本仓出口**为止；② low confidence 取证缺口（`GET /health` 响应体字段、`api/ops_router.py` 两个 handler 名与返回字段、5 条路由无鉴权限流出处、`pillow`/`pyyaml` 调用点、LLM provider 适配细节、`MasterAgentState` 多数扩展字段名、`ExecutionPlan`/`PlanStep`/`AgentResponse`/`AgentStatus`/`AgentStep` 仅到符号级、依赖「失败影响」为职责推断）**均未补取证**；③ 未取证实现体清单（`infra/checkpoint/deferred.py`、`infra/maintenance/session_gc.py` 120–249、`infra/observability/core.py` 140–227、`components/planning/dispatcher.py` 120–201、`components/internal_knowledge/**`、`components/intent/**`、`components/recovery/**`）**未变**；④ 观察位 A1~A3 三条仍未升格为 flow 六件套；⑤ 批 2/3/4 共 **54 篇** flows 页缺 Tier2/3 frontmatter（`domain`/`entry-point`/`related-flows`/`related-contracts`/`related-submodules`），**非 Tier1 硬门禁**，`domain` 不得臆造，故保持缺项；⑥ 4 个流程（序 2、序 3、序 4、序 7）为 `partial` / `confidence: medium`；⑦ **高危缺陷线索仍未运行验证**：`app/container.py::_build_graph_middlewares` 仅 4 个形参却传入 `memory_recall_top_k=`（按源码将抛 `TypeError`），`schemas/__init__.py`、`protocols/__init__.py` 的 `__all__` 含未 import 符号 —— 均属推断，未改源码、未实测。
- **【名称差异裁决（终检口径）】** `flows/` 目录名与 `repos/Langgraph/candidate-flow.md` 表内名称的 4 处差异（序 2、序 3 表内带空格；序 4、序 12 表内带括注）**一律以磁盘目录名建链，不重命名任何目录**；`index.md`、`system-architecture.md`、`global/use-cases/*` 的流程链均已采用磁盘目录名，实测 12/12 命中。
- **【终版计数】** 本轮 `glob /code-kb/**/*.md` 实测 **167 篇**；四件套 `index.md` / `log.md` / `global/architecture/system-architecture.md` / 本页**均已落盘**；覆盖度终版行为「流程已深挖」（12/12 流程、72 篇 flows、断链 0）。
- **【contracted flow 占位补链（本轮第二处链接级修补）】** 7 篇 `global/contracts/*` 的「使用该契约的流程」节此前留有「deep-dive 后替换为 flows 锚点双链，本轮不预置不存在的 flow 链接」的占位说明，因 deep-dive 已完成而**转为过期说明**。本轮在该占位行后各追加 1 条「终检补链（Step #28）」条目 + 真实 `flows/{流程名}/主干流程` 双链，共 **21 条**（HTTP 3 / SSE 2 / 人工审批 3 / LLM 4 / MCP 2 / 检查点 4 / 验证成功事件 3），**不改动既有正文段落**；全部以磁盘目录名建链，实测全部命中。
- **【终检机械复核（最后一次全库扫描，可在后续复用，勿重跑）】** `PAGES = 167`、`WIKILINKS = 3047`、`BROKEN = 0`、`ORPHANS = 2`（`index`、`log`，有意入口页）。至此本轮 ingest 的**链接级闸门全绿**：双向闭环（use-cases ⇄ domains/contracts）、flow 链为真实路径、无死链、无非法孤立页。
