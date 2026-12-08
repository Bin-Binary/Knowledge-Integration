# `infra/deepagent` — 单体 DeepAgent 运行时引擎与可拔插切面体系

## 1. 架构定位与核心设计原则

`infra/deepagent` 是平台对接 `deepagents` 与 `LangGraph` 状态机的**标准智能体运行时底座**。它向上为业务插件（`AgentPlugin`）提供开箱即用的 `DeepAgentWorkerRunner`，向下无缝消费 `infra/llm` 的高可用模型底座（`ResilientChatModel`），并通过声明式中间件注册中心（`DeepAgentMiddlewareRegistry`）统一管控主图与动态派发子智能体（`Subagent`）的运行期切面。

### 核心设计原则
* **配置与运行时解耦**：不可变配置规范（`DeepWorkerSpec`）、懒加载构建工厂（`DeepAgentRuntimeFactory`）与状态执行器（`DeepAgentWorkerRunner`）严格分离，完美契合主容器同步初始化、首次请求异步编译的生命周期。
* **高可用模型零重复嵌套**：通过 `extract_chat_models` 识别并原样透传全局 `ResilientChatModel`，使主智能体及其 `task` 工具动态派发的所有子智能体天然共享全链路三段式恢复能力（输入编码消毒 ➔ 网关 400 重发 ➔ 异构切备）。
* **洋葱切面声明式可拔插**：运行期切面统一收拢至 `infra/deepagent/middlewares/` 子包，通过 `DeepAgentMiddlewareRegistry` 按配置顺序装配，新增切面无需修改工厂或子智能体装配逻辑。
* **契约与环境隔离**：编译期自动加载工作区根目录的 `AGENTS.md` 动态注入环境契约，物理剥离保留工具名冲突，保障多路并发 `Subagent` 的上下文安全与轮次预算可控。

---

## 2. 目录结构

```text
infra/
├── deepagent_runtime.py                # 向后兼容门面（re-export infra.deepagent 核心导出）
├── middlewares/                        # 旧切面路径兼容门面（re-export 至 infra.deepagent.middlewares.*）
└── deepagent/
    ├── README.md                       # 本文档：运行时架构、数据流向、API 签名与切面扩展指南
    ├── __init__.py                     # 统一导出 DeepWorkerSpec / Factory / Runner / extract_chat_models
    ├── spec.py                         # 不可变配置规范 DeepWorkerSpec、保留字常量与模型提取器
    ├── factory.py                      # DeepAgentRuntimeFactory（后端、工具过滤、Skill 装载与图编译）
    ├── runner.py                       # DeepAgentWorkerRunner（懒加载缓存、RouteContext 转换与轨迹提取）
    ├── subagents.py                    # 子智能体环境契约注入、工具继承与中间件管线装配
    └── middlewares/                    # DeepAgent 运行期可拔插切面插件包
        ├── __init__.py                 # 绑定内置切面构建器并触发 @DeepAgentMiddlewareRegistry.register
        ├── registry.py                 # DeepAgentMiddlewareRegistry + MiddlewareBuildContext
        ├── bridge.py                   # [切面 1] DeepAgentGuardMiddleware（入参清洗 + 异常标准化边界）
        ├── telemetry.py                # [切面 2] DeepAgentTelemetryMiddleware（推理心跳与工具耗时遥测）
        ├── context_window.py           # [切面 3] DeepAgentContextWindowMiddleware（滑动折叠 + 轮次硬熔断 + 防早退）
        └── tool_sanitizer.py           # [切面 4] DeepAgentToolSanitizerMiddleware（虚拟路径归一化 + 参数清洗）
```

---

## 3. 分层架构与运行时数据流向图

### 3.1 分层架构图（Architecture Diagram）

