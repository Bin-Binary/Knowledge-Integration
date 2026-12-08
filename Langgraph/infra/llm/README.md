# `infra/llm` — 全系统高可用模型底座与可拔插恢复引擎

## 1. 架构定位与核心设计原则

flowchart TB
    subgraph Consumers ["上层业务与智能体消费者（对容灾完全无感知）"]
        direction LR
        Biz["普通业务节点<br/>(Intent / Planner / RAG)"]
        MainAgent["DeepAgent 主图<br/>(local_sandbox_agent)"]
        SubAgent["动态派发子智能体<br/>(task -> general-purpose)"]
    end

    subgraph AdapterLayer ["协议适配层 (infra/llm/adapters.py)"]
        HybridAdapter["HybridLangChainAdapter<br/>(Structured / Streaming / ToolCalling)"]
    end

    subgraph CoreEngine ["高可用模型底座 (infra/llm/resilient_model.py)"]
        RCM["ResilientChatModel (BaseChatModel)<br/>统一拦截 _agenerate / _astream / bind_tools / with_structured_output"]
        Runnable["_ResilientRunnable<br/>工具调用与结构化输出专用保护壳"]
        RCM --> Runnable
    end

    subgraph PluginSystem ["三段式可拔插策略体系 (infra/llm/strategies/)"]
        direction LR
        S1["阶段1: InputSanitizer<br/>Utf8ControlCharSanitizer"]
        S2["阶段2: OutputProcessor<br/>L1StructuredJsonHealer"]
        S3["阶段3: RecoveryPipeline<br/>400原地重发 ➔ 异构切备"]
        Reg["ModelRecoveryRegistry<br/>(显式注册与顺序装配)"] -.-> S3
    end

    subgraph Drivers ["底层原生模型驱动 (ChatOpenAI / LiteLLM)"]
        direction LR
        Primary["主模型 (Primary)<br/>e.g. Tianzhou-Max / GLM"]
        Backup["备用模型 (Backup)<br/>e.g. DeepSeek-v4-Flash"]
    end

    Biz --> HybridAdapter
    HybridAdapter --> RCM
    MainAgent --> RCM
    SubAgent --> RCM

    RCM <--> PluginSystem
    Runnable <--> PluginSystem

    RCM --> Primary
    RCM -.->|故障无缝接力| Backup

`infra/llm` 是全系统与大模型交互的**唯一底层驱动与容灾底座（Single Source of Truth）**。它向下封装原生 `BaseChatModel`（如 `ChatOpenAI`），向上对外完全透明，使普通业务节点（Intent / Planner / RAG）、`DeepAgent` 主图以及动态派发的 `Subagent` 均能**零入侵共享同一套高可用恢复能力**。

### 核心设计原则
* **单一事实来源（SSOT）**：所有模型相关的消毒、格式自愈、瞬态重发、异构切备统一下沉至此包，彻底消除上层中间件与子图各自重复兜底的“双头蛇”问题。
* **三段式对称可拔插管线**：将一次完整的大模型调用拆解为 **[1. 输入前置清洗] ➔ [2. 输出后置自愈] ➔ [3. 异常驱动恢复]** 三阶段插件管线，新增策略无需修改核心调度代码。
* **契约正交隔离**：模型驱动级恢复协议（`ModelRecoveryStrategyProtocol`，原地抢救并返回模型响应）与图级业务兜底协议（`ExceptionRecoveryProtocol`，返回 `RecoveryOutcome`）物理隔离，避免组件发现污染。
* **可变载荷接力（Payload Mutation）**：恢复上下文 `ModelRecoveryContext` 携带可变的 `messages` 与 `kwargs`，不仅支持原样重发，还支持在重试前动态改写上下文（如截断超长历史、调小 `max_tokens`）并向下接力传递。

---

## 2. 目录结构

