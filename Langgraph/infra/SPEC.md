# `infra` 基础设施层技术规范（Spec v2.3 - 演进定稿版）

## 1. 架构定位与职责边界

### 1.1 定位：“确定性大脑 + 自主化特种兵”的底层基座
本规范严格遵循平台 **依赖倒置（DIP）**、**开放封闭（OCP）** 与 **四层隔离（graphs / components / infra / protocols）** 原则。`infra/` 仅作为纯底层能力库与单体深度执行运行时，**绝不反向依赖 `components/`、`graphs/` 或 `app/`**。

### 1.2 职责切分矩阵（零冲突契约）

| 能力领域 | 归属层级 | 实现策略 |
| :--- | :--- | :--- |
| **全局意图/路由/8节点主图** | `graphs/` + `components/` | **保留自研**（`master_graph`、`intent`、`routing`） |
| **全局人工审批门 & 记忆提交** | `graphs/governance_graph` & `persistence_graph` | **保留自研**（顶层 LangGraph `interrupt` 与状态持久化） |
| **知识四层组织与三阶段治理解耦** | `components/internal_knowledge/` | **保留自研**（L1~L4 领域知识模型、`debug → gold → release` 治理） |
| **单兵深度执行引擎（Context + 内部 Sub-agent）** | **`infra/deepagent_runtime.py`** | **引入 DeepAgents (`>= 0.7.0`)**（长上下文自动压缩 + 局部隔离 `internal_subagents` 源码深挖） |
| **受控文件系统、Shell 沙箱与多目录挂载** | **`infra/backends/`** | **引入 DeepAgents**（替代 `builtin_tools.py`，支持 `ephemeral` / `wiki_restricted` / `local_sandbox` / `composite`） |
| **执行器运行经验记忆（`AGENTS.md`）** | **`infra/deepagent_runtime.py`** | **引入 DeepAgents `MemoryMiddleware`**（沉淀仓库构建命令/工具偏好，与业务知识库互补） |
| **高效批量文件 & 全平台 Git 工具集** | **`infra/tools/batch_file_tools.py` & `git_tools.py`** | **完整保留**（作为高吞吐领域增强工具，priority=20） |
| **技能加载 & 受控脚本 & MCP 池** | **`infra/skills/` & `mcp/`** | **保留 + 适配**（原生 `SkillsMiddleware` + `ScriptToolFactory` `--kb-root` 自动注入与 300s 超时） |
| **LLM 角色适配、容灾、异常映射与可观测** | **`infra/adapters.py` & `middlewares/` & `exceptions.py`** | **完整保留并桥接**（对齐 `RegistryExceptionMapper.__call__` 与 `emit_component_status` SSE 遥测） |

---

## 2. `infra/` 定稿目录结构

