# 极简主图内核与洋葱中间件架构演进规范（Core Kernel & Graph Middleware SPEC v3.1）

> **版本状态**：`v3.1 (Production Verified)` — 核心 4+1 主图内核、图级洋葱中间件、KnowledgeAgent 纯领域 ACL 与多轮工具调用闭环均已全量落地并端到端验证通过。

## 1. 演进背景与核心结论
随着业务领域持续集成，若在主控状态图（`MasterGraph`）中不断横向挂载独立领域子图，会导致主图拓扑膨胀为复杂的路由交换机；反之，若将所有确定性多步流程全部交给大模型规划节点（`LLMPlanner`）临场拆解，则会带来高延迟、高 Token 消耗及确定性流程被模型改乱的风险。同时，若将上下文治理、记忆持久化等系统级能力剥离到状态图之外（如 `AgentApplication`），则会丧失 LangGraph 原生的 `Checkpointer` 状态快照、流式事件观测与 `recovery_node` 自愈闭环能力。

本规范确立平台长期演进的五大核心架构铁律：
1. **外围洋葱中间件化（Graph Middleware Chain）**：不将横切关注点移出状态图，而是收口为 `graphs/middlewares/` 中的**洋葱模型中间件管线（AOP）**，支持横向零修改热插拔，同时完整保留图状态追踪与自愈闭环能力。
2. **知识能力读写分离与调度隔离**：全局只读背景检索（`fast_retrieve`）作为执行前增强中间件；主动学习与知识沉淀（`deep_learn`）封装为独立垂直领域插件（`KnowledgeAgent`），且**默认设为 `plannable=False`（仅限明确学习意图直达）**，避免重型写库操作误入通用规划器的普通调研任务。
3. **子图下沉与纯领域防腐收口（ACL）**：将原 `knowledge_graph.py` 剥离出主图，将其防腐层（ACL）升级为纯领域模型转换适配器（`RouteContext/AgentResponse` ↔ `PipelineEnvelope`），直接收口至 `KnowledgeAgent` 内部（不再耦合 `MasterAgentState` 字典）。
4. **全链路异常分层与网关防腐边界**：严格执行“底层只抛不管、网关局部自愈、节点统一翻译、主图路由急诊”四层边界；底层 LLM 网关切面就地拦截原生 SDK 异常（如 `ValidationError`）执行本地清洗，**严禁逆向依赖外围状态机的 `DEFAULT_EXCEPTION_SPECS`**。
5. **主图永久 4+1 内核 & 严守 DIP 边界**：主控状态图收敛为永久稳定的 `intent → routing → execution → END`（外挂 `recovery_node`）极简拓扑；LLM 网关洋葱切面全链透传纯协议 `ToolCallingLLMProtocol`，实现跨切面的同构治理。

---

## 2. 目录精简清单与模块去留决策（已落地）

### 2.1 `graphs/` 目录重构去留矩阵
对照原 `graphs/` 目录，演进后的精确处置状态如下：

| 原文件 / 目录 | 演进状态 | 落地去向与工程说明 |
| :--- | :--- | :--- |
| **`persistence_graph.py`** | **已移除** | 拆分为 `graphs/middlewares/context_guard.py`（入口中间件）与 `memory_commit.py`（出口中间件）。 |
| **`governance_graph.py`** | **已移除** | 路由级高危审批迁移为 `graphs/middlewares/route_approval.py`（执行前中间件）；工具级审批收口在执行器工具循环内。 |
| **`knowledge_graph.py`** | **已移除** | **读写分离**：`fast_retrieve` 迁移为 `graphs/middlewares/knowledge_rag.py`；`deep_learn` 及纯领域 ACL 收口至 `components/agents/knowledge_agent.py`。 |
| **`stage_compiler.py`** | **已下沉** | 从主图依赖移除，移至 `graphs/utils/stage_compiler.py`，作为复杂垂直 `DomainAgent` 内部编排多阶段确定性子图的通用工具库。 |
| **`middlewares/`** | **已上线** | 洋葱中间件管线目录，承载所有可横向扩展的图级横切关注点。 |
| **`intent_graph.py`** | **保留（4+1 核心）** | 负责意图识别。 |
| **`routing_graph.py`** | **保留（4+1 核心）** | 负责路由分发。 |
| **`execution_graph.py`** | **保留（4+1 核心）** | 负责多态调度所有 `AgentProtocol`（含同步与流式）。 |
| **`recovery_graph.py`** | **保留（4+1 核心）** | 负责全局异常自愈与降级兜底。 |
| **`master_graph.py`** | **已封版** | 仅保留 4+1 固定拓扑连边与 `entry_middlewares` / `execution_middlewares` 挂载槽。 |

