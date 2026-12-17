# 外部扩展集成规范（Skills & MCP Integration SPEC）

## 1. 架构目标与核心原则
在现有 `LangGraph Multi-Agent Platform` 中集成外部扩展能力（兼容业界标准 `mcpServers` 与 `SKILL.md` 规范）：
* **严格物理与逻辑隔离**：
  * 外部配置与扩展文件完全外置于独立目录 `integrationagent/`。
  * `infra/` 目录下将 `skills`（无状态文件/脚本）与 `mcp`（有状态协议连接池）物理隔离。
  * `components/` 业务层**不新建** `skills` 或 `mcp` 目录，仅通过 `protocols/` 抽象接口在现有组件中消费。
* **控制权收口**：
  * **路由权归主图**：`intent` 与 `routing` 节点严格按现有 `route_catalog.json` 执行，禁止外部 `SKILL.md` 反向抢占路由。
  * **编排权归 Planner**：外部 `SKILL.md` 仅注入计划节点（`components/planning/`），命中规范则由 Planner 转译为结构化 `TODO List`，未命中则由 LLM 自主规划；执行节点（`Executor`）仅作为无状态工具执行器按步骤执行，不接触 `SKILL.md` 全文。

---

## 2. 物理目录与配置文件契约

### 2.1 外部扩展目录结构 (`integrationagent/`)
```text
integrationagent/                 # 位于项目根目录或配置指定的外部扩展目录
├── integrationagent.json         # 统一扩展清单（标准 mcpServers + 权限隔离策略）
└── skills/                       # 纯净技能目录（直接存放符合 Agent Skills 规范的子目录）
    └── <skill-name>/             # 目录名须与 SKILL.md frontmatter 中的 name 一致
        ├── SKILL.md              # 必需：包含 YAML frontmatter (name, description) 与指令正文
        ├── scripts/              # 可选：受控可执行脚本（如 .mjs / .py）
        └── references/           # 可选：参考模板与文档
```

### 2.2 `integrationagent/integrationagent.json` 结构与类型规范
```jsonc
{
  // [可选] 业界标准 MCP 服务声明字典，键名为全局唯一的 <server-id>
  "mcpServers": {
    "<server-id: string>": {
      // stdio 传输模式必填字段：
      "command": "<executable: string>",
      "args": ["<arg1: string>", "<arg2: string>"],
      "env": {
        "<ENV_KEY: string>": "<ENV_VALUE: string>"
      },
      // sse / streamable_http 传输模式可选替代字段：
      "transport": "<'stdio' | 'sse' | 'streamable_http'>",
      "url": "<endpoint_url: string>"
    }
  },
  // [必需] 外部 Skill 扫描与权限隔离配置
  "skills": {
    // 扫描根目录列表，支持相对路径（相对于 integrationagent.json 所在目录解析）或绝对路径
    "dirs": ["<relative_or_absolute_dir_path: string>"],
    // 全局可见技能白名单（所有执行节点默认继承，建议仅放只读/通用规范类技能）
    "global": ["<skill-name: string>"],
    // 执行节点专属技能白名单，键名为 route_catalog.json 中定义的 <target_node>
    "agents": {
      "<target_node: string>": ["<skill-name: string>"]
    }
  },
  // [可选] MCP 服务权限隔离配置（不在此处绑定的 mcpServers 默认不向任何节点暴露）
  "mcpBindings": {
    // 全局可见 MCP 服务 ID 列表
    "global": ["<server-id: string>"],
    // 执行节点专属 MCP 服务 ID 列表，键名为 <target_node>
    "agents": {
      "<target_node: string>": ["<server-id: string>"]
    }
  }
}
```
* **权限隔离计算契约**：
  * 任一 `<target_node>` 有效技能集 = `set(skills.global) | set(skills.agents.get(target_node, []))`
  * 任一 `<target_node>` 有效 MCP 服务集 = `set(mcpBindings.global) | set(mcpBindings.agents.get(target_node, []))`

### 2.3 主工程配置文件变更 (`config/agent_settings.json`)
仅新增一个外部扩展配置路径指针（不硬编码内部细节）：
```jsonc
{
  "integration": {
    "enabled": "<boolean>",
    "config_path": "<path_to_integrationagent.json: string>",
    "node_executable": "<node_binary_path_or_command: string>"
  }
}
```

---

## 3. 代码分层与模块生成清单

请严格按照以下目录边界生成代码：

### 3.1 `schemas/integration.py`（不可变数据模型）
使用 Pydantic v2 `ConfigDict(frozen=True)` 定义：
* `McpServerConfig`: 兼容 `command`, `args`, `env`, `url`, `transport` 字段。
* `SkillIsolationConfig`: `dirs: list[str]`, `global_skills: list[str]` (alias `"global"`), `agents: dict[str, list[str]]`。
* `McpBindingConfig`: `global_mcps: list[str]` (alias `"global"`), `agents: dict[str, list[str]]`。
* `IntegrationManifest`: 映射 `integrationagent.json` 根节点。
* `SkillMetadata`: `name: str`, `description: str`, `skill_dir: Path`, `markdown_path: Path`, `has_scripts: bool`。