```text
infra/
├── adapters.py                     # 向后兼容 re-export 门面（转发至 infra.llm.adapters）
└── llm/
    ├── README.md                   # 本文档：架构设计、API 签名与扩展指南
    ├── __init__.py                 # 统一对外导出入口（底座、适配器、协议、注册表与内置策略）
    ├── protocols.py                # 三大正交策略协议 + 可变载荷恢复上下文 ModelRecoveryContext
    ├── registry.py                 # ModelRecoveryRegistry（装饰器显式登记 + 顺序配置装配）
    ├── resilient_model.py          # 核心管道调度引擎（ResilientChatModel + _ResilientRunnable）
    ├── adapters.py                 # 极简协议适配器（HybridLangChainAdapter / LangChainStructuredAdapter）
    └── strategies/                 # 所有可拔插策略插件的唯一归宿（单文件 ≤ 70 行）
        ├── __init__.py             # 导出内置插件并触发 @ModelRecoveryRegistry.register 注册
        ├── input_sanitizers.py     # [阶段 1] 输入前置清洗：Utf8ControlCharSanitizer
        ├── output_healers.py       # [阶段 2] 输出后置自愈：L1StructuredJsonHealer
        ├── gateway_400_retry.py    # [阶段 3] 异常恢复：TransientGateway400RetryStrategy
        └── backup_failover.py      # [阶段 3] 异常恢复：BackupModelFailoverStrategy
```

---

## 3. 核心调用与异常恢复时序图

```mermaid
flowchart TD
    Start(["上层发起调用<br/>(messages, tools / schema, kwargs)"]) --> Stage1

    subgraph Stage1 ["阶段 1：输入前置清洗管线 (InputSanitizerProtocol)"]
        Sanitize["Utf8ControlCharSanitizer.sanitize()<br/>清洗孤立 UTF-16 代理字符与 \\x00 空字节"]
    end

    Stage1 -->|safe_messages| InvokePrimary["调用主模型 primary_call(safe_messages, kwargs)"]

    InvokePrimary -->|成功返回原始响应| CheckStruct{"是否为结构化输出<br/>(with_structured_output)?"}
    InvokePrimary -->|抛出异常 initial_err| BuildCtx["构建可变恢复上下文<br/>ModelRecoveryContext(messages, kwargs, last_error)"]

    subgraph Stage2 ["阶段 2：输出后置自愈管线 (OutputPostProcessorProtocol)"]
        CheckStruct -->|否 (普通对话 / tool_calls)| ReturnOK(["✅ 返回标准 AIMessage / ChatResult"])
        CheckStruct -->|是| ParseCheck{"原生 JSON / Pydantic<br/>解析是否直接成功?"}
        ParseCheck -->|成功| ReturnOK
        ParseCheck -->|解析失败| L1Heal["L1StructuredJsonHealer<br/>剥离 &lt;think&gt; 与 Markdown 代码块并重新校验"]
        L1Heal -->|自愈成功| ReturnOK
        L1Heal -->|自愈仍失败| RaiseStructErr["抛出 StructuredOutputError"]
    end

    RaiseStructErr --> BuildCtx

    subgraph Stage3 ["阶段 3：异常驱动恢复管线 (ModelRecoveryStrategyProtocol)"]
        BuildCtx --> LoopStart{"遍历已注册策略<br/>(按 DEFAULT_MODEL_RECOVERY_ORDER)"}
        
        LoopStart -->|策略 1: 网关 400 瞬态识别| Check400{"can_handle()?<br/>(400 + Unterminated string 等)"}
        Check400 -->|命中| RetryPrimary["原地重发主模型<br/>primary_call(ctx.messages, ctx.kwargs)"]
        RetryPrimary -->|重发成功| ReturnOK
        RetryPrimary -->|重发仍失败: 更新 ctx.last_error| CheckBackup
        Check400 -->|未命中| CheckBackup

        CheckBackup{"策略 2: 异构备模容灾<br/>can_handle()?<br/>(存在 backup 且异常在白名单)"}
        CheckBackup -->|命中| CallBackup["切换备用模型执行<br/>backup_call(ctx.messages, ctx.kwargs)"]
        CallBackup -->|切备成功| ReturnOK
        CallBackup -->|切备仍失败: 更新 ctx.last_error| NextStrategy{"是否还有后续扩展策略?<br/>(如退避重试 / 载荷裁剪)"}

        CheckBackup -->|未命中| NextStrategy
        NextStrategy -->|有| LoopStart
        NextStrategy -->|无| ThrowFinal(["❌ 抛出最终异常<br/>交由上层 RegistryExceptionMapper 标准化"])
    end
```

---

