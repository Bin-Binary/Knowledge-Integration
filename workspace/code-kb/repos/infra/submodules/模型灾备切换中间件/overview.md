---
title: 模型灾备切换中间件
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
confidence: medium
status: active
depends-on:
  - infra/模型适配器
  - infra/韧性聊天模型包装
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
---

# infra / 模型灾备切换中间件 子模块概览
> 主模型调用遇到**瞬态 400 类可原地重发错误**时先原地重发，仍失败才切到备用模型，保证一次用户请求不因单 provider 抖动而整体失败。
> 它是「模型容灾与异常标准化流」的核心决策点，也是中间件洋葱里唯一有权更换模型实例的一层。
> 切换是**请求内**行为，不改变装配期确定的模型配置。

## 模块定义
模型灾备切换中间件负责在一次 LLM 调用失败时执行分级处置：瞬态错误原地重发 → 仍失败则切换到备份模型 → 备份也失败则把异常交给仓库级异常映射层标准化，避免把 provider 原始错误直接抛给上层业务。

## 子模块上下文
所属仓：[[repos/infra/overview]]；在仓级架构中位于**能力域层 `deepagent/middlewares/`**，作为中间件链的一环挂载在运行时装配结果上。

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 模型灾备切换中间件"]
    Adapt["模型适配器"] -->|提供主/备模型实例| Self
    Self -->|包裹调用| Resilient["韧性聊天模型包装"]
    Exception["统一异常与声明式映射<br/>exceptions.py / registry_exception_mapper.py"] -.->|最终失败时接管| Self
    Self -->|装配期挂载| Factory["运行时工厂与执行器"]
```

## 模块职责与组织
本子模块为**最小职责单元**（单文件中间件），内部按处置阶段划分：

```mermaid
graph LR
    A["捕获调用异常"] --> B{"是否瞬态可原地重发"}
    B -->|是| C["原地重发（有限次数）"]
    B -->|否| D{"是否配置备用模型"}
    C --> E["重发仍失败"]
    E --> D
    D -->|是| F["切换到备用模型重试"]
    D -->|否| G["上交异常映射层"]
    F -->|仍失败| G
```

## 名词解释
- **瞬态 400 类错误**：provider 返回的、语义上可重发（如请求体被判非法但内容无害、临时性参数不兼容）的错误；与永久性鉴权/配额错误相对。
- **灾备切换（failover）**：主模型不可用时改由备用模型完成同一请求，属请求内降级。
- **中间件洋葱**：`create_deep_agent()` 组装的环绕式调用链，每层可在调用前后介入。

## 职责边界
**负责：**
- 判定错误是否属瞬态可原地重发，并执行有限次原地重发
- 在主模型失败后切换到备用模型并重放同一请求（置信度：中）
- 把最终失败转交给仓库级异常映射层

**不负责：**
- 模型实例的构造（由 [[repos/infra/submodules/模型适配器/overview]] 负责，置信度：中）
- 重试预算/滑窗等通用韧性策略（由 [[repos/infra/submodules/韧性聊天模型包装/overview]] 承担，置信度：低，两者职责分界待 deep-dive 核对）
- 工具调用级 JSON 修复（由 [[repos/infra/submodules/JSON容错修复中间件/overview]] 负责）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| provider 侧 HTTP 状态与错误体 | 判定瞬态/永久性 | [[repos/infra/api-depend]] |
| `exceptions.py` / `registry_exception_mapper.py` | 异常标准化 | [[repos/infra/api-depend]] |
| LangGraph 中断语义（`GraphInterrupt`） | 中断必须严格透传、不被本层吞掉 | [[repos/infra/api-depend]] |

## 相关流程
- [[repos/infra/flows/模型容灾与异常标准化流/主干流程]]
- [[repos/infra/flows/请求执行流/主干流程]]
