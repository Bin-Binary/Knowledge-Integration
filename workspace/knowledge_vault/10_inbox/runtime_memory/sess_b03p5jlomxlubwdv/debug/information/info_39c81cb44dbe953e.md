---
info_id: "info_39c81cb44dbe953e"
cognizer_id: "working_memory_agent"
topic: "step_8_workspace_builder"
source: "chat://runtime/sess_b03p5jlomxlubwdv#step_8_workspace_builder"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (step_8_workspace_builder)

## 核心摘要

> [!abstract] 一句话摘要
> [step_8_workspace_builder] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#step_8_workspace_builder` 的原始符号切片。

## 原始切片明细

## Step #8 交卷结论（supplements stage 上半：术语与契约面）

### 一、落盘文件清单（2/4 落盘，2 页未及写入）

| # | 绝对路径 | status | confidence | 内容要点 |
|---|---|---|---|---|
| 1 | `/code-kb/repos/infra/glossary.md` | **✅ 已落盘** | medium | 6 大分组术语表（后端权限 11 / 运行时中间件 12 / 模型容错 11 / 能力供给 12 / 数据评估 6）+ 6 条易混淆对照 + 3 条低置信点；每条术语均带 `sources/infra/...:Symbol()` 出处与关联页 wikilink |
| 2 | `/code-kb/repos/infra/api-surface.md` | **✅ 已落盘** | high | 结论先行：本仓**无 HTTP/RPC/MQ**，接口面 = `infra/__init__.py` 的 22 个 `__all__` 符号 + 4 类约定式扩展点；分 A 执行门面 / B 后端守卫 / C 观测 / D 模型异常 / E 扩展点共 5 组表格 |
| 3 | `/code-kb/repos/infra/api-depend.md` | **❌ 未落盘** | — | 已收集全部证据（见下 §三），因轮次耗尽未写入 |
| 4 | `/code-kb/repos/infra/data-models.md` | **❌ 未落盘** | — | 已收集全部证据（见下 §三），因轮次耗尽未写入 |

### 二、合规性自查

| 要求 | 达成情况 |
|---|---|
| Tier1 frontmatter 齐全（title/type/created/updated/repo/sources/confidence/status） | ✅ 两页 8 字段齐备 |
| `updated` 为当天 | ✅ `2026-06-10` |
| `sources` 真实证据、durable 无行号 | ✅ 全部 `sources/infra/path.py:Symbol()` 或裸路径，**零行号** |
| `confidence` 诚实 | ✅ glossary `medium`（含 3 条待核）、api-surface `high`（`__init__.py` 实读） |
| 与 submodule/usecase 双向链接 | ✅ 两页「相关页面」均链向 `[[repos/infra/usecases/...]]` 与 `[[repos/infra/submodules/.../overview]]`，含前向链接指向 Step#5 遗留未建的 5 个 topic 目录 |
| 严格按 scaffold 打印路径写入 | ⚠️ **scaffold 不可执行**（`okl.mjs` 全域缺失，`glob **/okl.mjs` → No files found）；改用直读 `/skills/okl-authoring/templates/{glossary,api-surface,api-depend,data-models}.template.md` 并按原生骨架落盘（等价替代，延续 Step#1→#7 同一根因） |
| 不覆盖人工内容 | ✅ 目录内原本无这 4 页 |

### 三、未落盘两页的完整证据（下游可直接续写，无需重扫）

**api-depend.md（本仓依赖的外部接口/第三方库）** — 已实证的导入清单：

- `deepagents`（外部框架，本仓核心依赖）：`create_deep_agent`（`deepagent/factory.py`）、`StateBackend`+`BackendProtocol`（`backends/factory.py`）、`FilesystemBackend`+`filesystem` 模块（`backends/filesystem.py`）、`ExecuteResponse`+`SandboxBackendProtocol`（`backends/sandbox.py`）、`GrepMatch`+`ReadResult`（`backends/encoding_fallback.py`）。SPEC 要求 `>= 0.7.0`。
- `langchain` / `langchain_core`：`AgentMiddleware`+`AgentState`+`ModelRequest`+`ModelResponse`（`middlewares/{bridge,context_window,registry,telemetry,tool_sanitizer,__init__}.py` 共 6 处）、`BaseChatModel`、`BaseTool`、`BaseMessage`/`HumanMessage`/`AIMessage`/`ToolMessage`、`ChatResult`/`ChatGenerationChunk`、`Runnable`/`RunnableLambda`/`RunnableSerializable`/`RunnableConfig`、`AsyncCallbackManagerForLLMRun`/`CallbackManagerForLLMRun`、`OutputParserException`。**共 20+ 文件依赖，是全仓最重外部面。**
- `langchain_mcp_adapters`：`MultiServerMCPClient`（`mcp/client_manager.py`，**唯一使用点**，且为函数内延迟导入）。
- `qdrant_client` + `qdrant_client.models`（`vector/qdrant_store.py`）。
- `sentence_transformers`：`SentenceTransformer`（`vector/local_embedder.py`，唯一使用点）。
- 未发现 `mcp` 官方包直接导入（`grep "from mcp"` → No matches）。
- **注意**：`infra` 对本仓 `components/` `graphs/` `app/` 的导入数为 **0**（SPEC §6.1 反向依赖禁令），这是本页最重要的「不该出现什么」结论。