## 4. 核心模块、类与函数签名详解

### 4.1 协议与上下文（`infra/llm/protocols.py`）

#### `ModelRecoveryContext`
单次模型调用失败时在策略管线间传递的可变上下文：
```python
@dataclass
class ModelRecoveryContext:
    scene: str                                                      # 调用场景: "chat" | "bind_tools" | "structured_output"
    last_error: BaseException                                       # 当前最新的异常（随接力动态更新）
    messages: Any                                                   # 当前请求消息体（策略可直接改写后重发）
    kwargs: Dict[str, Any]                                          # 当前调用参数（策略可动态修改如 max_tokens）
    primary_call: Callable[[Any, Dict[str, Any]], Awaitable[Any]]   # 主模型调用闭包 (messages, kwargs) -> result
    backup_call: Optional[Callable[[Any, Dict[str, Any]], Awaitable[Any]]] = None  # 备用模型调用闭包
    attempt: int = 0                                                # 已经历的恢复接力次数
```

#### 三大策略协议

| 协议名称 | 阶段 | 核心方法签名 | 职责说明 |
| :--- | :--- | :--- | :--- |
| `InputSanitizerProtocol` | 阶段 1 | `def sanitize(self, messages: Any) -> Any` | 在请求发出前对消息体进行编码消毒或结构归一化。 |
| `OutputPostProcessorProtocol` | 阶段 2 | `def wrap_structured_chain(self, chain: Any, schema: Any, *, include_raw: bool = False) -> Any` | 包裹结构化输出链，执行本地解析清洗，失败时抛出 `StructuredOutputError` 触发阶段 3。 |
| `ModelRecoveryStrategyProtocol` | 阶段 3 | `def can_handle(self, ctx: ModelRecoveryContext) -> bool`<br>`async def recover(self, ctx: ModelRecoveryContext) -> Any` | 判断是否接管当前异常；若恢复失败抛出新异常，由调度器更新 `ctx.last_error` 接力给下一策略。 |

---

### 4.2 策略注册中心（`infra/llm/registry.py`）

```python
class ModelRecoveryRegistry:
    @classmethod
    def register(cls, name: str) -> Callable[[Type[ModelRecoveryStrategyProtocol]], Type[ModelRecoveryStrategyProtocol]]:
        """装饰器：将恢复策略类显式注册到全局注册表"""

    @classmethod
    def build_pipeline(
        cls,
        order: Sequence[str] = DEFAULT_MODEL_RECOVERY_ORDER,
    ) -> Tuple[ModelRecoveryStrategyProtocol, ...]:
        """按指定优先级顺序实例化恢复策略元组；遇到未注册名称抛出 KeyError"""
```
* **默认策略执行顺序（`DEFAULT_MODEL_RECOVERY_ORDER`）**：
  1. `"transient_gateway_400_retry"`：优先在主模型原地重发 1 次，零额外切备开销解决内网网关序列化抽风。
  2. `"backup_model_failover"`：原地重试无效或遇到限流/超时/解析失败时，无缝切换至异构备用模型。

---

### 4.3 高可用模型底座（`infra/llm/resilient_model.py`）

```python
class ResilientChatModel(BaseChatModel):
    primary: BaseChatModel
    backup: Optional[BaseChatModel] = None
    input_sanitizers: Tuple[InputSanitizerProtocol, ...] = ...
    output_processors: Tuple[OutputPostProcessorProtocol, ...] = ...
    recovery_strategies: Tuple[ModelRecoveryStrategyProtocol, ...] = ...
```
* **全链路拦截方法**：
  * `bind_tools(tools, **kwargs) -> Runnable`：返回 `_ResilientRunnable`，确保 `DeepAgent` 及其 `Subagent` 的每次工具调用均受三段式管线保护。
  * `with_structured_output(schema, **kwargs) -> Runnable`：自动挂载 `output_processors` 后包裹为 `_ResilientRunnable`。
  * `_agenerate(messages, stop, run_manager, **kwargs) -> ChatResult`：标准异步对话调用入口。
  * `_astream(messages, stop, run_manager, **kwargs) -> AsyncIterator[ChatGenerationChunk]`：流式对话入口（支持**首 Token 吐出前**断流自动切换备用模型）。

---

