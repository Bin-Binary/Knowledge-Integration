---
title: JSON容错修复中间件
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
confidence: medium
status: active
depends-on:
  - infra/输入清洗与JSON修复管道
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/sanitization_pipeline.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
---

# infra / JSON容错修复中间件 子模块概览
> LLM 输出的 JSON 经常带代码围栏、尾逗号、单引号、截断等问题，本单元在**工具调用/结构化输出边界**做就地修复，
> 让上层拿到可解析对象而不是 parse 异常；修复算法本体复用仓库级清洗管道的可复用部分。
> 定位：中间件链里的「解析韧性」一环，与模型容灾（换模型）正交。

## 模块定义
JSON 容错修复中间件负责在结构化输出解析失败时，对原始文本做受控的、可审计的容错修复（去围栏、补齐括号、修正引号与尾逗号等），并返回修复结果或明确的失败信号；它不改变模型语义内容，只修正语法层。

## 子模块上下文
所属仓：[[repos/infra/overview]]；位于能力域层 `deepagent/middlewares/`，是中间件洋葱中的一层。

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: JSON容错修复中间件"]
    Pipe["输入清洗与JSON修复管道<br/>sanitization_pipeline.py"] -->|提供修复算法/清洗步骤| Self
    Self -->|修好的结构化输出| Runner["运行时工厂与执行器"]
    Failover["模型灾备切换中间件"] -.->|上游失败处置| Self
```

## 模块职责与组织
本子模块为**最小职责单元**，内部按修复阶段推进：

```mermaid
graph LR
    A["原始模型输出文本"] --> B["剥离代码围栏/前后缀噪音"]
    B --> C["语法修复: 引号、尾逗号、括号配平"]
    C --> D{"可 json.loads"}
    D -->|是| E["返回解析结果"]
    D -->|否| F["返回失败信号，交由上层处置"]
```

## 名词解释
- **代码围栏（code fence）**：模型把 JSON 包在 ```json ``` 里的输出习惯，需剥离后才能解析。
- **尾逗号 / 单引号**：非标准 JSON 但 LLM 高频产出的语法偏差。
- **伪终止**：模型输出中途停止（被判定为结束但内容不完整），与语法修复相邻但不同源。

## 职责边界
**负责：**
- 剥离围栏与前后缀噪音
- 语法层容错修复（引号、尾逗号、括号配平、常见截断补齐）
- 修复失败时返回**显式失败信号**，不返回伪造对象

**不负责：**
- 语义层内容纠错（模型给错字段值不在本单元修，置信度：高）
- 输入侧消息清洗与去噪（由 [[repos/infra/submodules/输入清洗与JSON修复管道/overview]] 负责）
- 伪终止后的续推决策（由 [[repos/infra/submodules/韧性聊天模型包装/overview]] / 执行器负责，置信度：低）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| Python 标准库 `json`（含宽松解析能力） | 解析与报错定位 | — |
| `sanitization_pipeline.py` | 可复用的修复步骤 | [[repos/infra/api-depend]] |
| 上层执行器 | 修复失败的最终处置 | [[repos/infra/flows/请求执行流/主干流程]] |

## 相关流程
- [[repos/infra/flows/请求执行流/主干流程]]（工具调用结果解析处触发）
- [[repos/infra/flows/模型容灾与异常标准化流/主干流程]]（修复失败与模型失败的分流处置）