**data-models.md（仓内核心数据结构）** — 已实证的结构清单：

- `PathAccessRule`（`backends/permissions.py`）：`@dataclass(frozen=True)`，字段 `pattern: str` / `operations: Tuple[FileOperation,...]` / `mode: Literal["allow","deny"]` / `reason: str=""`。
- `FileOperation = Literal["read","write","edit","list","search"]`（同文件）。
- `DEFAULT_DENIED_PATTERNS: Tuple[str,...] = (".env",".env.*","*.pem","*.key","*.p12","*.pfx",".git/*",".git/**")`（同文件）。
- `WIKI_THREE_STAGE_RULES: Tuple[PathAccessRule,...]`（同文件）：4 条 deny 规则覆盖 `gold/*` `gold/**` `release/*` `release/**` 的 write/edit。
- `AgentBusinessError`（`exceptions.py`）：私有字段 `_error_code` / `raw_output` / `_user_friendly_hint` / `_metadata: Dict`；只读属性 `error_code` / `user_friendly_hint`；方法 `to_failure_metadata() -> Dict`，返回 `dict` 拷贝（**防外部篡改**）。5 个子类：`LowConfidenceIntentError`（`intent.low_confidence`）、`StructuredOutputError`（`output.format_error`）、`ModelServiceUnavailableError`（`model.rate_limited`/`model.unavailable`）、`KnowledgePipelineError`（`knowledge.{stage}_error` 动态码）、`SkillAccessDeniedError`（`integration.skill_access_denied`）。
- `DeepWorkerSpec`（`deepagent/spec.py`）：`frozen=True`，含 `recursion_limit` 字段。
- `FailureContext`（`default_exception_specs.py`）：不可变故障上下文。
- `BackendProfile`：字符串字面量联合类型（`ephemeral`/`wiki_restricted`/`local_sandbox`/`composite`）。
- **共性模式**：本仓数据模型一律 **frozen dataclass / 只读 property / dict 拷贝返回**，无 setter、无可变默认值 — 可作为 data-models 页的「结论先行」。

### 四、工作记忆句柄

| MemoryRef | 说明 |
|---|---|
| `info_bc2508732baefb85` | Step#7：11 场景↔24 流程映射、12 submodule overview 实证清单、四类步骤标签口径 |
| `info_2828cc4706be62eb` | Step#6：24 条流程 P0–P5 分配、11 模块文件树、`grep ^class` 失效防呆 |
| `info_92e3ebcd6e4c38f9` | 组C 6 topic 源码落点 + 4 件套口径 |
| `info_bb169baf4699b465` | 组B runtime/backends 证据锚点 |
| `info_0dfdfc73ff5e9689` | 组A submodules 边界与依赖边 |
| `info_ebe0706b22b64e40` | terrain：kb-root 判定 + 12 模块 + 9 条 flow 入口 |
| `info_6898698df59c5a35` | Step#1 地形扫描原文 |

### 五、低置信点汇总（本步新增）

1. **[模糊待澄清]** `observability.py` 与 `observability/` 若并存，活跃落点未以导入链逐行反查确认。
2. **[模糊待澄清]** `infra/vector/` 是否带 `__init__.py` 未确认 → `from infra.vector...` 导入可用性存疑；`__init__.py:__all__` 的 22 个符号中**无任何 vector/tools 导出**，说明两块仅经工厂间接使用。
3. **[需进一步拆解]** `extract_chat_models` 返回是否恒为二元组；无备用模型时第二项为 `None` 还是等同主模型未核实。
4. **[需进一步拆解]** `GuardedFilesystemBackend` / `GuardedLocalSandboxBackend` 构造签名按 SPEC + 导入推断，未逐行确认。
5. **[模糊待澄清]** `DeepAgentWorkerRunner` 图缓存键是否为完整 `DeepWorkerSpec`，未核实。
6. **[需进一步拆解]** SPEC 设计名（`deepagent_runtime.py` / `deepagent_bridge.py` / `model_failover.py` / `local_json_healer.py`）与实际落点全部不一致，已在 glossary §六 建对照表消歧。

### 六、下游交接

1. **🔴 补写 2 页**：`api-depend.md`、`data-models.md` 按 §三 证据直接落盘即可，无需重扫源码。
2. **🔴 恢复 `okl.mjs`**：仍为全局目标「status 全 stage 为 done」的**唯一阻断根因**（Step#1→#8 一贯），需补跑全部 `pipeline done`。
3. **🔴 submodules stage 遗留 5 topic × 4 件 = 20 页未落盘**（Step#5 遗留，Step#8 已为其中 5 个 topic 预置前向链接，页面建好后链路自动闭合）。
4. **supplements 下半仍余 5 页**（按 supplements.md 共 9 页必生成）：`deployment.md`、`config.md`、`security.md`、`risks.md`、`nfr.md` 之类尚未开始。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