### 3.2 `protocols/integration.py`（DIP 协议接口层）
定义 `@runtime_checkable` 的 `Protocol` 接口，隔离底层实现：
```python
from typing import Protocol, runtime_checkable
from langchain_core.tools import BaseTool
from schemas.integration import SkillMetadata

@runtime_checkable
class SkillCatalogProtocol(Protocol):
    def list_skills_for_agent(self, agent_name: str) -> list[SkillMetadata]:
        """仅返回该 Agent 有权访问的 Skill 元数据（name + description）"""
        ...

    def get_skill_instruction(self, agent_name: str, skill_name: str) -> str:
        """校验权限后返回 SKILL.md 正文（剥离 Frontmatter）；无权限抛出 AgentBusinessError"""
        ...

@runtime_checkable
class ToolRegistryProtocol(Protocol):
    async def get_tools_for_agent(self, agent_name: str) -> list[BaseTool]:
        """聚合该 Agent 有权访问的 MCP Tools 与受控 Skill 脚本执行 Tools"""
        ...
```

### 3.3 `infra/skills/`（基础设施层 - 无状态文件与受控脚本）
* **`infra/skills/catalog_loader.py`**：
  * 实现 `SkillCatalogProtocol`。
  * 启动时解析 `integrationagent.json` 中的相对路径（基于 `integrationagent.json` 所在父目录解析 `skills.dirs`）。
  * 遍历扫描 `<dir>/*/SKILL.md`，解析顶部 `---` 包裹的 YAML Frontmatter 提取 `name` 与 `description`。
* **`infra/skills/script_tool_factory.py`**：
  * 将授权技能目录下 `scripts/` 中的可执行脚本封装为安全的 LangChain `StructuredTool`。
  * **安全红线**：
    1. 禁止暴露通用任意命令 `bash` 工具。
    2. 强制拦截路径穿越（`..`），并将知识库默认路径参数锁定为 `{settings.internal_knowledge.vault_root}/release/code-kb`。
    3. 涉及写入/修改文件操作的脚本调用，标记元数据 `requires_approval=True` 供主图 `[approval_gate]` 拦截。

### 3.4 `infra/mcp/`（基础设施层 - 有状态连接池）
* **`infra/mcp/client_manager.py`**：
  * 基于 `langchain-mcp-adapters` 的 `MultiServerMCPClient` 封装。
  * 生命周期管理：提供 `startup()` 与 `shutdown()` 异步方法，挂载至 FastAPI `lifespan`。
  * 按 `mcpBindings` 过滤并返回指定 Server 暴露的 `list[BaseTool]`，发生连接异常时封装为 `AgentBusinessError` 交由 `recovery_node` 处理。

### 3.5 `app/container.py`（组装根）
* 在依赖注入容器中初始化 `SkillCatalog` 与 `McpClientManager`。
* 实现聚合的 `ToolRegistry`（合并指定 Agent 的 MCP Tools 与受控 Skill Tools）。
* 将 `SkillCatalogProtocol` 注入 `components/planning/`；将 `ToolRegistryProtocol` 注入 `components/agents/`。

---

## 4. 运行时消费与提示词约束规范

### 4.1 计划节点 (`components/planning/`) 消费逻辑
当 `Planner` 为某 `target_node` 生成执行计划时：
1. **元数据注入**：调用 `skill_catalog.list_skills_for_agent(target_node)`，将可用技能的 `[name]: [description]` 列表注入规划 Prompt。
2. **两阶段按需展开**：
   * 若任务匹配某技能描述，调用 `skill_catalog.get_skill_instruction(target_node, skill_name)` 获取完整规范。
   * **指令降级包裹（防状态机冲突）**：注入规划器时必须包裹如下最高优先级系统约束：
     ```text
     [SYSTEM OVERRIDE] 以下外部技能手册仅用于指导【任务步骤拆解】、【脚本参数规范】与【目标文件格式】。
     禁止在任务描述中生成“暂停等待人工输入”或“自行接管路由”的指令；所有步骤必须转化为标准 DAG TODO 项交由执行器顺序执行。
     ```
   * Planner 输出结构化 `TODO List`（每项包含 `step_id`, `goal`, `suggested_tool`, `expected_output_path`）。
   * 若未命中任何技能，回退至默认通用 LLM 规划逻辑。

