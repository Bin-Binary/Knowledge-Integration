---
title: 韧性聊天模型包装
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
confidence: medium
status: active
depends-on:
  - infra/模型适配器
sources:
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/adapters.py
---

# infra / 韧性聊天模型包装 子模块概览
> `deepagent/spec.py` 中的 `ResilientChatModel`：在适配器产出的 chat 模型外再包一层，统一承担
> 「调用重试 / 伪终止续推 / 流式与非流式统一」等韧性语义，使上层 agent 图不必关心模型抖动细节。
> 定位：**装配期定义的模型侧契约**，与中间件链互补——中间件管流程，包装管单次调用。

## 模块定义
韧性聊天模型包装负责以装饰者方式增强底层 chat 模型实例：在保持 LangChain chat 模型接口不变的前提下，注入有限重试、异常归类与伪终止（输出被判结束但语义未完成）的续推能力，并作为 `DeepWorkerSpec` 体系的一部分被运行时工厂取用。

## 子模块上下文
所属仓：[[repos/infra/overview]]；位于能力域层 `deepagent/`，是「模型容器」与「中间件链」的交界处。

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 韧性聊天模型包装"]
    Adapt["模型适配器"] -->|提供底层 chat 实例| Self
    Self -->|被取用| Factory["运行时工厂与执行器"]
    Failover["模型灾备切换中间件"] -.->|流程级容灾| Self
    Spec["运行时配置规范<br/>DeepWorkerSpec"] -->|声明并持有| Self
```

## 模块职责与组织
本子模块为**最小职责单元**（单类实现），内部按关注点划分：

```mermaid
graph LR
    A["_generate / 调用入口"] --> B["重试与异常归类"]
    B --> C["伪终止检测"]
    C --> D["续推补充调用"]
    D --> E["返回统一 ChatResult / 流式块"]
```

## 名词解释
- **韧性（resilient）**：指在瞬时故障与不合规输出下仍能给出可用结果的能力集合。
- **伪终止**：模型把话说到一半就结束（finish 语义为正常结束但内容明显不完整）。
- **ChatResult**：LangChain chat 模型的统一返回结构。

## 职责边界
**负责：**
- 底层模型调用的有限重试与异常归类
- 伪终止检测与续推补充调用（置信度：中，检测判据待核）
- 对上层保持与原生 chat 模型一致的调用契约

**不负责：**
- 模型实例的构造与 provider 参数拼装（由 [[repos/infra/submodules/模型适配器/overview]] 负责）
- 主备模型切换决策（由 [[repos/infra/submodules/模型灾备切换中间件/overview]] 负责，置信度：中）
- 消息内容清洗与 JSON 修复（由 [[repos/infra/submodules/输入清洗与JSON修复管道/overview]] 负责）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| LangChain chat 模型抽象基类 | `_generate` / 流式协议 | [[repos/infra/api-depend]] |
| provider 错误码语义 | 区分可重试/不可重试 | [[repos/infra/api-depend]] |

## 相关流程
- [[repos/infra/flows/请求执行流/主干流程]]（每次 LLM 轮次经本包装）
- [[repos/infra/flows/模型容灾与异常标准化流/主干流程]]