### 4.4 协议适配器（`infra/llm/adapters.py`）

* `LangChainStructuredAdapter(chat_model, method=None)`：实现 `StructuredLLMProtocol`，提供 `generate_structured(messages, response_schema, **kwargs)`。
* `HybridLangChainAdapter(chat_model, method=None)`：同时实现 `StructuredLLMProtocol`、`StreamingLLMProtocol`（`astream_text`）与 `ToolCallingLLMProtocol`（`generate_with_tools`）。

---

## 5. 横向扩展指南：如何新增一个恢复策略

得益于拔插机制，新增任何模型级恢复能力只需 **3 个标准步骤**，**无需修改 `resilient_model.py` 或任何上层业务代码**：

### 步骤 1：在 `infra/llm/strategies/` 下新建策略文件
例如新增一个针对 `429 RateLimitError` 短退避重发的策略 `infra/llm/strategies/rate_limit_backoff.py`（建议控制在 50 行以内）：

```python
from __future__ import annotations

import asyncio
import logging
from typing import Any

from openai import RateLimitError

from infra.llm.protocols import ModelRecoveryContext
from infra.llm.registry import ModelRecoveryRegistry

logger = logging.getLogger(__name__)


@ModelRecoveryRegistry.register("rate_limit_backoff_retry")
class RateLimitBackoffRetryStrategy:
    """遇到 429 限流时短退避等待后在主模型重发一次，仍限流再交由下游切备"""

    def __init__(self, delay_seconds: float = 1.5) -> None:
        self._delay = delay_seconds

    @property
    def name(self) -> str:
        return "rate_limit_backoff_retry"

    def can_handle(self, ctx: ModelRecoveryContext) -> bool:
        return isinstance(ctx.last_error, RateLimitError) and ctx.attempt == 0

    async def recover(self, ctx: ModelRecoveryContext) -> Any:
        logger.warning(
            "[Resilience:%s] 触发 429 限流，退避 %.1fs 后尝试主模型重发...",
            ctx.scene,
            self._delay,
        )
        await asyncio.sleep(self._delay)
        return await ctx.primary_call(ctx.messages, ctx.kwargs)
```

> **进阶提示（载荷改写示例）**：若需实现“上下文超长自动裁剪重发”，只需在 `recover()` 中修改 `ctx.messages = ctx.messages[-6:]`，再执行 `return await ctx.primary_call(ctx.messages, ctx.kwargs)` 即可；若重发仍失败，后续策略会自动使用裁剪后的 `ctx.messages` 切换备用模型。

### 步骤 2：导出并触发注册（`infra/llm/strategies/__init__.py`）
在 `infra/llm/strategies/__init__.py` 中导入新策略类，确保模块加载时执行 `@ModelRecoveryRegistry.register`：

```python
from infra.llm.strategies.rate_limit_backoff import RateLimitBackoffRetryStrategy
```

### 步骤 3：编排进策略管线顺序（`infra/llm/registry.py`）
将新策略名称按期望的优先级加入 `DEFAULT_MODEL_RECOVERY_ORDER`（或在装配 `ResilientChatModel` 时按角色传入自定义 `recovery_strategies`）：

```python
DEFAULT_MODEL_RECOVERY_ORDER: Tuple[str, ...] = (
    "transient_gateway_400_retry",
    "rate_limit_backoff_retry",   # 新增：先短退避重试主模型，失败后再切备
    "backup_model_failover",
)
```

---

## 6. 装配与使用示例

### 全局装配（`app/llm_factory.py`）
```python
from infra.llm import HybridLangChainAdapter, ResilientChatModel

resilient_model = ResilientChatModel(
    primary=primary_chat_model,
    backup=backup_chat_model,
)
adapter = HybridLangChainAdapter(chat_model=resilient_model)
```

### 特定角色定制专属策略管线
```python
from infra.llm import ModelRecoveryRegistry, ResilientChatModel

# 例如：对高延迟规划器跳过 429 等待，遇到异常直接秒切备用模型
fast_failover_model = ResilientChatModel(
    primary=planner_primary,
    backup=planner_backup,
    recovery_strategies=ModelRecoveryRegistry.build_pipeline(
        order=("transient_gateway_400_retry", "backup_model_failover")
    ),
)
```
