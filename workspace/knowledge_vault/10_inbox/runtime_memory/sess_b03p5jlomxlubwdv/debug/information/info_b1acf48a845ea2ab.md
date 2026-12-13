---
info_id: "info_b1acf48a845ea2ab"
cognizer_id: "working_memory_agent"
topic: "step_1_repo_explorer"
source: "chat://runtime/sess_b03p5jlomxlubwdv#step_1_repo_explorer"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (step_1_repo_explorer)

## 核心摘要

> [!abstract] 一句话摘要
> [step_1_repo_explorer] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#step_1_repo_explorer` 的原始符号切片。

## 原始切片明细

## Step #1 交卷结论（只读地形扫描 + 边界候选采集）

### 一、工具执行实况（须交接核验的缺口）

| 任务项 | 状态 | 说明 |
|---|---|---|
| `okl.mjs resolve` | ❌ **未执行成功** | 在虚拟根 `/` 与 `/code-kb` 下 `glob **/okl.mjs` 均返回 *No files found*，脚本位置未能在本轮定位完成 |
| `pipeline status --repo infra` | ❌ **未执行** | 依赖上一条 |
| 地形信号扫描 | ✅ 完成 | 基于 `/sources/infra` 根目录清单 + README.md(322行) 全量读取 |
| 3 组 submodule 候选 | ✅ 完成 | 见下 |
| flow 入口候选 | ✅ 完成 | 9 条，见下 |

**{kb-root} 绝对路径：本轮未能解析出，待 Step#2 补齐。**
下一步首要动作（已写入记忆）：
```
ls /skills/okl-authoring/            # 已确认含 registry.yaml/references/templates/pipelines，scripts/ 待确认
node /skills/okl-authoring/scripts/okl.mjs resolve
node /skills/okl-authoring/scripts/okl.mjs pipeline status --repo infra
```
⚠️ 另注：`/code-kb` 目录 `ls` 返回空（KB 尚未 scaffold）；`/knowledge_vault`（10_inbox/20_wiki/loomis-spatial-vault/template-dirs）与 code-kb 体系非同一根，**{kb-root} 必须以 resolve 输出为准，不得臆断**。

---

### 二、仓库形状 / 技术栈 / 分层

- **技术栈**：纯 **Python**（LangChain / LangGraph / DeepAgents / Pydantic / qdrant-client / sentence-transformers / langchain-mcp-adapters）。**非 C/C++ 仓**，根目录**无** CMakeLists.txt / Makefile / conanfile.* / vcpkg.json / package.json / go.mod / Cargo.toml，仅有 `__init__.py` + `SPEC.md` + `README.md` → 按 `general-flow-discovery` 路径处理，不适用" C/C++ 优先"规则。
- **三层分层**：
  1. **包门面层**：`__init__.py`（统一公共 API + 注入 `PYTHONUTF8=1`）、`deepagent_runtime.py`（向后兼容重导出垫片）
  2. **能力域子包**：`backends/`、`deepagent/`、`middlewares/`、`tools/`、`skills/`、`mcp/`、`vector/`
  3. **横切基础设施**：`adapters.py`、`exceptions.py`、`registry_exception_mapper.py`、`default_exception_specs.py`、`observability.py`、`sanitization_pipeline.py`、`quality_evaluator.py`
- **入口区域**（无 main.*/CLI，为"库门面 + 工厂 + 运行器"三件套）：装配 `deepagent/factory.py::DeepAgentRuntimeFactory.build_worker()` + `backends/factory.py::BackendFactory.create()`；执行 `deepagent/runner.py::DeepAgentWorkerRunner.run()`；自发现 `tools/registry.py::AggregatedToolRegistry.build_from_catalog()` + `@register_provider`（GitToolProvider=20、McpToolProvider=30）。
- **排除项**：langchain / langgraph / deepagents / pydantic / qdrant-client / sentence-transformers / langchain-mcp-adapters 等第三方依赖**不建 submodule**；`__pycache__/` 视为构建产物跳过。

---

### 三、① 3 组中文命名 submodule topic 候选

**组A【模型适配与韧性中间件链】**
`模型适配器`（adapters.py）· `模型灾备切换中间件`（middlewares/model_failover.py，瞬态400原地重发→切备用）· `JSON容错修复中间件`（middlewares/local_json_healer.py）· `输入清洗与JSON修复管道`（sanitization_pipeline.py）· `韧性聊天模型包装`（deepagent/spec.py: ResilientChatModel）