```text
infra/
├── __init__.py                     # 统一导出公共 API
├── SPEC.md                         # 本技术规范文档（v2.3）
├── deepagent_runtime.py            # 单体 DeepAgent 运行时工厂（DeepAgentWorkerRunner / DeepAgentRuntimeFactory）
├── adapters.py                     # LLM 适配器（Structured/Hybrid，支撑 llm_factory 5角色池）
├── exceptions.py                   # 统一业务异常体系（AgentBusinessError 层次）
├── registry_exception_mapper.py    # 声明式异常映射引擎（__call__ 输出 FailureContext）
├── default_exception_specs.py      # 默认异常规则（429/504/503/Length/Validation/Parser）
├── observability.py                # ContextVars 追踪、日志脱敏、@log_execution、emit_component_status
├── sanitization_pipeline.py        # 输入消毒 + 网关层 JSON 转义修复
├── quality_evaluator.py            # 两级信息质量评估器（L1 快筛 + L2 语义评分）
├── backends/                       # 替代 builtin_tools.py，提供受控文件系统、沙箱与多挂载点路由后端
│   ├── __init__.py
│   ├── factory.py                  # 组装 State / WikiRestricted / LocalSandbox / Composite 后端
│   └── permissions.py              # 声明式路径白名单（debug 可写，gold/release 强制只读，拦截敏感后缀）
├── middlewares/                    # 护城河中间件链
│   ├── __init__.py
│   ├── local_json_healer.py        # L1 零成本本地 JSON 修复（含 </think> 截断剥离）
│   ├── model_failover.py           # L2 主备大模型透明容灾切换
│   └── deepagent_bridge.py         # 实现 AgentMiddleware，桥接输入清洗、主备容灾、SSE 遥测与 FailureContext
├── skills/                         # 外部技能加载与受控脚本执行
│   ├── __init__.py
│   ├── catalog_loader.py           # 权限隔离与目录解析核心
│   ├── skill_loader.py             # 为 DeepAgents 原生 SkillsMiddleware 输出标准技能目录列表
│   ├── script_tool_factory.py      # 受控多语言脚本执行器（含 Windows Bash 兼容、--kb-root 注入、300s 超时）
│   └── tool_provider.py            # SkillScriptToolProvider（priority=20，含 skill__read_doc）
├── tools/                          # 工具自发现注册中心与高吞吐增强工具
│   ├── __init__.py                 # 已移除 BuiltInToolProvider
│   ├── registry.py                 # ToolProviderCatalog + AggregatedToolRegistry（反射 DI 注入）
│   ├── batch_file_tools.py         # 批量读写与检索工具（priority=20，解决 N+1 往返耗时）
│   └── git_tools.py                # 受控全功能 Git 工具集（priority=20，非交互防卡死）
├── mcp/                            # MCP 客户端连接池
│   ├── __init__.py
│   ├── client_manager.py           # stdio/sse/streamable_http 连接池与单点降级
│   └── tool_provider.py            # McpToolProvider（priority=30）
└── vector/                         # 向量化与 Qdrant 检索
    ├── local_embedder.py           # SentenceTransformer (bge-small-zh-v1.5 / bge-m3)
    └── qdrant_store.py             # Qdrant 向量数据库适配器
```
## 3. 核心模块详细规范（含演进特性契约）

### 3.1 `infra/backends/`（受控文件系统、沙箱与多挂载点路由）
替代原 `infra/tools/builtin_tools.py`，适配 `deepagents >= 0.7.0` 协议契约（使用已初始化的 `BackendProtocol` 实例，读取返回 `ReadResult.file_data`）。

* **后端配置矩阵（`BackendFactory`）**：
  1. `ephemeral`：返回 `StateBackend()` 实例（纯内存临时状态，零宿主机磁盘副作用，无 `execute` 工具）。
  2. `wiki_restricted`（专为 `components/internal_knowledge` 定制）：
     * 基于 `GuardedFilesystemBackend(root_dir="data/llm_wiki", virtual_mode=True)` + `WIKI_THREE_STAGE_RULES`。
     * `/debug/**` 允许 `read`、`write`、`edit`、`glob`、`grep`；`/gold/**` 与 `/release/**` **强制只读**。
  3. `local_sandbox`：基于 `GuardedLocalSandboxBackend`，继承 Windows Git Bash 探测、`PYTHONIOENCODING="utf-8"`、`stdin=DEVNULL`、`60s` 超时熔断、`24,000` 字符输出截断及**超长命令夹带写文件反退化拦截**。
  4. **`composite`（演进扩展：多挂载点虚拟文件系统）**：
     * 基于 DeepAgents 原生 `CompositeBackend`，在单次执行会话内将不同物理目录与权限策略挂载至同一虚拟根路径下：
       * `/repo/**` ➔ 只读源码仓后端（全局 `write`/`edit` 拒绝，防止深度分析时误改目标代码）；
       * `/wiki/**` ➔ `wiki_restricted` 后端（`debug/` 可写，`gold/` 与 `release/` 只读）；
       * `/scratch/**` ➔ 纯内存 `StateBackend()`（存放临时分析草稿，任务结束自动销毁）。
* **安全权限基线（`permissions.py`）**：
  * 全局默认拦截 `.env`、`.env.*`、`*.pem`、`*.key`、`.git/**` 及越出 `allowed_roots` 的路径访问。