```mermaid
flowchart TB
    subgraph Upper ["上层业务插件与主控状态图"]
        Plugin["AgentPlugin<br/>(local_sandbox_agent 等)"]
        Runner["DeepAgentWorkerRunner<br/>(懒加载缓存 / RouteContext 转换 / Step 提取)"]
        Plugin --> Runner
    end

    subgraph RuntimeCore ["运行时编译与子图编排 (infra/deepagent/)"]
        Spec["DeepWorkerSpec & extract_chat_models()<br/>(不可变配置 + 透传 ResilientChatModel)"]
        Factory["DeepAgentRuntimeFactory.build_worker()<br/>(后端创建 / 冲突工具过滤 / Skill 加载)"]
        Subagents["prepare_subagents() & build_worker_middlewares()<br/>(AGENTS.md 契约注入 / Subagent 装配)"]
        Runner --> Spec
        Runner --> Factory
        Factory --> Subagents
    end

    subgraph MiddlewarePlugins ["声明式洋葱切面注册中心 (infra/deepagent/middlewares/)"]
        direction LR
        Reg["DeepAgentMiddlewareRegistry<br/>(MiddlewareBuildContext)"]
        M1["1. guard<br/>(入参消毒 & 异常映射)"]
        M2["2. telemetry<br/>(轮次与工具遥测)"]
        M3["3. context_window<br/>(历史折叠 & 轮次熔断)"]
        M4["4. tool_sanitizer<br/>(虚拟路径归一化)"]
        Reg --> M1 & M2 & M3 & M4
    end

    subgraph ExecutionGraph ["编译后 LangGraph 状态机与底层驱动"]
        MainGraph["DeepAgent 主图"]
        SubGraph["子智能体 (task -> general-purpose 等)"]
        RCM["ResilientChatModel (infra/llm)<br/>(三段式高可用模型底座)"]
        Backend["Workspace Backend<br/>(Virtual FS / Shell Sandbox)"]

        Factory --> MainGraph
        Subagents --> SubGraph
        MainGraph <-->|task 派发| SubGraph
        MainGraph & SubGraph --> RCM
        MainGraph & SubGraph --> Backend
    end

    Subagents <--> MiddlewarePlugins
```

---

### 3.2 单次请求执行与异常恢复数据流向（Data & Recovery Flow）

```mermaid
sequenceDiagram
    autonumber
    participant Caller as 上层调用方
    participant Runner as DeepAgentWorkerRunner
    participant Graph as DeepAgent 编译图
    participant MW as 洋葱中间件链<br/>(guard ➔ telemetry ➔ window ➔ sanitizer)
    participant RCM as ResilientChatModel<br/>(infra/llm)
    participant Tools as 工具 / 子智能体 (task)

    Caller->>Runner: run(RouteContext, thread_id)
    Runner->>Runner: ensure_compiled() (首次懒加载编译并缓存)
    Runner->>Runner: _build_input_messages() (转换历史与 RAG 上下文)
    Runner->>Graph: ainvoke({"messages": input_messages})

    Graph->>MW: abefore_agent() -> guard 清洗最新 HumanMessage
    loop 推理-工具循环 (受 max_rounds 硬熔断保护)
        Graph->>MW: awrap_model_call()
        MW->>MW: telemetry 记录轮次心跳
        MW->>MW: context_window 折叠早期超长 ToolMessage / 检查轮次上限
        MW->>RCM: bind_tools().ainvoke(compacted_messages)
        RCM-->>MW: 返回 AIMessage (内置 400 重发与备模容灾)
        MW->>MW: context_window 检测防早退（若伪终止则注入 nudge 拉回）

        alt 模型发起 tool_calls
            Graph->>MW: awrap_tool_call()
            MW->>MW: tool_sanitizer 归一化路径 (/workspace/a -> /a)
            MW->>Tools: 执行工具或派发子智能体 (task)
            alt 工具 / 子智能体执行成功
                Tools-->>MW: 返回 ToolMessage
            else 抛出异常 (非 GraphInterrupt)
                Tools--xMW: 捕获异常
                MW->>MW: guard 调用 RegistryExceptionMapper 标准化为 DeepAgentExecutionError<br/>(防自引用异常链保护)
                MW--xRunner: 向上冒泡标准化异常
            end
        else 模型输出最终答复
            MW-->>Graph: 结束循环
        end
    end

    Graph-->>Runner: result_state["messages"]
    Runner->>Runner: _extract_steps_and_answer() 提取 AgentStep 轨迹与 final_answer
    Runner-->>Caller: 返回 AgentResponse(status=COMPLETED)
```
---

## 4. 核心模块、类与函数签名详解

### 4.1 配置与模型提取（`infra/deepagent/spec.py`）

