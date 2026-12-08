---
title: 模型适配与容灾 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:_execute_pipeline()
  - sources/infra/llm/resilient_model.py:ResilientChatModel._astream()
  - sources/infra/llm/resilient_model.py:ResilientChatModel.with_structured_output()
  - sources/infra/llm/strategies/output_healers.py:try_heal_structured_output()
  - sources/infra/llm/strategies/input_sanitizers.py:Utf8ControlCharSanitizer.sanitize()
  - sources/infra/llm/strategies/gateway_400_retry.py:TransientGateway400RetryStrategy.can_handle()
confidence: medium
status: active
---

# 特性耦合

## 1. 结构化输出 × L1 自愈 × 备用接管（三级阶梯）

`with_structured_output` 的失败处理是成本递增的三级阶梯：

1. **第 0 级（原生）**：`parsing_error is None and parsed is not None` → 直接返回。
2. **第 1 级（0ms 本地愈合）**：`try_heal_structured_output` 依次剥离 `</think>` 之后的推理块、` ```json ` 围栏、取 Markdown JSON 正则捕获、再从首个 `{` 到最后一个 `}` 候选逐级 `model_validate`，任一成功即愈合。
3. **第 2 级（进管线）**：全部候选失败才抛 `StructuredOutputError`（带 `raw_output`/`schema_name`/`finish_reason`），由外层 `_execute_pipeline` 交给备用模型策略。

关键耦合点：为走通第 1 级，`include_raw` 被强制为 `True`；自定义 `output_processors` 若丢掉 raw，自愈器直接跳到第 2 级。

## 2. 输入清洗 × 网关 400 重试（同因异层）

两个机制针对同一根因（脏文本导致网关 JSON 解析失败）：

- `Utf8ControlCharSanitizer` 在**发送前**用 `encode("utf-8", errors="replace").decode("utf-8").replace("\x00","")` 清洗孤立代理字符与空字节；内容未变则返回原对象省拷贝。
- `TransientGateway400RetryStrategy` 在**失败后**兜底：`can_handle` 需同时满足「400 语义」（`BadRequestError` / `status_code == 400` / 文本含 `Error code: 400`，优先看 `err.__cause__`）与「JSON 截断标记」（`Unterminated string` / `Expecting value` / `Invalid JSON` / `JSONDecodeError`），默认 `max_retries=1` 原地重发。

耦合风险：判定口径不对称——清洗器处理字符级问题，重发策略认英文 JSON 关键字。若网关返回的中文错误信息不含这些标记，重发不命中，直接落到备用模型。

## 3. 流式 × 策略管线（唯一旁路）

`_astream` 不进 `_execute_pipeline`，用 `has_yielded` + `backup is None` 双条件判定：仅「首 Token 之前失败」才切备用流并打印 `[Resilience:stream]` 告警；已吐出 chunk 或未配备用时异常原样上抛。故流式**享不到** 400 重发、L1 自愈、策略接力——已输出的 token 无法回收。

## 4. 注册顺序 × 短路语义

`_execute_pipeline` 严格按元组顺序迭代，`can_handle` 为假的策略跳过；首个命中且 `recover` 成功的策略立即终结。顺序错置会造成能力互斥（如「备用接管」排在「原地重发」之前，任何异常都直接换模型）。顺序由 `DEFAULT_MODEL_RECOVERY_ORDER` 统一定义，插件不得假设自身位置。

## 5. 可观测性耦合

适配器方法以 `@log_execution("LLM.generate_structured")` / `@log_execution("LLM.generate_with_tools")` 埋点（属 [[repos/infra/submodules/可观测性与质量治理/overview]]）；`ResilientChatModel` 自身不埋点，仅 `logger.warning`。链路全景见 [[repos/infra/flows/模型调用容灾与降级/主干流程]]，约束见 [[repos/infra/submodules/模型适配与容灾/constrains]]，上级 [[repos/infra/submodules/模型适配与容灾/overview]]。