---

### 3.2 `infra/middlewares/deepagent_bridge.py`（护城河全链路桥接中间件）
实现 DeepAgents `AgentMiddleware` 协议，注入平台可观测性与容灾体系：

1. **前置输入消毒（`abefore_agent`）**：调用 `InputSanitizationPipeline.asanitize` 清洗最新 `HumanMessage`。
2. **模型级主备容灾（`awrap_model_call`）**：捕获 `DEFAULT_FAILOVER_EXCEPTIONS` 时自动通过 `request.override(model=backup_model)` 切换备用模型重试。
3. **SSE 实时遥测透传（`awrap_tool_call`）**：内部工具调用时自动触发 `emit_component_status` 推送至当前协程 `_stream_queue_var`；严禁吞没 `GraphInterrupt` 控制流异常。
4. **异常标准化出口（`map_deepagent_exception`）**：精确对齐 `RegistryExceptionMapper.__call__(exc, trace_id=..., failed_stage=...)` 生成不可变 `FailureContext`，包装为 `DeepAgentExecutionError`（继承 `AgentBusinessError`）交由主图 `recovery_node` 处理。

---

### 3.3 `infra/deepagent_runtime.py`（单体 DeepAgent 运行时与演进特性）
提供同步构造、首次调用懒编译缓存的 `DeepAgentWorkerRunner` 及底层工厂 `DeepAgentRuntimeFactory`：

* **不可变配置模型 `DeepWorkerSpec`（`frozen=True`，兼容 Python 3.11 Pydantic 校验）**：
  ```python
  class DeepWorkerSpec(BaseModel):
      model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

      worker_name: str
      system_prompt: str
      backend_profile: BackendProfile = "ephemeral"
      workspace_root: Optional[str] = None
      allowed_roots: Tuple[str, ...] = ()
      extra_path_rules: Tuple[PathAccessRule, ...] = ()
      mount_routes: Dict[str, Any] = Field(default_factory=dict)  # 供 composite 多挂载点路由使用
      enable_shell: bool = False
      shell_timeout_sec: float = 60.0
      skills_dirs: Tuple[str, ...] = ()
      memory_files: Tuple[str, ...] = ()                         # 演进特性：挂载 /memories/AGENTS.md
      internal_subagents: Tuple[Dict[str, Any], ...] = ()         # 演进特性：内部上下文隔离子智能体
      local_interrupt_on: Dict[str, Any] = Field(default_factory=dict)
      enable_telemetry: bool = True
      recursion_limit: int = 80
  ```

* **两项高价值演进特性契约**：
  1. **`internal_subagents`（上下文隔离并行深挖）**：
     * 专用于 `SkillExecutorAgent`（执行 `okl-deep-analysis` 等大型代码库分析技能）与 `internal_knowledge/acquisition` 数据采集。
     * 通过配置只读型 `code_explorer` 子智能体，主 Worker 可使用原生 `task()` 工具并行派发多个隔离上下文窗口读取源码或 Commit Diff，主上下文仅接收提炼后的结构化摘要，彻底消除多文件分析时的上下文噪音污染。
  2. **`memory_files`（跨会话运行经验记忆 `AGENTS.md`）**：
     * 专用于 `SkillExecutorAgent` 与 `LocalSandboxAgent`，挂载持久化 `BaseStore` 与 `/memories/AGENTS.md`。
     * **与 `internal_knowledge` 的严格边界**：领域业务知识与源码本体沉淀进 Qdrant 与 `data/llm_wiki`（L1~L4）；而执行器运行期积累的**工具链偏好与仓库构建规约**（如包管理器类型、排除目录规则、CLI 参数陷阱）沉淀进 `AGENTS.md`，实现跨会话自我进化。

---

