---
title: LLM 容灾适配 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/adapters.py:LangChainStructuredAdapter
  - sources/infra/llm/adapters.py:HybridLangChainAdapter
confidence: high
status: active
---

# 对外与对内接口

结论先行：对外只暴露"LangChain chat model 接口 + 一个包装构造函数"，对内暴露"策略协议 + 恢复上下文"。写新策略只依赖对内协议，不要碰包装层主循环。

## 对外接口

| 接口 | 形态 | 说明 |
|---|---|---|
| `ResilientChatModel` | 实现 `BaseChatModel` 语义（同步/异步 invoke、批处理、流式） | 对上层与普通模型无差别；恢复过程不改变返回类型 |
| 构造入口 | 主模型 + 备用模型 + 策略配置 | 一般在装配期由 `extract_chat_models` 之后包裹 |
| `LangChainStructuredAdapter` | 结构化输出适配器 | 把模型原始输出适配为结构化结果，解析失败交给自愈策略 |
| `HybridLangChainAdapter` | 混合适配器 | 在原生结构化能力与提示式结构化之间选择 |
| 顶层 `infra.adapters` | 兼容门面，重导出两个 adapter | 新代码请从 `infra.llm.adapters` 导入 |

## 对内接口

| 接口 | 作用 | 契约 |
|---|---|---|
| 策略协议（`protocols.py`） | 每个策略实现"能否处理当前上下文 + 处理动作" | 必须显式返回是否已消化该错误 |
| `ModelRecoveryContext` | 策略间的共享工作台 | 字段：场景、最近错误、消息、kwarg、主调用、备调用、attempt |
| `sanitization_pipeline` | 输入/输出清洗函数集合 | 纯函数，可单测 |
| `registry` | 模型与策略的注册解析 | 名称 → 实现，避免硬编码 |

## 接口契约要点

1. **策略不得吞掉不可恢复错误**：只有"能处理"才返回已处理；鉴权类错误必须放行到上层。
2. **attempt 单调递增**：每个策略消耗一次尝试机会，包装层据此终止无限重试。
3. **上下文可改，模型对象不可换实现**：策略可以把 `backup_call` 扶正为主调用，但不得替换包装层之外的模型实例引用（否则观测与缓存错乱）。
4. **同步/异步双实现**：任何新增策略必须同步支持 sync 与 async 两条路径，否则线上异步调用会绕过容灾。
5. **流式降级**：流式请求遇不可恢复错误时按普通异常抛出；恢复到备用模型后以非流式结果补齐（上层需容忍 `stream` 语义降级）。

## 相关页面

- 上下文字段定义：[[repos/infra/submodules/LLM容灾适配/data-models]]
- 恢复过程状态：[[repos/infra/submodules/LLM容灾适配/state-transition]]
