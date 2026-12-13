---
title: 输入清洗与JSON修复管道
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
confidence: medium
status: active
sources:
  - sources/infra/sanitization_pipeline.py
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/__init__.py
---

# infra / 输入清洗与JSON修复管道 子模块概览
> 仓库级的**单一清洗实现源**：把「用户/上游消息、工具返回、模型结构化输出」统一走一遍可组合的清洗与修复步骤，
> 让下游执行器只面对已规整的输入。它既是执行前的输入守卫，也是解析失败时的修复后端。
> 定位：横切基础设施，被执行器与中间件共同复用，不属于任何单一能力域。

## 模块定义
输入清洗与JSON修复管道负责以管道（pipeline）方式串联若干清洗步骤——消息内容规整、不可控字符剔除、JSON 文本容错修复——并按声明顺序执行，输出可用于模型调用或结构化解析的干净载荷。

## 子模块上下文
所属仓：[[repos/infra/overview]]；位于**横切基础设施层**（与 `exceptions.py`、`observability/` 同级），被能力域层调用而非调用能力域。

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 输入清洗与JSON修复管道"]
    Runner["运行时工厂与执行器<br/>deepagent/runner.py"] -->|调用清洗| Self
    Heal["JSON容错修复中间件"] -->|复用修复步骤| Self
    Self -->|输出干净载荷| Runner
```

## 模块职责与组织
```mermaid
graph LR
    A["原始载荷<br/>消息 / 工具返回 / 结构化输出"] --> B["步骤1: 文本规整与噪音剔除"]
    B --> C["步骤2: 结构识别与 JSON 提取"]
    C --> D["步骤3: 语法容错修复"]
    D --> E["输出: 干净载荷或失败信号"]
```

| 单元 | 职责 |
|---|---|
| 管道编排 | 按声明顺序执行步骤，记录执行结果 |
| 清洗步骤集 | 具体规整/剔除规则 |
| 修复步骤 | 复用 [[repos/infra/submodules/JSON容错修复中间件/overview]] 的语法修复 |

## 名词解释
- **清洗管道（sanitization pipeline）**：由多个小步骤顺序组合的文本/结构规整流程，步骤可复用可测试。
- **载荷（payload）**：待清洗的消息内容或结构化输出文本。
- **不可控字符**：会破坏下游解析的控制字符、零宽字符、非法编码片段。

## 职责边界
**负责：**
- 消息与工具返回文本的规整、噪音与不可控字符剔除
- JSON 提取与语法层修复步骤的编排
- 作为仓库内清洗能力的**唯一实现源**对外复用

**不负责：**
- 模型调用与重试（由 [[repos/infra/submodules/模型灾备切换中间件/overview]] 负责）
- 中间件链的装配与顺序（由 [[repos/infra/submodules/运行时工厂与执行器/overview]] 负责）
- 编码层面的 GBK 回退（由受控文件系统后端的 `encoding_fallback` 负责，置信度：中）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| Python 标准库（`json`、`re`、`unicodedata` 等） | 解析与字符处理 | — |
| 无第三方强依赖 | — | — |

## 相关流程
- [[repos/infra/flows/请求执行流/主干流程]]（每轮消息进入模型前清洗）
- [[repos/infra/flows/模型容灾与异常标准化流/主干流程]]（失败载荷的清洗与再提交）