### 3.4 `infra/skills/`、`infra/tools/` 与 `infra/mcp/`（扩展与工具协同）
* **双轨技能协同**：
  * `DeepAgentSkillLoader` 将 `SkillCatalog` 权限过滤后的目录输出给 `create_deep_agent(skills=...)`，由原生 `SkillsMiddleware` 按需加载 `SKILL.md`。
  * 同步保留 `SkillScriptToolProvider`（`priority=20`），提供 `<skill>__<script>` 受控脚本执行（保留 `--kb-root` 自动注入与 `300s` 超时）及 `skill__read_doc`（查阅 `pipelines/`、`references/` 等深层子文档）。
* **工具去重保护**：`DeepAgentRuntimeFactory` 自动过滤任何与 DeepAgents 原生保留工具（`ls`、`read_file`、`write_file`、`edit_file`、`glob`、`grep`、`execute`、`task`、`write_todos`）重名的工具，同时完整保留 `BatchFileToolProvider`（`builtin__read_multiple_files` 等）与 `GitToolProvider`（`git__*`）。
## 4. 上层模块接线契约

1. **`app/container.py` 依赖注入**：
   * 在 `_build_core_dependencies` 的 `shared_deps` 中注入 `"exception_mapper": exception_mapper` 与 `"workspace_root": str(Path.cwd().resolve())`。
   * `extract_chat_models(llm_client)` 自动从 `ModelFailoverMiddleware -> LocalJsonHealerMiddleware -> HybridLangChainAdapter` 洋葱链中无损解包主备 `BaseChatModel`，无需修改 `app/llm_factory.py`。
2. **`components/agents/tool_agents.py` 执行器适配**：
   * `LocalSandboxAgent`（`local_sandbox` + `enable_shell=True`）、`SkillExecutorAgent`（`local_sandbox` + `enable_shell=True` + `recursion_limit=120`）与 `McpToolAgent`（`ephemeral` + `enable_shell=False`）统一继承 `BaseDeepToolAgent`，由 `DeepAgentWorkerRunner` 驱动。

---

## 5. 分阶段落地与演进路线

| 阶段 | 核心交付内容 | 状态 |
| :--- | :--- | :--- |
| **Phase 1（核心基座替换）** | 废弃 `builtin_tools.py`，落地 `infra/backends/`、`deepagent_bridge.py`、`deepagent_runtime.py`、`skill_loader.py` 及 `tool_agents.py` 重构，通过 `tests/test_deepagent_infra.py` 5 项离线验收 | **已完成** |
| **Phase 2（知识采集与多挂载隔离）** | 在 `BackendFactory` 中落地 `composite` 多挂载路由，接入 `components/internal_knowledge/acquisition/`，实现只读源码仓与三阶段 Wiki 目录同会话隔离挂载 | **待实施** |
| **Phase 3（并行子智能体与经验记忆）** | 为 `SkillExecutorAgent` 装配只读 `code_explorer` 内部子智能体（并行源码分析）及 `/memories/AGENTS.md` 持久化 Store（跨会话工具规约记忆） | **待实施** |

---

## 6. 验收标准（Acceptance Criteria）

1. **零反向依赖验证**：静态扫描 `infra/` 下所有 `.py` 文件，确认零 `components` / `graphs` / `app` 导入。
2. **三阶段目录防篡改验证**：在 `wiki_restricted` 后端下，写入 `debug/` 成功，对 `gold/` 或 `release/` 执行 `write` / `edit` 返回 `[SECURITY]` 拒绝错误。
3. **跨平台沙箱与反退化验证**：在 `local_sandbox` 后端下，超长命令夹带 `python -c open()` / `Set-Content` 写文件被 `[TOOL_POLICY]` 拦截。
4. **全链路容灾与异常闭环验证**：主模型超时自动切换备用模型；主备双双失败时准确经 `RegistryExceptionMapper.__call__` 映射为携带不可变 `FailureContext` 的 `DeepAgentExecutionError`。
5. **演进特性扩展验证（Phase 2 & 3）**：启用 `composite` 后端时跨挂载点读写权限严格隔离；启用 `internal_subagents` 时主 Worker 上下文不包含子智能体的中间源码检索噪音。
