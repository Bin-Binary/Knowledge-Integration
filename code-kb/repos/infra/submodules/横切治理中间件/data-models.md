---
title: infra 横切治理中间件 数据模型
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - infra/deepagent/middlewares/registry.py:DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry
  - infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError
  - infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
  - infra/deepagent/middlewares/tool_sanitizer.py:_VIRTUAL_FS_TOOLS
  - infra/deepagent/middlewares/context_window.py:_PREMATURE_MARKERS
confidence: high
status: active
---

# infra 数据模型
> 本子模块只有三类核心对象：注册中心（可变类级字典）、构建上下文（frozen 值对象）、标准化异常载体；其余为字面量常量集合。

## 管理对象

### 管理对象说明
按「数据生命周期」切分：注册表是进程级单例状态；构建上下文是每次装配的不可变输入；异常载体是跨中间件边界流动的失败事实。三者不共享可变状态，故不合并（低置信度：无设计文档确认此划分）。

### 管理对象
| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| 中间件注册中心 `DeepAgentMiddlewareRegistry` | 类级 `_BUILDERS: Dict[str, MiddlewareBuilder]`，进程内全局单例，保存环节名到工厂的映射 | `_BUILDERS`（唯一，类属性）；默认顺序常量 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER = ("guard","telemetry","context_window","tool_sanitizer")` | `register(name)` 装饰器登记/覆盖；`build_pipeline(ctx, order)` 按序实例化返回链 |
| 构建上下文 `MiddlewareBuildContext` | `@dataclass(frozen=True)`，一次装配所需的全部只读输入 | `scoped_name`（作用域名，用于日志前缀）；`spec: DeepWorkerSpec`（特性开关来源）；`effective_ws: Optional[str]`（虚拟根物理路径）；`sanitizer`；`exception_mapper`；`max_rounds` | 无方法，只能整体重建（frozen）；下传给四个 builder |
| 标准化异常 `DeepAgentExecutionError` | `AgentBusinessError` 子类，携带不可变 `FailureContext` | `failure_context`；由 `FailureContext` 派生的 `error_code=category`、`message=error_message`、`raw_output`、`user_friendly_hint`（取 metadata 的 `user_friendly_hint`）、`metadata`（浅拷贝） | `map_deepagent_exception()` 工厂：已是本类型则原样返回，否则调 `mapper(exc, trace_id=get_current_trace_id(), failed_stage=worker_name, ...)` |
| 虚拟文件系统工具白名单 `_VIRTUAL_FS_TOOLS` | `frozenset[str]`，`ls/glob/grep/read_file/write_file/edit_file/delete` | 常量，不可变 | 用于判定是否对 `path`/`file_path` 做虚拟路径归一 |
| 伪终止标记集 `_PREMATURE_MARKERS` | `tuple[str, ...]`，如「接下来我将」「并行启动」「未完成」等 | 常量 | 内容命中即判为早退 |

### 管理对象关系图
```mermaid
classDiagram
    class DeepAgentMiddlewareRegistry {
        -Dict~str,MiddlewareBuilder~ _BUILDERS$
        +register(name)
        +build_pipeline(ctx, order)
    }
    class MiddlewareBuildContext {
        +str scoped_name
        +DeepWorkerSpec spec
        +Optional~str~ effective_ws
        +InputSanitizationPipeline sanitizer
        +RegistryExceptionMapper exception_mapper
        +Optional~int~ max_rounds
    }
    class MiddlewareBuilder {
        <<interface>>
        +__call__(ctx) Optional~AgentMiddleware~
    }
    class AgentMiddleware {
        +abefore_agent()
        +awrap_model_call()
        +awrap_tool_call()
    }
    class DeepAgentExecutionError {
        +FailureContext failure_context
    }
    class FailureContext {
        +str category
        +str error_message
        +str raw_output
        +dict metadata
    }
    DeepAgentMiddlewareRegistry o-- MiddlewareBuilder : 注册
    MiddlewareBuilder ..> MiddlewareBuildContext : 消费
    MiddlewareBuilder ..> AgentMiddleware : 产出
    AgentMiddleware ..> DeepAgentExecutionError : guard 抛出
    DeepAgentExecutionError --> FailureContext : 组合
```

### 关键不变式
- `build_pipeline` 输出顺序严格等于传入 `order` 中成功构建的子序列；`None` 结果不占位。
- `DeepAgentMiddlewareRegistry._BUILDERS` 为类级共享可变字典，同名注册覆盖旧 builder，无去重与告警。
- `MiddlewareBuildContext` 构造后不可变，中间件无法在运行期回写配置。
- `DeepAgentExecutionError` 不可变：`FailureContext` 与派生 metadata 一旦构造即固定，异常链用 `raise mapped from exc` 保留原始因。

相关：[[repos/infra/submodules/横切治理中间件/overview]]、[[repos/infra/flows/异常映射与失败上下文/主干流程]]。