### 4.2 执行节点 (`components/agents/` & `graphs/execution_graph.py`) 消费逻辑
1. 执行器启动单步执行前，调用 `await tool_registry.get_tools_for_agent(target_node)` 并执行 `llm.bind_tools(tools)`。
2. 执行器**不接收** `SKILL.md` 原始全文，仅接收当前单条 `TODO` 指令及上下文状态，调用绑定好的受控 Tool 完成动作。

---

## 5. 编码验收标准（Definition of Done）
1. **零跨层依赖**：`components/` 和 `graphs/` 中不得出现直接读取 `integrationagent.json` 或直接导入 `infra.skills` / `infra.mcp` 的代码，必须全部面向 `protocols.integration` 编程。
2. **严格隔离测试**：编写单元测试验证无授权的 `<target_node>` 无法获取专属技能与专属 MCP 工具（越权访问必须抛出 `AgentBusinessError`）。
3. **热插拔验证**：向 `integrationagent/skills/` 放入新 `SKILL.md` 文件夹并更新 `integrationagent.json` 后，重启服务无需修改任何 `.py` 文件即可被 Planner 识别并规划执行。

---

## 6. 设计字段说明与工程歧义消除

为避免代码生成时产生理解偏差或与现有系统模型冲突，特作如下边界说明：

### 6.1 `node_executable` 字段说明
* **用途**：指定用于拉起外部 Skill 内置 `.mjs` / `.js` 脚本（如 `okl.mjs`）的 Node.js 解释器二进制路径或命令名（例如 `"node"`、`"D:\\nodejs\\node.exe"` 或 `"/usr/local/bin/node"`）。
* **工程考量**：
  1. 解决 Windows 服务、Docker 容器或守护进程环境下系统 `PATH` 缺失 Node 路径导致的 `FileNotFoundError`。
  2. 支持多版本 Node 隔离（指向满足 ESM 规范的特定高版本 Node），且启动时可在 `container.py` 通过 `shutil.which` 做环境健康检查。
  3. 若 Skill 内置脚本为 `.py`，直接复用当前运行环境 `sys.executable`，无需额外配置解释器字段。

### 6.2 “禁止暴露通用任意命令 `bash` 工具”的边界
* **消除歧义**：**并非禁止执行 Skill 自带的 `.sh` / `.mjs` / `.py` 脚本**，而是禁止向 LLM 暴露可传入任意自由字符串命令的通用 `execute_shell(command: str)` 工具。
* **正确实现**：`script_tool_factory.py` 必须为白名单脚本生成**强类型参数约束的专用 `StructuredTool`**（限定可选子命令与合法参数列表），底层使用 `subprocess.run([executable, abs_script_path, *validated_args], shell=False)` 隔离执行，防止命令注入。

### 6.3 `requires_approval` 的定义与消费位置
* **无需在 JSON 配置中冗余声明**：该标识不在 `integrationagent.json` 中配置，而是直接写入 LangChain `BaseTool` 实例的原生 `metadata` 字典中。
* **定义位置**：在 `infra/skills/script_tool_factory.py` 封装具有文件写入/修改副作用的脚本工具（或 `infra/mcp/client_manager.py` 识别高危写操作 MCP Tool）时，构造工具传入 `metadata={"requires_approval": True}`。
* **消费位置**：在主图 `[approval_gate]`（`graphs/governance_graph.py`）或工具调用拦截器中检查 `tool.metadata.get("requires_approval", False)`；若为 `True`，触发 LangGraph `interrupt()` 挂起并向前端推送 `approval_required` SSE 事件，待人工确认后放行。

### 6.4 `TODO List` 与现有 `AgentStep` 不可变模型的衔接关系
* **零冲突说明**：`TODO List` 属于**事前规划蓝图**，`AgentStep` 属于**事中/事后执行轨迹**，二者处于不同生命周期阶段，严格保持现有 `AgentStep` 不可变契约不变：
  * **现有执行轨迹模型（保持不动）**：
    ```python
    class AgentStep(ImmutableSchema):
        """记录 ReAct / Plan-Solve 架构中的单步推理轨迹"""
        step_index: int = Field(..., ge=1)
        thought: Optional[str] = None
        action: Optional[str] = None
        action_input: Optional[Dict[str, Any]] = None
        observation: Optional[str] = None
    ```
  * **规划输出模型（`components/planning/` 新增）**：建议在规划模块中定义 `PlanTodoItem(ImmutableSchema)`，使用统一的 `step_index: int = Field(..., ge=1)` 序号（对应规范 4.1 中的步骤标识），配合 `goal: str`、`suggested_tool: Optional[str]`、`expected_output_path: Optional[str]`。
  * **运行时映射**：`Planner` 产出 `list[PlanTodoItem]`；`Executor` 逐条消费第 `i` 个 `PlanTodoItem` 执行工具调用后，生成对应 `step_index=i` 的 `AgentStep` 实例追加至状态轨迹中。