#### `DeepWorkerSpec`
不可变 Pydantic 配置模型（`frozen=True`），定义单个 DeepAgent 的全部运行参数：
```python
class DeepWorkerSpec(BaseModel):
    worker_name: str                                            # 工作节点唯一标识
    system_prompt: str                                          # 核心系统提示词
    backend_profile: BackendProfile = "ephemeral"               # 后端模式: "ephemeral" | "workspace" 等
    workspace_root: Optional[str] = None                        # 物理工作区根目录
    allowed_roots: Tuple[str, ...] = ()                         # 额外白名单目录
    extra_path_rules: Tuple[PathAccessRule, ...] = ()           # 自定义路径访问权限规则
    enable_shell: bool = False                                  # 是否开放受控 Shell 执行工具
    shell_timeout_sec: float = 60.0                             # Shell 单命令超时时间
    skills_dirs: Tuple[str, ...] = ()                           # 扩展 Skill 目录列表
    internal_subagents: Tuple[Dict[str, Any], ...] = ()         # 内部子智能体定义列表
    local_interrupt_on: Dict[str, Any] = Field(...)             # 局部人工审批中断工具配置
    enable_telemetry: bool = True                               # 是否开启遥测心跳
    recursion_limit: int = 80                                   # LangGraph 最大递归步数
    enable_in_task_compaction: bool = True                      # 是否开启滑动窗口与轮次硬熔断
    in_task_keep_recent: int = 12                               # 滑动窗口保留的最近完整消息条数
```

#### `extract_chat_models`
```python
def extract_chat_models(llm_client: Any) -> Tuple[BaseChatModel, Optional[BaseChatModel]]:
    """
    提取底层高可用 BaseChatModel：
    - 若传入实例或其适配器内部已是 ResilientChatModel，直接原样透传（零重复包装）；
    - 兼容旧式洋葱中间件链剥离并兜底封装为 ResilientChatModel。
    """
```

---

### 4.2 运行时工厂与执行器（`factory.py` & `runner.py`）

#### `DeepAgentRuntimeFactory.build_worker`
```python
@classmethod
async def build_worker(
    cls,
    spec: DeepWorkerSpec,
    *,
    primary_model: BaseChatModel,
    backup_model: Optional[BaseChatModel] = None,
    tool_registry: Optional[ToolRegistryProtocol] = None,
    skill_catalog: Optional[SkillCatalogProtocol] = None,
    exception_mapper: Optional[RegistryExceptionMapper] = None,
    sanitizer: Optional[InputSanitizationPipeline] = None,
    checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
    extra_tools: Sequence[BaseTool] = (),
) -> CompiledStateGraph[Any, Any, Any, Any]:
```
* **核心装配流程**：创建 `Backend` ➔ 拉取授权工具并剔除 `DEEPAGENTS_RESERVED_TOOL_NAMES` 冲突项 ➔ 解析 `Skill` 目录 ➔ 加载 `AGENTS.md` 环境契约 ➔ 构建主图中间件链（默认 `max_rounds=55`） ➔ 装配子智能体（默认 `max_rounds=8`） ➔ 编译 `CompiledStateGraph`。

#### `DeepAgentWorkerRunner`
```python
class DeepAgentWorkerRunner:
    def __init__(self, spec: DeepWorkerSpec, *, llm_client: Any, ...) -> None: ...
    async def ensure_compiled(self) -> CompiledStateGraph[Any, Any, Any, Any]: ...
    async def run(
        self,
        context: RouteContext,
        *,
        extra_system_blocks: Sequence[str] = (),
        thread_id: Optional[str] = None,
    ) -> AgentResponse: ...
```

---

### 4.3 运行期中间件注册中心（`infra/deepagent/middlewares/`）

```python
class DeepAgentMiddlewareRegistry:
    @classmethod
    def register(cls, name: str) -> Callable[[MiddlewareBuilder], MiddlewareBuilder]:
        """装饰器：显式注册切面构建函数 (MiddlewareBuildContext) -> Optional[AgentMiddleware]"""

    @classmethod
    def build_pipeline(
        cls,
        ctx: MiddlewareBuildContext,
        order: Sequence[str] = DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER,
    ) -> List[AgentMiddleware]:
        """按顺序构建洋葱中间件列表（返回 None 的可选切面会自动跳过）"""
```

#### 内置切面默认管线顺序（`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`）