---

## 3. 洋葱模型图中间件管线设计（`graphs/middlewares/`）

### 3.1 目录结构与统一协议
```text
graphs/middlewares/
├── __init__.py          # 导出 GraphMiddlewareProtocol 与 compose_middlewares() 编排器
├── context_guard.py     # [入口切面] 历史消息裁剪与窗口治理
├── knowledge_rag.py     # [执行前切面] 只读背景检索 (fast_retrieve -> state["rag_context"])
├── route_approval.py    # [执行前切面] 路由级高危节点审批拦截 (内置裸露 interrupt)
└── memory_commit.py     # [出口切面] 正常产出有效回复后的记忆持久化沉淀
```

* **统一中间件协议 (`GraphMiddlewareProtocol`)**：
  ```python
  NextNodeFn = Callable[[MasterAgentState], Awaitable[Dict[str, Any]]]

  @runtime_checkable
  class GraphMiddlewareProtocol(Protocol):
      @property
      def middleware_id(self) -> str:
          """中间件唯一标识（用于日志追踪与 failed_stage 标记）"""
          ...

      async def __call__(
          self,
          state: MasterAgentState,
          next_fn: NextNodeFn,
      ) -> Dict[str, Any]:
          """洋葱模型环绕执行：可预处理 state -> 调用 await next_fn(state) -> 后处理合并增量更新"""
          ...
  ```
* **统一异常防火墙（`compose_middlewares`）**：
  * 编排器将中间件列表从外向内折叠包裹核心节点，并在外层统一捕获普通异常映射为 `FailureContext(failed_stage=f"middleware:{mw.middleware_id}")` 交由 `recovery_node` 自愈。
  * **特殊放行铁律**：显式放行 `GraphInterrupt` 异常（`except GraphInterrupt: raise`），严禁拦截 `route_approval` 或底层工具触发的 LangGraph 原生审批中断。

---

## 4. 垂直领域代理与通用执行器治理规范

### 4.1 `KnowledgeAgent` 与纯领域防腐层收口（`components/agents/knowledge_agent.py`）
* 使用 `@AgentPluginCatalog.register_plugin(agent_id="knowledge_agent", plannable=False, default_llm_role="knowledge")` 注册。
* **调度边界修正（`plannable=False`）**：因 `KnowledgeAgent` 绑定特定内部工作区并执行持久化写入，设为 `plannable=False` 仅限用户明确表达学习/入库意图（`knowledge_learn`）时直达路由调度，避免 `LLMPlanner` 在拆解普通外部仓库分析任务时将其误派发给内部引擎。
* **纯领域 ACL**：内部通过 `_to_envelope` 与 `_to_agent_response` 完成 `RouteContext` / `AgentResponse` 与 `PipelineEnvelope` 的双向无损转换，零耦合 `MasterAgentState`。

### 4.2 LLM 网关洋葱切面与多轮工具调用（`ToolCallingLLMProtocol`）
* **全链协议透传铁律**：所有模型能力抽象为纯协议（`StructuredLLMProtocol`、`StreamingLLMProtocol`、`ToolCallingLLMProtocol`）。洋葱链上的每一层中间件（`LocalJsonHealerMiddleware`、`ModelFailoverMiddleware`）均显式继承并实现 `generate_with_tools`，业务层使用 `isinstance(self._llm, ToolCallingLLMProtocol)` 进行强契约检查，严禁使用 `hasattr` 探测底层框架方法。
* **网关本地格式自愈边界**：`LocalJsonHealerMiddleware` 在网关防腐边界直接捕获 `(StructuredOutputError, ValidationError)`，抽取 `raw_output` 或 `err.errors()[*]["input"]` 剥离思考模式（`enable_thinking: true`）前置废话文本，实现 0ms 本地治愈。
* **多轮工具执行循环防呆铁律（`GeneralChatAgent._run_tool_loop`）**：
  1. **剥离 JSON 格式约束**：进入 Function Calling 循环时，System Prompt 严禁附加 `to_prompt_guide()` JSON Schema 格式指令，防止与原生 `tools` 协议冲突导致 `tool_calls` 为空。
  2. **高危审批拦截**：检查工具 `metadata.get("requires_approval")`，命中时触发裸露 `interrupt()` 挂起等待人工确认。
  3. **重复入参熔断**：记录 `(tool_name, sorted_args_json)` 调用签名，检测到连续相同参数的重复调用立即阻断并引导模型收敛总结。

