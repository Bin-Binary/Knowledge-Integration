---
title: 模型适配器
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
confidence: medium
status: active
sources:
  - sources/infra/adapters.py
  - sources/infra/llm/
  - sources/infra/__init__.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
---

# infra / 模型适配器 子模块概览
> 把「不同 provider 的 chat / embedding 客户端」抹平成统一构造入口的一层薄适配。
> 上层运行时工厂与韧性包装只面向统一接口，不直接触碰各 provider SDK。
> 它是装配置链上「模型声明 → 可调用实例」的唯一收口点。

## 模块定义
模型适配器负责把 `DeepWorkerSpec` 中声明的模型配置（provider、model 名、超时、凭据来源等）转换为可直接调用的 LangChain chat / embedding 实例，并把 provider 差异（构造函数差异、认证方式差异、参数命名差异）收敛在本单元内，避免扩散到 `deepagent`、`middlewares`、`vector` 等上层能力域。

## 子模块上下文
所属仓：[[repos/infra/overview]]。在仓级「模块职责与组织」中，本单元位于**门面层与能力域层之间**：门面 `__init__.py` 导出构造能力，能力域（运行时工厂、韧性包装、向量检索）通过它取得模型对象。

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 模型适配器"]
    Runtime["运行时工厂与执行器<br/>deepagent/factory.py"] -->|use| Self
    Resilient["韧性聊天模型包装<br/>deepagent/spec.py"] -->|use| Self
    Failover["模型灾备切换中间件<br/>deepagent/middlewares/"] -->|use| Self
    Self -->|产出 chat/embedding 实例| Vector["向量存储与质量评估<br/>vector/"]
```

## 模块职责与组织
本子模块为**最小职责单元**，内部不再拆分：`adapters.py` 为扁平模块，`llm/` 承载具体 provider 侧适配细节。

| 单元 | 职责 |
|---|---|
| `adapters.py` | 统一构造入口（对上层唯一可见面） |
| `llm/` | provider 侧参数拼装与客户端实例化细节 |

## 名词解释
- **适配器（adapter）**：把多种第三方模型客户端的构造与调用差异转成统一签名的中间层，本身不承载业务逻辑。
- **韧性包装（resilient wrapper）**：在适配器产出的模型实例外再包一层，加入重试/降级能力的装饰者。
- **DeepWorkerSpec**：`infra` 运行时装配的冻结（frozen）配置规范对象，模型声明是其中一项。

## 职责边界
**负责：**
- 依据模型声明构造 chat / embedding 实例（置信度：中，构造入口的具体签名待 deep-dive 核对）
- 收敛 provider 侧的参数与凭据差异
- 向上层暴露稳定、与 provider 无关的模型对象

**不负责：**
- 失败重试、主备切换、伪终止续推（由 [[repos/infra/submodules/模型灾备切换中间件/overview]] 与 [[repos/infra/submodules/韧性聊天模型包装/overview]] 负责，置信度：中）
- 输入消息清洗与 JSON 修复（由 [[repos/infra/submodules/输入清洗与JSON修复管道/overview]] 负责，置信度：中）
- 异常到业务错误的规范化映射（由仓库级 `exceptions.py` / `registry_exception_mapper.py` 负责，置信度：中）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langchain-core` 等模型基类契约 | chat / embedding 抽象基类与消息类型 | [[repos/infra/api-depend]] |
| 各 provider SDK / OpenAI 兼容端点 | 实际网络调用与鉴权 | [[repos/infra/api-depend]] |
| 环境变量 / 凭据注入 | 凭据来源解析 | [[repos/infra/api-depend]] |

## 相关流程
- [[repos/infra/flows/请求执行流/主干流程]]（模型实例在装配阶段产出、在执行阶段被调用）
