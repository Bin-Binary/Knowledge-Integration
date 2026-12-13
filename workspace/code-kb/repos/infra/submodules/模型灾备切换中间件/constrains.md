---
title: 模型灾备切换中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/exceptions.py
confidence: medium
status: active
---

# 约束：模型灾备切换中间件
> 三条硬约束：**中断不得被吞**、**重发次数有限且不累计**、**判定口径必须可审计**。

## 输入约束
- 主模型实例必选；备用模型实例可缺省，缺省时本层退化为「原地重发 + 上交异常」。
- 传入的异常对象必须保留原始 provider 响应信息（状态码、错误码、错误体），否则无法做瞬态判定。
- 重发次数上限必须显式配置，不允许「无限重试」；缺省应有小常数上限。

## 运行时约束
- 重发计数按「单次 LLM 调用」维度重置，禁止跨轮次、跨请求累计。
- 一次请求内多次切换到备用模型后，后续轮次是否继续使用备用模型须有确定策略（当前策略待核，低置信度）。
- 本层只在**模型调用边界**介入，不得修改消息内容本身（消息清洗归 [[repos/infra/submodules/输入清洗与JSON修复管道/overview]]）。

## 失败与降级
- 最终失败路径：本层交出异常 → `RegistryExceptionMapper` 按 `default_exception_specs.py` 声明式映射 → 组装 `FailureContext` → 抛 `DeepAgentExecutionError`。
- **`GraphInterrupt` 必须严格透传**，不得被本层捕获后当作瞬态错误重发或转成执行错误。
- 降级顺序固定：原地重发 → 备用模型 → 上交异常；不允许跳过原地重发直接切备用。

## 禁止项
- 禁止吞异常后返回伪造的空模型响应。
- 禁止在中间件实例上存放跨请求可变状态（会被并发请求污染）。
- 禁止把 provider 原始异常对象直接抛给业务方（必须经映射层）。