**组B【DeepAgents运行时与受控后端】**
`运行时配置规范`（deepagent/spec.py: DeepWorkerSpec，frozen）· `子智能体装配与中间件链`（deepagent/subagents.py，AGENTS.md 占位符渲染）· `运行时工厂与执行器`（deepagent/factory.py + runner.py）· `受控文件系统后端`（backends/filesystem.py + encoding_fallback.py）· `本地沙箱与权限守卫`（backends/sandbox.py + permissions.py: WorkspacePathGuard 三重校验 + factory.py 三模式）· `横切治理中间件`（middlewares/deepagent_bridge、context_window、telemetry、tool_sanitizer）

**组C【扩展装配与可观测性】**
`工具自发现注册`（tools/registry.py + git_tools.py 9个受控Git工具）· `技能目录加载与桥接`（skills/catalog_loader.py + skill_loader.py，integration.json/SKILL.md/global-agents 权限）· `MCP连接池`（mcp/client_manager.py + tool_provider.py，stdio/sse/streamable_http 降级）· `统一异常与声明式映射`（exceptions.py + registry_exception_mapper.py + default_exception_specs.py）· `可观测性基础设施`（observability.py: contextvars/脱敏/log_execution/emit_component_status）· `向量存储与质量评估`（vector/local_embedder.py BAAI/bge-small-zh-v1.5 + qdrant_store.py + quality_evaluator.py L1/L2）

---

### 四、② flow 候选入口线索（9 条）

1. **Worker 编译装配流** — `DeepAgentRuntimeFactory.build_worker(spec)` → BackendFactory.create → 工具聚合+保留名过滤 → AGENTS.md 渲染 → 中间件洋葱 → `create_deep_agent()`
2. **请求执行流** — `DeepAgentWorkerRunner.run(route_context, thread_id)`（首次懒加载编译图并缓存）→ extract_chat_models → 绑定 trace_id/session_id → 消息清洗 → LLM 轮次(滑窗折叠+伪终止续推) → 工具调用 → AgentStep/AgentResponse
3. **模型容灾与异常标准化流** — ModelFailoverMiddleware → 瞬态400原地重发 → backup_model → RegistryExceptionMapper.map → FailureContext → DeepAgentExecutionError（GraphInterrupt 严格透传）
4. **工具自发现注册流（启动期）** — 递归扫描 `@register_provider` → `inspect.signature` 依赖注入 → `get_tools_for_agent(agent_name)`
5. **技能发现与渐进式披露流** — SkillCatalog 解析 integration.json + `*/SKILL.md` frontmatter → 权限隔离 → DeepAgentSkillLoader 转虚拟根 `/skills` → `create_deep_agent(skills=...)`
6. **受控文件读写与编码降级流** — GuardedFilesystemBackend → `_strip_win_prefix`/`_resolve_path` → WorkspacePathGuard → 结构化错误回灌 LLM → 非UTF-8 委派 encoding_fallback(GBK)
7. **受控 Shell 执行流** — GuardedLocalSandboxBackend → bash 跨平台查找 → `chcp 65001` → `stdin=DEVNULL` → 超时熔断+输出截断+反退化护栏
8. **MCP 工具接入流** — McpClientManager 连接池 → 拉工具列表 → 权限过滤 → McpToolProvider 注册进 Catalog
9. **向量检索与质量评估流** — LocalSentenceEmbedder → QdrantVectorStore(COSINE) → TwoStageQualityEvaluator L1 零Token快筛 → L2 语义深度评分

---

### 五、落盘与句柄

- **工作记忆要点卡**：`MemoryRef: info_6898698df59c5a35`（主题 `infra_step1_terrain_scan_and_boundary_candidates`，原文 6751 字符无损落盘，可 `memory__read_refs(['info_6898698df59c5a35'])` 水合）
- **OKL 知识库页面落盘**：**0 个**（本步为只读扫描阶段，未调用 `write_file`/`edit_file`，符合只读约束）
- **待补缺口**：{kb-root} 绝对路径 + initial pipeline status，需 Step#2 首轮补跑 `resolve` 与 `pipeline status --repo infra` 后方可进入 terrain 页 scaffold。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
