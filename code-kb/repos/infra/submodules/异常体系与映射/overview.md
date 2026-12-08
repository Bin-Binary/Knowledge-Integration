---
title: 异常体系与映射
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError()
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
  - sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - sources/infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
confidence: high
status: active
depends-on: []
---

# infra / 异常体系与映射 子模块概览
> 本子模块是 infra 全仓的「异常归一化中枢」：把散落在业务层、LLM 适配层、HTTP 网关层的任意异常统一收敛为结构化业务异常 `AgentBusinessError` 与不可变失败上下文 `FailureContext`，供上层恢复策略判定与重试。
> 输入=任意 `Exception`；输出=带点分 `error_code`、用户友好提示、脱敏元数据的 `FailureContext` 或 `DeepAgentExecutionError`。
> 边界=只做分类与载荷搬运，不做重试决策、不做用户文案渲染。

## 模块定义
异常体系与映射负责定义 infra 的业务异常基类族、声明式异常映射规格表、可注册的映射器，以及在 DeepAgent 运行时中间件中把异常统一收口为失败上下文。

## 子模块上下文
所属仓：[[repos/infra/overview]]，在仓级「模块职责与组织」中对应「可靠性/失败治理」节点。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: 异常体系与映射"]
    Self -->|产出 FailureContext| Recovery["兄弟子模块: 恢复策略/协议"]
    Self -->|读取 trace_id| Obs["兄弟子模块: 可观测性"]
    Self -->|清洗提示词| San["兄弟子模块: 输入清洗管道"]
    Self -->|被中间件调用| DA["兄弟子模块: DeepAgent 中间件"]
```
与恢复策略子模块通过 `ClassifiableErrorProtocol`（`error_code`/`user_friendly_hint`/`to_failure_metadata`）形成协议级协作：本模块是生产方，恢复策略是消费方。（低置信度，依据协议 import 方向推断）

## 模块职责与组织
```mermaid
graph TD
    A["业务异常基类族 exceptions.py: 点分码+友好的提示+业务元数据"] --> B["映射规格 specs.py: 声明式 exc_types→error_code"]
    B --> C["映射器 registry_exception_mapper.py: 异常链遍历/脱敏/截断/上下文构造"]
    C --> D["运行时收口 bridge.py: 中间件边界+幂等包装"]
```

## 名词解释
- ClassifiableErrorProtocol：可分类错误协议，要求 `error_code`、`user_friendly_hint`、`to_failure_metadata()` 三个成员；本仓用鸭子类型自然满足，无需显式继承。
- FailureContext：失败上下文不可变载体，包含 trace_id、failed_stage、category、error_message、raw_output、metadata 等字段（定义在 schemas/recovery）。
- error_code：点分分类码（如 `model.rate_limited`），直接充当 FailureContext.category。
- Spec：声明式映射规格，一条记录绑定一组异常类型与其错误码、文案模板、元数据提取器。

## 职责边界
**负责：**
- 业务异常基类与子类错误码定义；声明式映射规格表的优先级排序；异常链遍历与自描述协议直通；敏感信息脱敏与日志截断；FailureContext 构造。

**不负责：**
- 重试次数/澄清反问等恢复动作执行（由恢复策略负责，置信度：中）
- 用户界面文案最终渲染（由上层编排负责，置信度：中）
- trace_id 生成与上报（由可观测性模块负责，置信度：高）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| openai / httpx / pydantic / langchain | 具体第三方异常类型作为映射键 | [[repos/infra/api-depend]] |
| langgraph Interrupt | 按类名识别并从边界放行 | [[repos/infra/api-depend]] |
| schemas.recovery | FailureContext 数据契约 | [[repos/infra/submodules/异常体系与映射/overview]] |

## 相关流程
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]
- [[repos/infra/submodules/异常体系与映射/state-transition]]

## 相关页面

- [[repos/infra/submodules/异常体系与映射/api-both]]
- [[repos/infra/submodules/异常体系与映射/feature-coupling]]
- [[repos/infra/submodules/异常体系与映射/constrains]]
- [[repos/infra/submodules/异常体系与映射/data-models]]
- 依赖方：[[repos/infra/submodules/受控执行后端/overview]]
- 依赖方：[[repos/infra/submodules/横切治理中间件/overview]]