| 顺序 | 注册名 | 实现类 | 拦截钩子 | 核心职责 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `"guard"` | `DeepAgentGuardMiddleware` | `abefore_agent`<br>`awrap_model_call`<br>`awrap_tool_call` | 清洗入口用户消息；放行 `GraphInterrupt`；将其他异常经 `RegistryExceptionMapper` 映射为不可变 `DeepAgentExecutionError`（内置 `mapped is exc` 自引用防护）。 |
| 2 | `"telemetry"` | `DeepAgentTelemetryMiddleware` | `abefore_agent`<br>`awrap_model_call`<br>`awrap_tool_call` | 统计推理轮次并推送状态心跳，格式化输出工具入参摘要、执行耗时与结果预览。 |
| 3 | `"context_window"` | `DeepAgentContextWindowMiddleware` | `awrap_model_call` | 折叠早期超长 `ToolMessage`；达到 `max_rounds` 时物理剥离 `tools=[]` 强制汇总交卷；拦截伪终止早退并注入 `nudge` 拉回工具循环。 |
| 4 | `"tool_sanitizer"` | `DeepAgentToolSanitizerMiddleware` | `awrap_tool_call` | 将物理路径或重复根目录前缀（如 `/workspace/a`）静默归一化为标准虚拟路径 `/a`；剥离 `execute` 不支持的 `timeout` 参数。 |

---

## 5. 横向扩展指南：如何新增一个运行期切面

新增图运行期横切能力（例如：**工具输出超长截断保护**，防止单次 `read_file` 或 `execute` 吐出数兆文本撑爆内存）只需 **3 个标准步骤**，**无需修改 `factory.py`、`runner.py` 或 `subagents.py`**：

### 步骤 1：在 `infra/deepagent/middlewares/` 下新建独立切面文件
创建 `infra/deepagent/middlewares/output_truncator.py`（建议控制在 50 行以内）：

```python
from __future__ import annotations

from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest

class ToolOutputTruncatorMiddleware(AgentMiddleware):
    """防止单次工具返回超大文本撑爆状态机内存与上下文"""

    def __init__(self, max_chars: int = 16000) -> None:
        super().__init__()
        self._max_chars = max_chars

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        result = await handler(request)
        if isinstance(result, ToolMessage) and isinstance(result.content, str):
            if len(result.content) > self._max_chars:
                truncated = (
                    result.content[: self._max_chars]
                    + f"\n...[输出过长已截断，原始长度 {len(result.content)} 字符]"
                )
                return ToolMessage(
                    content=truncated,
                    tool_call_id=result.tool_call_id,
                    name=getattr(result, "name", None),
                )
        return result
```

### 步骤 2：在 `infra/deepagent/middlewares/__init__.py` 登记构建器
```python
from infra.deepagent.middlewares.output_truncator import ToolOutputTruncatorMiddleware

@DeepAgentMiddlewareRegistry.register("output_truncator")
def _build_output_truncator(ctx: MiddlewareBuildContext) -> AgentMiddleware:
    _ = ctx
    return ToolOutputTruncatorMiddleware(max_chars=16000)
```

### 步骤 3：加入默认管线顺序（`infra/deepagent/middlewares/registry.py`）
```python
DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER: tuple[str, ...] = (
    "guard",
    "telemetry",
    "context_window",
    "tool_sanitizer",
    "output_truncator",   # 新增：主图与所有子智能体自动生效
)
```

> **子智能体局部定制提示**：若某个特定的 `internal_subagent` 需要精简切面，只需在其配置字典中传入 `"middleware_order": ("guard", "telemetry")`，`prepare_subagents()` 会自动按该子集构建其独立切面链。

---

## 6. 装配与使用示例

```python
from infra.deepagent import DeepAgentWorkerRunner, DeepWorkerSpec

spec = DeepWorkerSpec(
    worker_name="local_sandbox_agent",
    system_prompt="你是一个严谨的代码分析与知识库构建智能体...",
    backend_profile="workspace",
    workspace_root="/data/workspace",
    enable_shell=True,
)

# llm_client 可直接传入 HybridLangChainAdapter 或 ResilientChatModel
runner = DeepAgentWorkerRunner(
    spec=spec,
    llm_client=adapters["executor"],
    tool_registry=tool_registry,
    skill_catalog=skill_catalog,
    exception_mapper=exception_mapper,
)

# 首次 run 自动完成懒加载编译并缓存，后续调用零编译开销
response = await runner.run(route_context, thread_id="session_001")
```