### 4.3 外部集成生态兼容与单点容错（`McpClientManager` & `McpServerConfig`）
* **局部放宽 Schema 校验**：内部核心领域契约保持 `ImmutableSchema`（`extra="forbid"`）实现拼写错误 Fail-Fast；外部接入配置 `McpServerConfig` 局部覆盖 `model_config = ConfigDict(frozen=True, extra="ignore")` 以兼容第三方非标字段，并支持 `headers`、`timeout` 与 `enabled` 开关。
* **启动期单点隔离**：适配 `langchain-mcp-adapters >= 0.1.0` 无上下文管理器 API（`await client.get_tools(server_name=server_id)`）。单个外部 MCP 服务超时或异常时记录错误日志并局部跳过，**严禁向应用启动生命周期抛出致命异常拖垮主服务**。

---

## 5. 演进全景拓扑（Current Production Topology）

```text
START
  │
  ▼  [Entry Middlewares: context_guard ...]
intent_recognition
  │
  ▼
routing
  │
  ▼  [Execution Middlewares: knowledge_rag -> route_approval -> memory_commit ...]
execution  ──(多态调度 AgentProtocol)──┬──▶ GeneralChatAgent   (对话 + MCP/Skill 多轮工具循环)
  │                                    ├──▶ KnowledgeAgent     (主动学习 + 内置纯领域 ACL, plannable=False)
  │                                    ├──▶ ProceduralArtAgent (垂直领域渲染引擎)
  │                                    └──▶ PlanAndSolveAgent  (跨领域 DAG 动态编排)
  ▼
 END   (任意节点或中间件异常 ──▶ recovery_node 自愈闭环)
```

---

## 6. 已完成里程碑与下一步演进路线（Roadmap）

### 已完成基线（Completed Baseline）
* [x] **阶段一（工具调用协议与执行循环闭环）**：完成 `ToolCallingLLMProtocol` 全链透传（Adapter + Failover + JsonHealer）、`GeneralChatAgent` 多轮 Function Calling 循环、`requires_approval` 审批中断及重复调用熔断。
* [x] **阶段二（图中间件化与知识读写分离）**：上线 `graphs/middlewares/` 洋葱管线（`context_guard`、`knowledge_rag`、`route_approval`、`memory_commit`）与 `KnowledgeAgent` 纯领域 ACL。
* [x] **阶段三（4+1 极简内核封版 & 外部扩展集成）**：完成 `master_graph.py` 4+1 封版、`SkillCatalog` 两阶段按需展开、`ScriptToolFactory` 异步沙箱封装及 `McpClientManager` 单点容错接入。

### 下一步待实现事项（Next Step — TODO-4）
* [ ] **内置通用沙箱基础工具集（`BuiltInToolProvider`）**：
  * 许多外部通用 `SKILL.md`（如仓库代码分析、Wiki 笔记生成）仅提供命令行操作规程而不自带独立脚本，需为 `GeneralChatAgent` 补充工作区沙箱受限的 4 个基础原子工具：
    1. `list_dir`（只读目录浏览，自动拦截路径穿越）
    2. `read_file`（只读文件切片读取，防止超大文件撑爆上下文）
    3. `write_file`（受控文件写入，默认挂载 `requires_approval=True` 人工审批）
    4. `run_shell`（受控命令执行，默认挂载 `requires_approval=True` 人工审批）
  * 将 `BuiltInToolProvider` 接入 `AggregatedToolRegistry`，使任意外部 `SKILL.md` 规范无需编写胶水代码即可直接驱动底层文件系统与 CLI 工具完成端到端任务。
